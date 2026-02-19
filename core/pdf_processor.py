"""
Unified PDF Processing Module
Consolidates all PDF extraction logic into one place.
Replaces duplicate implementations from document_upload_rag.py and document_comparison_rag.py.

V8 / Phase 8C additions:
  - classify_page(): Uses PyMuPDF to auto-route pages between 'text' and 'vision' models.
"""
import re
import logging
from typing import List, Literal, Tuple, Dict

from PyPDF2 import PdfReader
from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter

from config import (
    CHUNK_SIZE,
    CHUNK_OVERLAP,
    SECTION_COMPARISON_MAX_CHARS,
)

logger = logging.getLogger(__name__)


def extract_pdf_text(pdf_file) -> str:
    """
    Extract text from a PDF file with [Page N] markers.
    Single implementation used by both upload and comparison flows.
    """
    try:
        pdf_reader = PdfReader(pdf_file)
        parts = []
        for page_num, page in enumerate(pdf_reader.pages):
            page_text = page.extract_text()
            if page_text and page_text.strip():
                parts.append(f"\n\n[Page {page_num + 1}]\n{page_text}")
        return "".join(parts)
    except Exception as e:
        logger.error(f"Error reading PDF: {e}")
        return ""


def extract_pdf_text_with_sections(pdf_file) -> Tuple[str, List[Dict]]:
    """
    Extract text from a PDF and return both the full text and a list of
    per-page section dicts: [{"page": 1, "content": "..."}].
    """
    try:
        pdf_reader = PdfReader(pdf_file)
        parts = []
        sections = []
        for page_num, page in enumerate(pdf_reader.pages):
            page_text = page.extract_text()
            if page_text and page_text.strip():
                parts.append(f"\n\n[Page {page_num + 1}]\n{page_text}")
                sections.append({"page": page_num + 1, "content": page_text})
        return "".join(parts), sections
    except Exception as e:
        logger.error(f"Error reading PDF: {e}")
        return "", []


def sections_from_text(text: str) -> List[Dict]:
    """
    Reconstruct page sections from text that contains [Page N] markers.
    Used when processing .txt files saved by the upload module.
    Falls back to chunk-based splitting if no markers found.
    """
    raw_pages = re.split(r'\[Page \d+\]', text)
    sections = [
        {"content": p.strip(), "page": i}
        for i, p in enumerate(raw_pages)
        if p.strip()
    ]
    if len(sections) <= 1:
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=SECTION_COMPARISON_MAX_CHARS,
            chunk_overlap=100,
        )
        chunks = splitter.split_text(text)
        sections = [
            {"content": chunk, "page": i + 1}
            for i, chunk in enumerate(chunks)
        ]
    return sections


# ===========================================================================
# Phase 8C: Page Content Classifier (Auto-Router)
# ===========================================================================

def classify_page(pdf_path: str, page_num: int) -> Literal["text", "vision"]:
    """
    Classify a PDF page as 'text' or 'vision' using PyMuPDF content analysis.

    Used by the Phase 8C Data Extraction tab to auto-route each page to the
    cheapest appropriate model:
        'text'   → qwen-max      (~5–6x cheaper, handles text-only pages)
        'vision' → qwen-vl-max   (required for tables, charts, complex layouts)

    Classification rules (applied in priority order):
        1. 2+ embedded raster images          → vision
        2. Detected table structure            → vision  (PyMuPDF 1.23+ find_tables())
        3. Single image + sparse text (<300c)  → vision
        4. Otherwise                           → text

    Args:
        pdf_path: Absolute path to the PDF file on disk.
        page_num: 1-indexed page number.

    Returns:
        Literal["text", "vision"]
        Falls back to "text" on any error (cheaper, safe default).
    """
    try:
        import fitz  # PyMuPDF
    except ImportError:
        logger.warning("[classify_page] PyMuPDF (fitz) not installed — defaulting to 'text'.")
        return "text"

    try:
        doc  = fitz.open(pdf_path)
        page = doc[page_num - 1]  # fitz pages are 0-indexed

        text_chars  = len(page.get_text("text").strip())
        image_count = len(page.get_images(full=False))

        # Table detection (PyMuPDF >= 1.23.0)
        has_tables = False
        try:
            table_finder = page.find_tables()
            has_tables   = len(table_finder.tables) > 0
        except AttributeError:
            # Older PyMuPDF: use heuristic — sparse text + any image usually = table page
            has_tables = (text_chars < 300 and image_count > 0)

        doc.close()

        if has_tables or image_count >= 2 or (image_count >= 1 and text_chars < 300):
            return "vision"
        return "text"

    except Exception as e:
        logger.warning(f"[classify_page] Analysis failed for page {page_num}: {e}. Defaulting to 'text'.")
        return "text"


def classify_page_range(
    pdf_path: str,
    start_page: int,
    end_page: int,
) -> dict[int, Literal["text", "vision"]]:
    """
    Classify a range of pages in one pass. Returns {page_num: classification}.

    Args:
        pdf_path:   Absolute path to the PDF file.
        start_page: First page to classify (1-indexed, inclusive).
        end_page:   Last page to classify (1-indexed, inclusive).
    """
    results = {}
    for page_num in range(start_page, end_page + 1):
        results[page_num] = classify_page(pdf_path, page_num)
    return results


def intelligent_chunking(text: str) -> List[str]:
    """
    Two-pass chunking: split by markdown-style headers first,
    then enforce max chunk size for LLM context windows.
    Returns plain strings (not Document objects).
    """
    headers_to_split_on = [
        ("##", "Section"),
        ("###", "Subsection"),
        ("Balance Sheet", "Financial_Table"),
        ("Board of Directors", "Entity_List"),
    ]
    markdown_splitter = MarkdownHeaderTextSplitter(
        headers_to_split_on=headers_to_split_on
    )
    header_splits = markdown_splitter.split_text(text)

    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
    )
    final_docs = text_splitter.split_documents(header_splits)
    return [doc.page_content for doc in final_docs]
