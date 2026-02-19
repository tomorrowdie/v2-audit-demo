"""
V7: Page-Aware Visual PDF Processor

Parallel module to pdf_processor.py — does NOT replace it.
Uses PyMuPDF (fitz) for:
  1. High-fidelity text extraction with per-page boundaries
  2. Page rendering to PNG images (thumbnails + zoom)
  3. Character-level page mapping for chunk provenance

Tabs 1-4 continue using the original pdf_processor.py (PyPDF2).
This module powers Tab 5 (Visual Lab) and future V7 features.
"""
import io
import logging
import re
from typing import List, Dict, Optional, Tuple

import fitz  # PyMuPDF

from config import (
    PAGE_IMAGE_DPI,
    PAGE_IMAGE_FORMAT,
    PAGE_RENDER_BATCH_SIZE,
    CHUNK_SIZE,
    CHUNK_OVERLAP,
)

logger = logging.getLogger(__name__)


class VisualPDFProcessor:
    """Extracts text + renders page images from a PDF using PyMuPDF.

    Usage:
        processor = VisualPDFProcessor(pdf_bytes, dpi=150)
        pages = processor.render_pages()          # List[dict] with image bytes
        text, page_map = processor.extract_text_with_page_map()
        chunks = processor.chunk_with_pages(text, page_map)
    """

    def __init__(self, pdf_bytes: bytes, dpi: int = PAGE_IMAGE_DPI):
        """
        Args:
            pdf_bytes: Raw PDF file content (from file_uploader.getvalue()).
            dpi: Render resolution. 150=fast/small, 200=sharp, 300=print-quality.
        """
        self._pdf_bytes = pdf_bytes
        self._dpi = dpi
        self._doc: Optional[fitz.Document] = None

    # -- Context manager for safe resource cleanup --------------------------

    def __enter__(self):
        self._doc = fitz.open(stream=self._pdf_bytes, filetype="pdf")
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self._doc:
            self._doc.close()
            self._doc = None
        return False

    def _ensure_open(self):
        """Open the document if not already open (non-context-manager usage)."""
        if self._doc is None:
            self._doc = fitz.open(stream=self._pdf_bytes, filetype="pdf")

    @property
    def page_count(self) -> int:
        self._ensure_open()
        return len(self._doc)

    # ======================================================================
    # 1. Page Rendering
    # ======================================================================

    def render_pages(
        self,
        start_page: int = 0,
        end_page: Optional[int] = None,
    ) -> List[Dict]:
        """Render PDF pages to PNG images with extracted text.

        Processes pages in batches of PAGE_RENDER_BATCH_SIZE to control
        memory usage on large documents.

        Args:
            start_page: 0-based first page index (inclusive).
            end_page: 0-based last page index (exclusive). None = all pages.

        Returns:
            List of dicts, one per page:
            {
                "page_num": int,       # 1-based page number (for display)
                "image_bytes": bytes,  # PNG image data
                "text": str,           # Extracted text for this page
                "width": int,          # Image width in pixels
                "height": int,         # Image height in pixels
            }
        """
        self._ensure_open()
        total = len(self._doc)

        # Clamp range
        start = max(0, start_page)
        end = min(total, end_page) if end_page is not None else total

        if start >= end:
            logger.warning(f"Invalid page range: start={start}, end={end}, total={total}")
            return []

        results = []
        zoom = self._dpi / 72.0  # fitz default is 72 DPI
        matrix = fitz.Matrix(zoom, zoom)

        # Process in batches to limit peak memory
        for batch_start in range(start, end, PAGE_RENDER_BATCH_SIZE):
            batch_end = min(batch_start + PAGE_RENDER_BATCH_SIZE, end)

            for page_idx in range(batch_start, batch_end):
                page = self._doc[page_idx]

                try:
                    # Render to pixmap (in-memory image)
                    pixmap = page.get_pixmap(matrix=matrix)
                    image_bytes = pixmap.tobytes(output=PAGE_IMAGE_FORMAT)
                    width = pixmap.width
                    height = pixmap.height

                    # Extract text for this page
                    page_text = page.get_text("text")

                    results.append({
                        "page_num": page_idx + 1,  # 1-based for display
                        "image_bytes": image_bytes,
                        "text": page_text.strip() if page_text else "",
                        "width": width,
                        "height": height,
                    })
                except Exception as e:
                    logger.error(f"Error rendering page {page_idx + 1}: {e}")
                    results.append({
                        "page_num": page_idx + 1,
                        "image_bytes": b"",
                        "text": "",
                        "width": 0,
                        "height": 0,
                    })

            logger.info(f"Rendered pages {batch_start + 1}-{batch_end} of {total}")

        return results

    # ======================================================================
    # 1b. Stream-to-Disk Rendering (Memory Safe)
    # ======================================================================

    def render_pages_to_disk(
        self,
        output_dir: str,
        start_page: int = 0,
        end_page: Optional[int] = None,
        progress_callback: Optional[callable] = None,
    ) -> List[str]:
        """Render PDF pages directly to disk — one PNG at a time.

        Unlike render_pages(), this never holds more than one pixmap in RAM.
        Ideal for large documents or constrained environments.

        Args:
            output_dir: Directory to write PNGs into (created if missing).
            start_page: 0-based first page index (inclusive).
            end_page: 0-based last page index (exclusive). None = all pages.
            progress_callback: Optional fn(current: int, total: int) for UI updates.

        Returns:
            List of absolute file paths for the saved PNGs.
        """
        import os
        self._ensure_open()
        total = len(self._doc)

        start = max(0, start_page)
        end = min(total, end_page) if end_page is not None else total

        if start >= end:
            logger.warning(f"Invalid page range: start={start}, end={end}, total={total}")
            return []

        os.makedirs(output_dir, exist_ok=True)

        zoom = self._dpi / 72.0
        matrix = fitz.Matrix(zoom, zoom)
        saved_paths = []
        pages_to_render = end - start

        for i, page_idx in enumerate(range(start, end)):
            page = self._doc[page_idx]
            page_num = page_idx + 1
            filename = f"page_{page_num:03d}.{PAGE_IMAGE_FORMAT}"
            filepath = os.path.join(output_dir, filename)

            try:
                pixmap = page.get_pixmap(matrix=matrix)
                pixmap.save(filepath)
                saved_paths.append(filepath)
            except Exception as e:
                logger.error(f"Error rendering page {page_num} to disk: {e}")

            # Release pixmap immediately (GC hint)
            pixmap = None

            if progress_callback:
                progress_callback(i + 1, pages_to_render)

        logger.info(
            f"Streamed {len(saved_paths)} page images to {output_dir} "
            f"(pages {start + 1}-{end})"
        )
        return saved_paths

    # ======================================================================
    # 2. Text Extraction with Page Map
    # ======================================================================

    def extract_text_with_page_map(self) -> Tuple[str, Dict[str, object]]:
        """Extract full document text and build a character-offset page map.

        Returns:
            Tuple of:
            - full_text: Complete document text with [Page N] markers.
            - page_map: {
                  "page_boundaries": [(start_char, end_char, page_num), ...],
                  "page_texts": {1: "text...", 2: "text...", ...},
                  "total_pages": int,
              }

        The page_boundaries list allows any substring/chunk to be traced
        back to its source page(s) via overlapping character ranges.
        """
        self._ensure_open()

        full_parts = []
        page_boundaries = []
        page_texts = {}
        current_offset = 0

        for page_idx in range(len(self._doc)):
            page = self._doc[page_idx]
            page_text = page.get_text("text")

            if not page_text or not page_text.strip():
                continue

            page_num = page_idx + 1
            page_text_clean = page_text.strip()

            # Add [Page N] marker (matches existing pdf_processor.py format)
            marker = f"\n\n[Page {page_num}]\n"
            full_parts.append(marker)
            current_offset += len(marker)

            # Record where this page's content starts and ends
            start_char = current_offset
            full_parts.append(page_text_clean)
            current_offset += len(page_text_clean)
            end_char = current_offset

            page_boundaries.append((start_char, end_char, page_num))
            page_texts[page_num] = page_text_clean

        full_text = "".join(full_parts)

        page_map = {
            "page_boundaries": page_boundaries,
            "page_texts": page_texts,
            "total_pages": len(self._doc),
        }

        return full_text, page_map

    # ======================================================================
    # 3. Page-Aware Chunking
    # ======================================================================

    def chunk_with_pages(
        self,
        full_text: str,
        page_map: dict,
        chunk_size: int = CHUNK_SIZE,
        chunk_overlap: int = CHUNK_OVERLAP,
    ) -> List[Dict]:
        """Split text into chunks and resolve each chunk's source page(s).

        Uses the same RecursiveCharacterTextSplitter logic as the existing
        pipeline, but enriches each chunk with page provenance.

        Args:
            full_text: The complete document text (from extract_text_with_page_map).
            page_map: The page_map dict (from extract_text_with_page_map).
            chunk_size: Max characters per chunk.
            chunk_overlap: Overlap between consecutive chunks.

        Returns:
            List of dicts:
            {
                "text": str,                # Chunk content (markers stripped)
                "page_numbers": List[int],  # All pages this chunk spans
                "primary_page": int,        # Main page (most content from)
                "chunk_index": int,         # Position in sequence
            }
        """
        from langchain_text_splitters import RecursiveCharacterTextSplitter

        splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )
        raw_chunks = splitter.split_text(full_text)

        boundaries = page_map["page_boundaries"]
        result = []

        for idx, chunk_text in enumerate(raw_chunks):
            # Find where this chunk lives in the full text
            chunk_start = full_text.find(chunk_text)
            if chunk_start == -1:
                # Overlap edge case: search by first 100 chars
                chunk_start = full_text.find(chunk_text[:100])

            chunk_end = chunk_start + len(chunk_text) if chunk_start >= 0 else -1

            # Resolve pages by checking overlap with page boundaries
            page_numbers = []
            page_overlap = {}  # page_num -> chars of overlap

            if chunk_start >= 0:
                for (pg_start, pg_end, pg_num) in boundaries:
                    # Check if chunk and page boundary overlap
                    overlap_start = max(chunk_start, pg_start)
                    overlap_end = min(chunk_end, pg_end)
                    if overlap_start < overlap_end:
                        chars = overlap_end - overlap_start
                        page_numbers.append(pg_num)
                        page_overlap[pg_num] = chars

            # Primary page = the one contributing the most characters
            if page_overlap:
                primary_page = max(page_overlap, key=page_overlap.get)
            elif page_numbers:
                primary_page = page_numbers[0]
            else:
                # Could not resolve — assign page 1 as safe fallback
                primary_page = 1
                page_numbers = [1]

            # Strip [Page N] markers from the chunk text for clean storage
            clean_text = re.sub(r'\[Page \d+\]', '', chunk_text).strip()

            result.append({
                "text": clean_text,
                "page_numbers": sorted(set(page_numbers)),
                "primary_page": primary_page,
                "chunk_index": idx,
            })

        return result

    # ======================================================================
    # 4. Convenience: Full Pipeline
    # ======================================================================

    def process_full(self) -> Dict:
        """Run the complete extraction + rendering pipeline.

        Returns a dict with everything needed for vault storage:
        {
            "pages": List[dict],       # From render_pages()
            "full_text": str,          # From extract_text_with_page_map()
            "page_map": dict,          # From extract_text_with_page_map()
            "chunks": List[dict],      # From chunk_with_pages()
            "page_count": int,
        }
        """
        self._ensure_open()

        logger.info(f"Processing PDF: {self.page_count} pages at {self._dpi} DPI")

        # Step 1: Render all pages to images
        pages = self.render_pages()

        # Step 2: Extract text with page mapping
        full_text, page_map = self.extract_text_with_page_map()

        # Step 3: Create page-aware chunks
        chunks = self.chunk_with_pages(full_text, page_map)

        logger.info(
            f"Complete: {len(pages)} images, {len(chunks)} chunks, "
            f"{page_map['total_pages']} pages"
        )

        return {
            "pages": pages,
            "full_text": full_text,
            "page_map": page_map,
            "chunks": chunks,
            "page_count": self.page_count,
        }

    # ======================================================================
    # 5. Static Utilities
    # ======================================================================

    @staticmethod
    def save_page_images(pages: List[Dict], output_dir: str) -> List[str]:
        """Save rendered page images to disk.

        Args:
            pages: Output from render_pages().
            output_dir: Directory to save into (e.g., vault/.../doc1/pages/).

        Returns:
            List of saved file paths.
        """
        import os
        os.makedirs(output_dir, exist_ok=True)

        saved_paths = []
        for page_data in pages:
            if not page_data["image_bytes"]:
                continue
            filename = f"page_{page_data['page_num']:03d}.{PAGE_IMAGE_FORMAT}"
            filepath = os.path.join(output_dir, filename)
            with open(filepath, "wb") as f:
                f.write(page_data["image_bytes"])
            saved_paths.append(filepath)

        logger.info(f"Saved {len(saved_paths)} page images to {output_dir}")
        return saved_paths

    @staticmethod
    def build_page_map_json(chunks: List[Dict], total_pages: int) -> Dict:
        """Build the page_map.json reverse index for quick lookups.

        Args:
            chunks: Output from chunk_with_pages().
            total_pages: Total page count.

        Returns:
            {
                "total_pages": int,
                "chunks_by_page": {page_num_str: [chunk_indices]},
                "pages_by_chunk": {chunk_idx_str: [page_nums]},
            }
        """
        chunks_by_page: Dict[str, List[int]] = {}
        pages_by_chunk: Dict[str, List[int]] = {}

        for chunk in chunks:
            idx = chunk["chunk_index"]
            pages = chunk["page_numbers"]

            pages_by_chunk[str(idx)] = pages

            for pg in pages:
                pg_key = str(pg)
                if pg_key not in chunks_by_page:
                    chunks_by_page[pg_key] = []
                chunks_by_page[pg_key].append(idx)

        return {
            "total_pages": total_pages,
            "chunks_by_page": chunks_by_page,
            "pages_by_chunk": pages_by_chunk,
        }
