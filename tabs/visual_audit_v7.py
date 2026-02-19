"""
V7 Tab 5: Visual Audit Lab (v2)

Sandbox environment for Page-Aware Visual RAG.
Fully isolated from Tabs 1-4 — uses v7_* session state keys only.

Pipeline (decoupled):
    Step 1 (instant):  Extract FULL text + page_map + chunks   (~2s)
    Step 2 (on demand): Render selected page range to PNG       (user-controlled)
    Step 3 (display):   Side-by-side Card View with thumbnails
    Step 4 (audit):     Per-page Mini Auditor via LLM

V7.5 additions:
    - Load existing V7 projects from vault
    - st.dialog zoom for full-res image viewing
    - Mini Auditor: per-page LLM comparison

V7.6 additions:
    - Fixed zoom dialog (full-res PNG from disk)
    - Token usage counter (session-based estimate)
    - Page-level chat (follow-up questions per page)
    - Zoom button UI polish (type=primary, full width)

V7.7 additions:
    - Zoom fix: read image bytes explicitly to force full-res in dialog
    - Top-of-tab model selector (controls brain for all audits/chats)
    - Bold token usage label

V8 additions:
    - library_manager parameter: select docs from Library instead of uploading
    - _v7_doc_dir() checks v7_lib_doc_*_dir session keys (library-mode override)
    - _render_range() falls back to original.pdf (library layout) when source.pdf missing
"""
import json
import os
import streamlit as st
from typing import Optional

from core.pdf_visual_processor import VisualPDFProcessor
from core.auth.registry import build_llm
from config import VAULT_PROJECTS_DIR, PAGE_IMAGE_DPI

USER_ID = "dev_admin"


# ======================================================================
# Session State Helpers (v7_ namespace — isolated from Tabs 1-4)
# ======================================================================

def _init_v7_state():
    """Initialize all v7_* session state keys if missing."""
    defaults = {
        "v7_project_dir": None,
        "v7_doc_a_ready": False,
        "v7_doc_b_ready": False,
        "v7_doc_a_pages": 0,
        "v7_doc_b_pages": 0,
        "v7_rendered_a": set(),
        "v7_rendered_b": set(),
        "v7_audit_cache": {},         # {page_num: "LLM analysis text"}
        "v7_chat_cache": {},          # {page_num: [{"q": ..., "a": ...}, ...]}
        "v7_token_usage": 0,          # V7.6: Running token estimate (chars // 4)
        "v7_loaded_project": None,    # Name of loaded project (for display)
        # V8: Library mode — override _v7_doc_dir() to point at library artifact dirs
        "v7_lib_doc_a_dir": None,
        "v7_lib_doc_b_dir": None,
    }
    for key, default in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = default


def _v7_doc_dir(project_dir: str, doc_key: str) -> str:
    """Return the artifact directory for a document.

    V8: If a library dir is stored in session state for this doc key,
    return it directly (library layout). Otherwise fall back to the V7
    project sub-directory layout (v7_doc_a / v7_doc_b).
    """
    lib_dir = st.session_state.get(f"v7_lib_{doc_key}_dir")
    if lib_dir:
        return lib_dir
    return os.path.join(project_dir, f"v7_{doc_key}")


def _reset_v7_state():
    """Clear all v7_* document state keys from session state.

    Preserves v7_token_usage so the running token counter survives
    document reloads within the same browser session.
    """
    preserve = {"v7_token_usage"}
    for key in list(st.session_state.keys()):
        if key.startswith("v7_") and key not in preserve:
            del st.session_state[key]


# ======================================================================
# Processing Logic
# ======================================================================

def _process_text(pdf_bytes: bytes, project_dir: str, doc_key: str) -> dict:
    """Step 1: Extract full text, page_map, chunks. Save to vault."""
    doc_dir = _v7_doc_dir(project_dir, doc_key)
    os.makedirs(doc_dir, exist_ok=True)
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

    chunks_serializable = [
        {
            "text": c["text"],
            "page_numbers": c["page_numbers"],
            "primary_page": c["primary_page"],
            "chunk_index": c["chunk_index"],
        }
        for c in chunks
    ]
    with open(os.path.join(doc_dir, "chunks.json"), "w", encoding="utf-8") as f:
        json.dump(chunks_serializable, f, indent=2, ensure_ascii=False)

    with open(os.path.join(doc_dir, "page_texts.json"), "w", encoding="utf-8") as f:
        json.dump(
            {str(k): v for k, v in page_map["page_texts"].items()},
            f, indent=2, ensure_ascii=False,
        )

    originals_dir = os.path.join(doc_dir, "originals")
    os.makedirs(originals_dir, exist_ok=True)
    with open(os.path.join(originals_dir, "source.pdf"), "wb") as f:
        f.write(pdf_bytes)

    return {
        "page_count": page_count,
        "chunk_count": len(chunks),
        "text_length": len(full_text),
    }


def _render_range(project_dir: str, doc_key: str, start: int, end: int):
    """Step 2: Render a page range to disk. start/end are 1-based inclusive."""
    doc_dir = _v7_doc_dir(project_dir, doc_key)
    pdf_path = os.path.join(doc_dir, "originals", "source.pdf")
    # V8: Library layout stores PDF as original.pdf in the doc root
    if not os.path.exists(pdf_path):
        pdf_path = os.path.join(doc_dir, "original.pdf")

    if not os.path.exists(pdf_path):
        st.error("Original PDF not found. Please re-upload.")
        return []

    with open(pdf_path, "rb") as f:
        pdf_bytes = f.read()

    pages_dir = os.path.join(doc_dir, "pages")
    progress_bar = st.progress(0)
    status_text = st.empty()

    def on_progress(current, total):
        progress_bar.progress(current / total)
        status_text.text(f"Rendering page {start + current - 1} of {end}...")

    with VisualPDFProcessor(pdf_bytes) as proc:
        saved = proc.render_pages_to_disk(
            output_dir=pages_dir,
            start_page=start - 1,
            end_page=end,
            progress_callback=on_progress,
        )

    progress_bar.empty()
    status_text.empty()
    return saved


def _get_rendered_pages(project_dir: str, doc_key: str) -> set:
    """Scan the pages/ directory to find which pages have been rendered."""
    pages_dir = os.path.join(_v7_doc_dir(project_dir, doc_key), "pages")
    if not os.path.isdir(pages_dir):
        return set()
    rendered = set()
    for fname in os.listdir(pages_dir):
        if fname.startswith("page_") and fname.endswith(".png"):
            try:
                num = int(fname.replace("page_", "").replace(".png", ""))
                rendered.add(num)
            except ValueError:
                pass
    return rendered


def _load_page_texts(project_dir: str, doc_key: str) -> dict:
    """Load the per-page text dict from vault."""
    path = os.path.join(_v7_doc_dir(project_dir, doc_key), "page_texts.json")
    if not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)




# ======================================================================
# Mini Auditor (Per-Page LLM Comparison)
# ======================================================================

_MINI_AUDIT_PROMPT = """You are a financial document auditor comparing two versions of the same page.

DOCUMENT A (Original) - Page {page_num}:
---
{text_a}
---

DOCUMENT B (New/Modified) - Page {page_num}:
---
{text_b}
---

Analyze the differences and provide a concise audit report:

1. **Missing/Deleted Content** (CRITICAL): List any clauses, sentences, or data present in A but absent in B.
2. **Changed Numbers (YoY)**: List any numerical values that differ between the two versions (amounts, percentages, dates).
3. **Added Content**: List anything new in B that was not in A.

If the pages are identical, state "No differences detected."
Be concise - bullet points only, no lengthy explanations."""


def _track_tokens(input_text: str, output_text: str) -> int:
    """Estimate token usage and add to session counter. Returns estimated tokens."""
    est = (len(input_text) + len(output_text)) // 4
    st.session_state.v7_token_usage = st.session_state.get("v7_token_usage", 0) + est
    return est


def _run_mini_audit(
    text_a: str,
    text_b: str,
    page_num: int,
    provider: str,
    api_key: str,
    model: str,
) -> str:
    """Send page pair to LLM for comparison. Returns analysis text."""
    prompt = _MINI_AUDIT_PROMPT.format(
        page_num=page_num,
        text_a=text_a[:4000],
        text_b=text_b[:4000],
    )

    try:
        llm = build_llm(provider=provider, api_key=api_key, model=model)
        response = llm.invoke(prompt)
        result = response.content.strip()
        _track_tokens(prompt, result)
        return result
    except Exception as e:
        return f"Audit error: {e}"


# ======================================================================
# Page-Level Chat (V7.6)
# ======================================================================

_PAGE_CHAT_PROMPT = """You are a financial document auditor. The user is asking a follow-up question about Page {page_num}.

DOCUMENT A (Original) - Page {page_num}:
---
{text_a}
---

DOCUMENT B (New/Modified) - Page {page_num}:
---
{text_b}
---

Previous audit findings:
{audit_result}

User question: {question}

Provide a concise, specific answer based only on the page content above."""


def _run_page_chat(
    text_a: str,
    text_b: str,
    page_num: int,
    audit_result: str,
    question: str,
    provider: str,
    api_key: str,
    model: str,
) -> str:
    """Answer a follow-up question about a specific page pair."""
    prompt = _PAGE_CHAT_PROMPT.format(
        page_num=page_num,
        text_a=text_a[:4000],
        text_b=text_b[:4000],
        audit_result=audit_result[:2000] if audit_result else "No audit run yet.",
        question=question,
    )

    try:
        llm = build_llm(provider=provider, api_key=api_key, model=model)
        response = llm.invoke(prompt)
        result = response.content.strip()
        _track_tokens(prompt, result)
        return result
    except Exception as e:
        return f"Chat error: {e}"


# ======================================================================
# Dialog: Full-Size Page Viewer
# ======================================================================

@st.dialog("Page Viewer", width="large")
def _show_page_dialog(img_path: str, page_num: int, doc_label: str):
    """Modal dialog for full-resolution page viewing. Reads full-res PNG bytes from disk."""
    st.markdown(f"**{doc_label} - Page {page_num}**")
    if os.path.exists(img_path):
        # V7.7: Read bytes explicitly — passing a file path can cause Streamlit
        # to render a tiny thumbnail in some versions. Raw bytes always expand.
        with open(img_path, "rb") as f:
            img_bytes = f.read()
        st.image(img_bytes, caption=f"Page {page_num}", use_container_width=True)
    else:
        st.error(f"Image not found: {img_path}")


# ======================================================================
# Main UI
# ======================================================================

def render_visual_lab(project_manager, auth_manager=None, library_manager=None):
    """Render Tab 5: Visual Audit Lab (v2).

    Args:
        project_manager:  ProjectManager instance for V7 vault access (legacy).
        auth_manager:     AuthManager instance for model selector + API keys.
                          If None, Mini Auditor is disabled.
        library_manager:  V8 LibraryManager.  If provided, a library selector
                          is shown at the top so users can pick documents without
                          uploading.  Upload section still works as a fallback.
    """
    _init_v7_state()

    st.subheader("Visual Audit Lab")
    st.caption(
        "Page-aware visual comparison. Text is extracted for ALL pages instantly. "
        "Image rendering and LLM audits are on-demand."
    )

    # V7.7: Top-of-tab model selector (controls brain for all audits/chats)
    provider_v7, model_v7, api_key_v7 = None, None, None
    if auth_manager:
        provider_v7, model_v7 = auth_manager.render_tab_model_selector(USER_ID, "v7_head")
        if provider_v7 == "local_ollama":
            api_key_v7 = "local"
        else:
            api_key_v7 = auth_manager.get_api_key(USER_ID, provider_v7)

    # V7.6: Token usage counter — always visible, survives document reloads (V8)
    token_usage = st.session_state.get("v7_token_usage", 0)
    token_label = f"~{token_usage:,} tokens" if token_usage > 0 else "0 tokens  (no LLM calls yet)"
    st.metric(label="**Session Token Usage (est.)**", value=token_label)

    # ==================================================================
    # V8: Library Selector (primary source when library_manager present)
    # ==================================================================
    if library_manager:
        from tabs.library_tab import render_doc_pair_selector
        from config import DEFAULT_CLIENT_ID

        with st.expander(
            "📚 Select from Document Library",
            expanded=not st.session_state.v7_doc_a_ready,
        ):
            # allow_single=True → Doc B can be set to "None" for single-doc mode
            paths_a, paths_b = render_doc_pair_selector(
                library_manager,
                client_id=DEFAULT_CLIENT_ID,
                key_prefix="v7_lib",
                require_index=False,
                allow_single=True,
            )

            # Load button appears as soon as at least Doc A is chosen
            if paths_a is not None:
                b_label = paths_b["display_name"] if paths_b else "None (Single Doc Mode)"
                st.caption(f"Doc A: **{paths_a['display_name']}** · Doc B: **{b_label}**")

                if st.button("🚀 Load Document(s)", key="v7_lib_load_btn", type="primary"):
                    # Bridge library artifact layout → V7 session state
                    _reset_v7_state()
                    _init_v7_state()

                    a_dir = os.path.dirname(paths_a["original_pdf"])
                    st.session_state.v7_lib_doc_a_dir = a_dir
                    st.session_state.v7_project_dir = "library_mode"
                    st.session_state.v7_doc_a_ready = True
                    st.session_state.v7_doc_a_pages = paths_a["page_count"]
                    st.session_state.v7_rendered_a = _get_rendered_pages(
                        "library_mode", "doc_a"
                    )

                    if paths_b is not None:
                        b_dir = os.path.dirname(paths_b["original_pdf"])
                        st.session_state.v7_lib_doc_b_dir = b_dir
                        st.session_state.v7_doc_b_ready = True
                        st.session_state.v7_doc_b_pages = paths_b["page_count"]
                        st.session_state.v7_rendered_b = _get_rendered_pages(
                            "library_mode", "doc_b"
                        )
                        st.session_state.v7_loaded_project = (
                            f"{paths_a['display_name']} vs {paths_b['display_name']}"
                        )
                    else:
                        st.session_state.v7_loaded_project = (
                            f"{paths_a['display_name']}  (single doc)"
                        )

                    st.rerun()

    # --- Resolve project directory (for upload mode) ---
    if not st.session_state.v7_project_dir:
        import uuid
        project_id = f"v7_{uuid.uuid4().hex[:10]}"
        st.session_state.v7_project_dir = os.path.join(VAULT_PROJECTS_DIR, project_id)

    project_dir = st.session_state.v7_project_dir

    if st.session_state.v7_loaded_project:
        st.success(f"Loaded: {st.session_state.v7_loaded_project}")

    # ==================================================================
    # Section A: Upload & Process
    # ==================================================================
    st.markdown("---")
    st.markdown("### Upload & Process")

    col_a, col_b = st.columns(2)

    with col_a:
        st.markdown("**Document A (Original)**")
        doc_a_file = st.file_uploader("Upload Doc A", type=["pdf"], key="v7_upload_a")

    with col_b:
        st.markdown("**Document B (New/Modified)**")
        doc_b_file = st.file_uploader("Upload Doc B", type=["pdf"], key="v7_upload_b")

    # Process uploads (text extraction - always full)
    for doc_file, doc_key, ready_key, pages_key in [
        (doc_a_file, "doc_a", "v7_doc_a_ready", "v7_doc_a_pages"),
        (doc_b_file, "doc_b", "v7_doc_b_ready", "v7_doc_b_pages"),
    ]:
        if doc_file and not st.session_state[ready_key]:
            label = "A" if doc_key == "doc_a" else "B"
            with st.spinner(f"Extracting text from Doc {label} (all pages)..."):
                pdf_bytes = doc_file.getvalue()
                info = _process_text(pdf_bytes, project_dir, doc_key)

            st.session_state[ready_key] = True
            st.session_state[pages_key] = info["page_count"]
            st.success(
                f"Doc {label}: {info['page_count']} pages, "
                f"{info['chunk_count']} chunks, "
                f"{info['text_length']:,} chars."
            )

    # Status display
    for doc_key, ready_key, pages_key, label in [
        ("doc_a", "v7_doc_a_ready", "v7_doc_a_pages", "A"),
        ("doc_b", "v7_doc_b_ready", "v7_doc_b_pages", "B"),
    ]:
        if st.session_state[ready_key]:
            rendered = _get_rendered_pages(project_dir, doc_key)
            state_key = f"v7_rendered_{doc_key[-1]}"
            st.session_state[state_key] = rendered
            st.info(
                f"Doc {label}: {st.session_state[pages_key]} pages, "
                f"{len(rendered)} images rendered."
            )

    # ==================================================================
    # Image Rendering Range
    # ==================================================================
    if st.session_state.v7_doc_a_ready or st.session_state.v7_doc_b_ready:
        st.markdown("---")
        st.markdown("### Image Rendering (On-Demand)")
        st.caption("Select pages to render as thumbnails. They accumulate across runs.")

        max_pages = max(st.session_state.v7_doc_a_pages, st.session_state.v7_doc_b_pages, 1)
        default_end = min(max_pages, 10)

        page_range = st.slider(
            "Page range to render",
            min_value=1,
            max_value=max_pages,
            value=(1, default_end),
            key="v7_page_range",
            help="Images accumulate - render 1-10, then 11-20 later.",
        )
        range_start, range_end = page_range

        st.caption(f"Pages **{range_start}**-**{range_end}** ({range_end - range_start + 1} pages)")

        if st.button("Render Images", type="primary", key="v7_render_btn"):
            for doc_key, ready_key in [("doc_a", "v7_doc_a_ready"), ("doc_b", "v7_doc_b_ready")]:
                if not st.session_state[ready_key]:
                    continue
                label = "A" if doc_key == "doc_a" else "B"
                st.markdown(f"**Rendering Doc {label}...**")
                saved = _render_range(project_dir, doc_key, range_start, range_end)
                st.success(f"Doc {label}: {len(saved)} images saved.")

            st.session_state.v7_rendered_a = _get_rendered_pages(project_dir, "doc_a")
            st.session_state.v7_rendered_b = _get_rendered_pages(project_dir, "doc_b")
            st.rerun()

    # ==================================================================
    # Section B: Card View + Mini Auditor
    # ==================================================================
    if st.session_state.v7_doc_a_ready and st.session_state.v7_doc_b_ready:
        st.markdown("---")
        st.markdown("### Side-by-Side Comparison")

        page_texts_a = _load_page_texts(project_dir, "doc_a")
        page_texts_b = _load_page_texts(project_dir, "doc_b")
        rendered_a = st.session_state.v7_rendered_a
        rendered_b = st.session_state.v7_rendered_b
        total_a = st.session_state.v7_doc_a_pages
        total_b = st.session_state.v7_doc_b_pages
        max_display = max(total_a, total_b)

        if not rendered_a and not rendered_b:
            st.warning("No images rendered yet. Use the slider above to render a range.")
            return

        display_range = st.slider(
            "View pages",
            min_value=1,
            max_value=max_display,
            value=(1, min(max_display, 5)),
            key="v7_view_range",
        )

        for page_num in range(display_range[0], display_range[1] + 1):
            _render_page_pair(
                project_dir, page_num,
                page_texts_a, page_texts_b,
                rendered_a, rendered_b,
                total_a, total_b,
                provider_v7, api_key_v7, model_v7,
            )

    # ==================================================================
    # Section B2: Single-Doc View (Doc A only — no comparison)
    # ==================================================================
    if st.session_state.v7_doc_a_ready and not st.session_state.v7_doc_b_ready:
        st.markdown("---")
        st.markdown("### Single Document View — Doc A")
        st.caption("No Doc B loaded. Showing Doc A pages only.")

        page_texts_a = _load_page_texts(project_dir, "doc_a")
        rendered_a = st.session_state.v7_rendered_a
        total_a = st.session_state.v7_doc_a_pages

        if not rendered_a:
            st.warning("No images rendered yet. Use the slider above to render a range.")
        else:
            display_range = st.slider(
                "View pages",
                min_value=1,
                max_value=max(total_a, 1),
                value=(1, min(total_a, 5)),
                key="v7_view_range_single",
            )
            for page_num in range(display_range[0], display_range[1] + 1):
                with st.expander(f"Page {page_num}", expanded=(page_num <= 2)):
                    _render_single_card(
                        project_dir, "doc_a", "Doc A",
                        page_num, page_texts_a, rendered_a, total_a,
                    )

    # --- Reset ---
    st.markdown("---")
    if st.button("Reset Visual Lab", key="v7_reset"):
        _reset_v7_state()
        st.rerun()


# ======================================================================
# Page Pair Rendering (one expander per page)
# ======================================================================

def _render_page_pair(
    project_dir, page_num,
    texts_a, texts_b,
    rendered_a, rendered_b,
    total_a, total_b,
    provider, api_key, model,
):
    """Render one page pair: side-by-side cards + optional Mini Auditor."""
    with st.expander(f"Page {page_num}", expanded=(page_num <= 2)):
        col_left, col_right = st.columns(2)

        with col_left:
            st.markdown("**Document A (Original)**")
            _render_single_card(project_dir, "doc_a", "Doc A", page_num, texts_a, rendered_a, total_a)

        with col_right:
            st.markdown("**Document B (New)**")
            _render_single_card(project_dir, "doc_b", "Doc B", page_num, texts_b, rendered_b, total_b)

        # --- Mini Auditor ---
        text_a = texts_a.get(str(page_num), "")
        text_b = texts_b.get(str(page_num), "")

        if text_a and text_b and provider and api_key:
            cached = st.session_state.v7_audit_cache.get(page_num)

            if cached:
                st.markdown("**Mini Audit Result:**")
                st.info(cached)
            else:
                if st.button(f"Audit Page {page_num}", key=f"v7_audit_btn_{page_num}"):
                    with st.spinner(f"Auditing page {page_num}..."):
                        result = _run_mini_audit(text_a, text_b, page_num, provider, api_key, model)

                    st.session_state.v7_audit_cache[page_num] = result
                    st.markdown("**Mini Audit Result:**")
                    st.info(result)

            # --- V7.6: Page-Level Chat ---
            audit_context = st.session_state.v7_audit_cache.get(page_num, "")
            chat_history = st.session_state.v7_chat_cache.get(page_num, [])

            # Display previous chat for this page
            for entry in chat_history:
                st.markdown(f"> **Q:** {entry['q']}")
                st.markdown(f"**A:** {entry['a']}")

            question = st.text_input(
                "Ask about this page...",
                key=f"v7_chat_input_{page_num}",
                placeholder="e.g., What changed in the revenue figures?",
            )
            if question:
                with st.spinner("Thinking..."):
                    answer = _run_page_chat(
                        text_a, text_b, page_num,
                        audit_context, question,
                        provider, api_key, model,
                    )
                # Append to chat cache
                if page_num not in st.session_state.v7_chat_cache:
                    st.session_state.v7_chat_cache[page_num] = []
                st.session_state.v7_chat_cache[page_num].append({"q": question, "a": answer})
                st.markdown(f"**A:** {answer}")

        elif text_a and text_b and not provider:
            st.caption("Configure an API key in the sidebar to enable per-page audits.")


def _render_single_card(project_dir, doc_key, doc_label, page_num, page_texts, rendered_pages, total_pages):
    """Render one side of the card: thumbnail + zoom button + text."""
    if page_num > total_pages:
        st.caption(f"(Document has only {total_pages} pages)")
        return

    # Thumbnail + Zoom
    if page_num in rendered_pages:
        img_path = os.path.join(
            _v7_doc_dir(project_dir, doc_key), "pages", f"page_{page_num:03d}.png"
        )
        if os.path.exists(img_path):
            st.image(img_path, caption=f"Page {page_num}", width=320)
            if st.button(
                f"Zoom Page {page_num}",
                key=f"v7_zoom_{doc_key}_{page_num}",
                type="primary",
                use_container_width=True,
            ):
                _show_page_dialog(img_path, page_num, doc_label)
        else:
            st.warning(f"Image file missing for page {page_num}")
    else:
        st.info(f"Page {page_num} - not yet rendered.")

    # Text preview
    text = page_texts.get(str(page_num), "")
    if text:
        with st.expander(f"Text ({len(text):,} chars)", expanded=False):
            st.text(text[:2000] + ("..." if len(text) > 2000 else ""))
    else:
        st.caption("(No text for this page)")


