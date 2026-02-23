"""
V9.1 Export Engine — python-docx Word Report Generator

Generates .docx audit reports from human-reviewed (or AI-raw) page drafts.
Each page draft may contain either:
  - A list of structured line items  (Table mode)
  - A dict {"_type": "prose", "text": "..."}  (Prose mode)

Usage:
    from core.export_engine import generate_audit_word_report
    docx_bytes = generate_audit_word_report(page_drafts, doc_title="FY2024 Audit")
    st.download_button("Download .docx", data=docx_bytes, mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
"""
from __future__ import annotations

from datetime import datetime
from io import BytesIO

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt, RGBColor

# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

_TABLE_COLS    = ["label", "value", "unit", "period"]
_TABLE_HEADERS = ["Label",  "Value",  "Unit",  "Period"]


def generate_audit_word_report(
    drafts: list[dict],
    doc_title: str = "Audit Report",
) -> bytes:
    """
    Build a Word document from a list of page drafts and return raw bytes.

    Each draft dict must contain:
        page_number (int)   — Page number in the source PDF.
        title       (str)   — Section heading (e.g. "Consolidated Income Statement").
        content     (list | dict)
            list  → Table mode: list of {"label", "value", "unit", "period", ...} dicts.
            dict  → Prose mode: {"_type": "prose", "text": "<plain text>"}.
        notes       (str)   — Free-form auditor annotations (may be empty).
    """
    doc = Document()

    # ── Document title ────────────────────────────────────────────────────
    title_para = doc.add_heading(doc_title, level=0)
    title_para.alignment = WD_ALIGN_PARAGRAPH.CENTER

    meta = doc.add_paragraph(
        f"Generated : {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}  "
        f"|  Pages : {len(drafts)}"
    )
    meta.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _set_para_font(meta, size_pt=9, color=(120, 120, 120))

    doc.add_paragraph()  # blank spacer

    # ── Per-page sections ─────────────────────────────────────────────────
    for idx, draft in enumerate(drafts):
        page_num = draft.get("page_number", "?")
        title    = draft.get("title", f"Page {page_num}")
        content  = draft.get("content", [])
        notes    = (draft.get("notes") or "").strip()

        doc.add_heading(f"Page {page_num}  —  {title}", level=2)

        # Content block
        if isinstance(content, list):
            if content:
                _add_line_items_table(doc, content)
            else:
                doc.add_paragraph("(No line items extracted for this page.)")

        elif isinstance(content, dict) and content.get("_type") == "prose":
            prose = (content.get("text") or "").strip()
            if prose:
                for line in prose.splitlines():
                    p = doc.add_paragraph(line if line.strip() else "")
                    p.paragraph_format.space_after = Pt(0)
            else:
                doc.add_paragraph("(No prose content entered for this page.)")
        else:
            doc.add_paragraph("(Unknown content format — please re-extract.)")

        # Auditor notes (if any)
        if notes:
            doc.add_paragraph()
            notes_p = doc.add_paragraph()
            notes_p.add_run("Auditor Notes: ").bold = True
            notes_p.add_run(notes)
            _set_para_font(notes_p, size_pt=10, color=(80, 80, 80))

        # Page break between sections (skip after last page)
        if idx < len(drafts) - 1:
            doc.add_page_break()

    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _add_line_items_table(doc: Document, items: list[dict]) -> None:
    """Insert a formatted Word table for structured line items."""
    table = doc.add_table(rows=1, cols=len(_TABLE_COLS))
    table.style = "Table Grid"

    # Header row
    hdr = table.rows[0].cells
    for i, h in enumerate(_TABLE_HEADERS):
        hdr[i].text = h
        run = hdr[i].paragraphs[0].runs[0]
        run.bold = True
        run.font.size = Pt(10)

    # Data rows
    for item in items:
        row = table.add_row().cells
        for i, col in enumerate(_TABLE_COLS):
            row[i].text = str(item.get(col, ""))
            row[i].paragraphs[0].runs[0].font.size = Pt(10)

    doc.add_paragraph()  # spacer after table


def _set_para_font(
    para,
    size_pt: int = 10,
    color: tuple[int, int, int] | None = None,
) -> None:
    """Apply font size and optional RGB colour to every run in a paragraph."""
    for run in para.runs:
        run.font.size = Pt(size_pt)
        if color:
            run.font.color.rgb = RGBColor(*color)
