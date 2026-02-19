"""
V8 Tab 0: Document Library

Central document management hub.
- Upload PDFs once; text is extracted immediately (no API key needed).
- Documents are deduplicated by SHA-256 hash.
- Capability badges show what artifacts are ready (Text, Index, Images, Tables).
- Use the Library Selector in each downstream tab (Vector, Semantic, Visual)
  to pick documents without re-uploading.

V8 architecture:
    upload_document()     → uploaded   (PDF saved to library dir)
    _extract_text()       → text_ready (raw_text, page_texts, chunks, page_map)
    [Tab 2 on demand]     → ready      (FAISS index added)
"""
import json
import os

import streamlit as st

from core.pdf_visual_processor import VisualPDFProcessor
from core.library_manager import LibraryManager
from config import DEFAULT_CLIENT_ID


# ======================================================================
# Internal helpers
# ======================================================================

def _capability_badges(caps: dict) -> str:
    """Build a readable badge string from the capabilities dict."""
    badges = []
    if caps.get("text"):
        badges.append("✅ Text")
    if caps.get("embeddings"):
        badges.append("✅ Index")
    n_pages = caps.get("pages_rendered", 0)
    if n_pages:
        badges.append(f"🖼️ {n_pages}pg")
    n_tables = caps.get("tables_extracted", 0)
    if n_tables:
        badges.append(f"📊 {n_tables} tables")
    return "  ".join(badges) if badges else "⏳ Uploaded"


def _extract_text(pdf_bytes: bytes, doc_dir: str) -> dict:
    """
    Run VisualPDFProcessor on pdf_bytes; save artifacts to doc_dir.
    Returns {page_count, chunk_count, text_length}.
    No API calls — pure local extraction.
    """
    os.makedirs(os.path.join(doc_dir, "pages"), exist_ok=True)

    with VisualPDFProcessor(pdf_bytes) as proc:
        page_count = proc.page_count
        full_text, page_map = proc.extract_text_with_page_map()
        chunks = proc.chunk_with_pages(full_text, page_map)
        page_map_json = VisualPDFProcessor.build_page_map_json(
            chunks, page_map["total_pages"]
        )

    with open(os.path.join(doc_dir, "raw_text.txt"), "w", encoding="utf-8") as f:
        f.write(full_text)

    with open(os.path.join(doc_dir, "page_map.json"), "w", encoding="utf-8") as f:
        json.dump(page_map_json, f, indent=2)

    with open(os.path.join(doc_dir, "page_texts.json"), "w", encoding="utf-8") as f:
        json.dump(
            {str(k): v for k, v in page_map["page_texts"].items()},
            f, indent=2, ensure_ascii=False,
        )

    chunks_out = [
        {
            "text": c["text"],
            "page_numbers": c["page_numbers"],
            "primary_page": c["primary_page"],
            "chunk_index": c["chunk_index"],
        }
        for c in chunks
    ]
    with open(os.path.join(doc_dir, "chunks.json"), "w", encoding="utf-8") as f:
        json.dump(chunks_out, f, indent=2, ensure_ascii=False)

    return {
        "page_count": page_count,
        "chunk_count": len(chunks),
        "text_length": len(full_text),
    }


# ======================================================================
# Shared widget: Library Document Selector
# (imported by app.py for use in Tabs 2, 3, 4)
# ======================================================================

def render_doc_pair_selector(
    library_manager: LibraryManager,
    client_id: str = DEFAULT_CLIENT_ID,
    key_prefix: str = "lib",
    require_index: bool = False,
    allow_single: bool = False,
) -> tuple[dict | None, dict | None]:
    """
    Render two selectboxes for Doc A and Doc B from the library.

    Args:
        require_index: If True, only show documents that have embeddings built.
        key_prefix:    Unique prefix so each tab has independent state.
        allow_single:  If True, Doc B has a "None (Single Doc Mode)" option and
                       the function may return (paths_a, None).

    Returns:
        (paths_a, paths_b).
        paths_b is None when allow_single=True and the user picks "None" for B.
        Both are None when the selection is incomplete (A not chosen).
    """
    status_filter = "ready" if require_index else None
    docs = library_manager.list_documents(client_id=client_id, status_filter=status_filter)

    if not docs:
        msg = (
            "No indexed documents found. Build embeddings in the Library tab first."
            if require_index
            else "No documents in library yet. Upload PDFs in the Library tab."
        )
        st.info(f"ℹ️ {msg}")
        return None, None

    doc_opts = [
        (d["id"], f"{d['display_name']} ({d['page_count']} pages)")
        for d in docs
    ]

    # Doc A always requires a selection
    opts_a = [("", "-- Select a document --")] + doc_opts
    ids_a  = [o[0] for o in opts_a]
    lbls_a = [o[1] for o in opts_a]

    # Doc B: optional placeholder when allow_single=True
    if allow_single:
        opts_b = [("__none__", "── None  (Single Doc Mode) ──")] + doc_opts
    else:
        opts_b = [("", "-- Select a document --")] + doc_opts
    ids_b  = [o[0] for o in opts_b]
    lbls_b = [o[1] for o in opts_b]

    col_a, col_b = st.columns(2)
    with col_a:
        idx_a = st.selectbox(
            "Document A (Original / Baseline)",
            range(len(lbls_a)),
            format_func=lambda i: lbls_a[i],
            key=f"{key_prefix}_sel_a",
        )
    with col_b:
        idx_b = st.selectbox(
            "Document B (New / Revised)",
            range(len(lbls_b)),
            format_func=lambda i: lbls_b[i],
            key=f"{key_prefix}_sel_b",
        )

    # Doc A must be chosen
    if ids_a[idx_a] == "":
        hint = "Select Document A to continue." if allow_single else "Select both documents to continue."
        st.caption(hint)
        return None, None

    paths_a = library_manager.resolve_paths(ids_a[idx_a])

    b_id = ids_b[idx_b]
    if b_id == "__none__":          # Single-doc mode
        return paths_a, None
    if b_id == "":                  # Placeholder (non-single mode only)
        st.caption("Select both documents to continue.")
        return None, None

    paths_b = library_manager.resolve_paths(b_id)
    return paths_a, paths_b


# ======================================================================
# Main Tab Renderer
# ======================================================================

def render_library_tab(
    library_manager: LibraryManager,
    client_id: str = DEFAULT_CLIENT_ID,
):
    """Render Tab 0: Document Library."""
    st.subheader("Document Library")
    st.caption(
        "Upload PDFs once. Text is extracted instantly. "
        "Documents are available in all tabs without re-uploading."
    )

    # ------------------------------------------------------------------
    # Upload Section
    # ------------------------------------------------------------------
    with st.expander("➕ Add Document to Library", expanded=True):
        uploaded = st.file_uploader(
            "Upload PDF",
            type=["pdf"],
            key="lib_uploader",
            help="Files are deduplicated by content hash — uploading the same PDF twice is safe.",
        )

        if uploaded:
            pdf_bytes = uploaded.getvalue()
            with st.spinner(f"Registering {uploaded.name}..."):
                doc = library_manager.upload_document(
                    pdf_bytes,
                    filename=uploaded.name,
                    client_id=client_id,
                )

            if not doc["is_new"]:
                st.info(f"Already in library: **{doc['display_name']}**")
            else:
                with st.spinner("Extracting text and page data (no API calls)..."):
                    try:
                        info = _extract_text(pdf_bytes, doc["disk_path"])
                        library_manager.mark_text_ready(doc["id"], info["page_count"])
                        st.success(
                            f"✅ **{doc['display_name']}** added — "
                            f"{info['page_count']} pages · {info['chunk_count']} chunks · "
                            f"{info['text_length']:,} chars"
                        )
                    except Exception as exc:
                        library_manager.mark_error(doc["id"], str(exc))
                        st.error(f"Text extraction failed: {exc}")

                st.rerun()

    st.markdown("---")

    # ------------------------------------------------------------------
    # Document Table
    # ------------------------------------------------------------------
    docs = library_manager.list_documents(client_id=client_id, status_filter=None)

    if not docs:
        st.info("No documents yet. Upload a PDF above to get started.")
        return

    st.markdown(f"**{len(docs)} document(s):**")

    for doc in docs:
        col_name, col_meta, col_badges, col_del = st.columns([3, 2, 3, 1])

        with col_name:
            st.markdown(f"**{doc['display_name']}**")
            with st.popover("✏️ Rename", use_container_width=False):
                new_name = st.text_input(
                    "New name",
                    value=doc["display_name"],
                    key=f"lib_name_{doc['id']}",
                    label_visibility="collapsed",
                )
                if st.button("✓ Save", key=f"lib_rename_btn_{doc['id']}"):
                    stripped = new_name.strip()
                    if stripped and stripped != doc["display_name"]:
                        library_manager.rename_document(doc["id"], stripped)
                        st.toast(f"Renamed to: {stripped}")
                    st.rerun()

        with col_meta:
            st.caption(
                f"Pages: {doc['page_count']}  \n"
                f"Added: {doc['created_at'][:10]}  \n"
                f"`{doc['id']}`"
            )

        with col_badges:
            st.markdown(_capability_badges(doc["capabilities"]))
            status_icon = {
                "ready":      "🟢 Ready",
                "text_ready": "🟡 Text only",
                "uploaded":   "🔵 Uploaded",
                "processing": "🔄 Processing",
                "error":      "🔴 Error",
            }.get(doc["status"], doc["status"])
            st.caption(status_icon)

        with col_del:
            if st.button("🗑️", key=f"lib_del_{doc['id']}", help="Delete document and all artifacts"):
                library_manager.delete_document(doc["id"], remove_files=True)
                st.toast(f"Deleted: {doc['display_name']}")
                st.rerun()

        st.divider()
