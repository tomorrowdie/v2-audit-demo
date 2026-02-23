"""
V8 Tab 6: Data Extraction Lab  (Phase 8C — Live)

Four-phase workflow:
  Phase A — Select document
  Phase B — Range slider + PyMuPDF page analysis → pre-flight cost table
  Phase C — Live extraction (Qwen-VL-Max / Qwen-Max) with per-page error handling
             Falls back to mock data if no API key is configured or a page fails.
  Phase D — Memory-safe st.container(height=720) scrolling card view

Cost logging:
  Every live page extraction is logged to usage_log via auth_manager.db.log_usage().
  This feeds the Cost Center (Tab 7) with real per-operation costs.

Architecture (CTO Arch Report 2026-02-19):
  - PyMuPDF classify_page_range() auto-routes pages to cheapest model (zero API cost)
  - extract_page_live() in xbrl_engine.py does the real LLM call
  - rapidfuzz tag_line_items() post-matches labels → XBRL concept IDs (zero API cost)
  - File paths (not bytes) in st.session_state — memory-safe for large batches
"""
import json
import os
import random
from datetime import datetime as _dt

import pandas as pd
import streamlit as st

from config import DEFAULT_CLIENT_ID, estimate_cost
from core.library_manager import LibraryManager
from core.pdf_processor import classify_page_range
from core.xbrl_engine import (
    tag_line_items,
    render_prompt_snippet,
    summarise_tagging,
    extract_page_live,
)
from core.auth import auth_manager
from core.auth.registry import build_llm

try:
    from core.export_engine import generate_audit_word_report
    _DOCX_AVAILABLE = True
except ImportError:
    _DOCX_AVAILABLE = False

try:
    from core.pdf_visual_processor import VisualPDFProcessor
    _VISUAL_PROC_AVAILABLE = True
except ImportError:
    _VISUAL_PROC_AVAILABLE = False

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
_USER_ID = "dev_admin"   # matches app.py USER_ID

# Correct provider key (must match core/auth/registry.py PROVIDER_SPECS)
_DEFAULT_PROVIDER    = "alibaba"
_DEFAULT_TEXT_MODEL  = "qwen-max"
_DEFAULT_VISION_MODEL = "qwen-vl-max"

# Per-provider vision model mapping (auto-selected when page_type == "vision")
_VISION_MODEL_FOR_PROVIDER: dict[str, str | None] = {
    "alibaba":     "qwen-vl-max",
    "openai":      "gpt-4o",                        # natively multimodal
    "anthropic":   "claude-3-5-sonnet-20240620",    # natively multimodal
    "google":      "gemini-2.0-flash",              # natively multimodal
    "local_ollama": None,                           # no vision → text-mode fallback
}

# Estimated token budgets per page type (heuristic — real varies with image size)
_TEXT_INPUT_TOKENS    = 800
_TEXT_OUTPUT_TOKENS   = 400
_VISION_INPUT_TOKENS  = 1_500
_VISION_OUTPUT_TOKENS = 600

_MAX_RANGE_PAGES = 50   # Safety cap for batches


# ===========================================================================
# Mock Extraction  (fallback when no API key or live call fails)
# ===========================================================================
_INCOME_POOL = [
    ("Turnover",               "HKD {:,}"),
    ("Cost of Goods Sold",     "HKD {:,}"),
    ("Gross Profit",           "HKD {:,}"),
    ("Administrative Costs",   "HKD {:,}"),
    ("Selling & Distribution", "HKD {:,}"),
    ("EBIT",                   "HKD {:,}"),
    ("Interest Expense",       "HKD {:,}"),
    ("Taxation",               "HKD {:,}"),
    ("Profit After Tax",       "HKD {:,}"),
]
_BALANCE_POOL = [
    ("Fixed Assets",           "HKD {:,}"),
    ("Current Assets",         "HKD {:,}"),
    ("Cash at Bank",           "HKD {:,}"),
    ("Total Assets",           "HKD {:,}"),
    ("Current Liabilities",    "HKD {:,}"),
    ("Long-term Debt",         "HKD {:,}"),
    ("Total Liabilities",      "HKD {:,}"),
    ("Shareholders' Equity",   "HKD {:,}"),
]
_CASHFLOW_POOL = [
    ("Cash from Operations",         "HKD {:,}"),
    ("Net Cash Used in Investing",   "HKD {:,}"),
    ("Net Cash from Financing",      "HKD {:,}"),
    ("Cash & Cash Equivalents",      "HKD {:,}"),
]


def _mock_extract_page(
    img_path: str,
    paths: dict,
    page_num: int,
    page_type: str,
    status: str = "mock",
    error_msg: str = "",
) -> dict:
    """
    Return deterministic mock extraction output.
    Used as fallback when no API key is configured, or when a live call fails.
    """
    rng = random.Random(page_num * 31337)
    bucket = page_num % 3
    if bucket == 0:
        pool, title, section = _INCOME_POOL, "Consolidated Income Statement", "Income Statement"
    elif bucket == 1:
        pool, title, section = _BALANCE_POOL, "Consolidated Balance Sheet", "Balance Sheet"
    else:
        pool, title, section = _CASHFLOW_POOL, "Cash Flow Statement", "Cash Flow"

    n_items  = rng.randint(4, min(len(pool), 7))
    selected = rng.sample(pool, n_items)
    base     = rng.randint(50_000_000, 2_000_000_000)

    raw_items = []
    for label, fmt in selected:
        value = round(rng.randint(int(base * 0.05), int(base * 1.5)) / 100_000) * 100_000
        raw_items.append({"label": label, "value": fmt.format(value),
                          "unit": "HKD", "period": "FY2024", "section": section})

    tagged_items = tag_line_items(raw_items)
    tag_stats    = summarise_tagging(tagged_items)

    return {
        "_meta": {
            "source_doc":        paths.get("doc_id", "unknown"),
            "display_name":      paths.get("display_name", ""),
            "page":              page_num,
            "extraction_method": "mock_poc",
            "extraction_status": status,
            "page_type_routed":  page_type,
            "image_available":   os.path.exists(img_path) if img_path else False,
            "xbrl_tagged":       f"{tag_stats['tagged']}/{tag_stats['total']} concepts",
            "input_tokens":      0,
            "output_tokens":     0,
            "error_msg":         error_msg,
            "note": (
                "MOCK DATA — no API key configured." if status == "mock"
                else f"MOCK FALLBACK — live extraction failed: {error_msg[:120]}"
            ),
        },
        "title":      title,
        "line_items": tagged_items,
    }


# ===========================================================================
# Live extraction orchestrator (wraps xbrl_engine.extract_page_live)
# ===========================================================================

def _run_live_extraction(
    img_path: str,
    pdf_path: str,
    page_num: int,
    page_type: str,
    provider: str,
    text_model: str,
    api_key: str,
    paths: dict,
) -> tuple:
    """
    Attempt live extraction for one page.

    Routing logic:
      - "vision" pages → vision model for this provider
                         If no vision model or no rendered image → retry as "text"
      - "text"  pages → selected text model

    Returns:
        (result_dict, in_tok, out_tok, actual_model_used, actual_page_type)
    Raises:
        Exception — caller handles per-page fallback to mock.
    """
    vision_model = _VISION_MODEL_FOR_PROVIDER.get(provider)

    if page_type == "vision" and vision_model:
        # Build vision LLM
        vision_llm = build_llm(provider=provider, api_key=api_key,
                               model=vision_model, temperature=0.0)
        try:
            result, in_tok, out_tok = extract_page_live(
                img_path, pdf_path, page_num, "vision", vision_llm, paths
            )
            return result, in_tok, out_tok, vision_model, "vision"

        except FileNotFoundError:
            # Image not rendered → silently fall through to text mode
            pass
        # (falls through to text mode)

    # Text mode (also handles: vision provider=None, or vision image missing)
    text_llm = build_llm(provider=provider, api_key=api_key,
                         model=text_model, temperature=0.0)
    result, in_tok, out_tok = extract_page_live(
        img_path, pdf_path, page_num, "text", text_llm, paths
    )
    return result, in_tok, out_tok, text_model, "text"


# ===========================================================================
# V9: HITL Editor Helpers
# ===========================================================================

# Columns surfaced in the st.data_editor (order matters for display)
_DISPLAY_COLS = ["label", "value", "unit", "period", "xbrl_concept"]


def _items_to_df(items: list[dict]) -> pd.DataFrame:
    """
    Convert a line_items list into a normalised DataFrame for st.data_editor.

    Missing columns are added as empty strings; all values cast to str so
    the editor never tries to render mixed numeric / NaN types.
    """
    if not items:
        return pd.DataFrame(columns=_DISPLAY_COLS)
    df = pd.DataFrame(items)
    for col in _DISPLAY_COLS:
        if col not in df.columns:
            df[col] = ""
    return df[_DISPLAY_COLS].fillna("").astype(str)


def _format_page_as_text(
    doc_name: str,
    page_num: int,
    title: str,
    items: list[dict],
    notes: str,
    version: str = "AI Raw",
    mode: str = "table",
    prose_text: str = "",
) -> str:
    """
    Render extracted (or human-edited) content as clean plain text.

    mode='table'  → columnar layout from items list.
    mode='prose'  → prose_text rendered verbatim.

    Suitable for direct paste into Word or InDesign's 'Place' command.
    """
    sep  = "─" * 72
    head = "=" * 72

    parts = [
        head,
        f"  {doc_name}  —  Page {page_num}",
        f"  {title}",
        head,
        "",
    ]

    if mode == "prose":
        if prose_text.strip():
            parts += prose_text.splitlines()
        else:
            parts.append("(No prose content entered for this page)")
    else:
        if items:
            max_w = max((len(str(i.get("label", ""))) for i in items), default=10)
            col_w = max(max_w + 2, 28)
            parts += [
                f"{'Label':<{col_w}}  {'Value':<22}  {'Unit':<8}  {'Period'}",
                sep,
            ]
            for item in items:
                parts.append(
                    f"{str(item.get('label','')):<{col_w}}"
                    f"  {str(item.get('value','')):<22}"
                    f"  {str(item.get('unit','')):<8}"
                    f"  {str(item.get('period',''))}"
                )
        else:
            parts.append("(No line items extracted for this page)")

    parts.append("")
    if notes.strip():
        parts += ["Auditor Notes:", sep[:40], notes.strip(), ""]

    parts += [
        sep,
        f"Generated : {_dt.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
        f"Version   : {version}",
    ]
    return "\n".join(parts)


def _detect_default_mode(res: dict) -> str:
    """
    Infer the best default editing mode from a single AI extraction result.

    Returns 'prose' when:
      - The result contains a non-empty 'text_block' or 'prose_text' field.
      - The line_items list is empty (nothing structured was extracted).
    Returns 'table' otherwise.
    """
    if res.get("text_block") or res.get("prose_text"):
        return "prose"
    if not res.get("line_items"):
        return "prose"
    return "table"


# ===========================================================================
# Main Tab Renderer
# ===========================================================================

def render_data_extraction_tab(
    library_manager: LibraryManager,
    client_id: str = DEFAULT_CLIENT_ID,
) -> None:
    """Render Tab 6: Data Extraction Lab — Phase 8C Live."""

    st.subheader("Data Extraction Lab")
    st.caption(
        "Extract structured JSON (XBRL-lite) from document pages using AI vision models. "
        "Auto-routes pages between text and vision models to minimise cost."
    )

    # ------------------------------------------------------------------
    # Phase A — Document Selection
    # ------------------------------------------------------------------
    st.markdown("#### Phase A — Select Document")

    docs = library_manager.list_documents(client_id=client_id, status_filter=None)
    if not docs:
        st.info("No documents in library. Upload PDFs in the Library tab first.")
        return

    doc_map       = {d["display_name"]: d for d in docs}
    selected_name = st.selectbox("Document", list(doc_map.keys()), key="dex_doc_sel")
    selected_doc  = doc_map[selected_name]
    page_count    = selected_doc.get("page_count", 0)
    paths         = library_manager.resolve_paths(selected_doc["id"])

    caps     = selected_doc.get("capabilities", {})
    rendered = caps.get("pages_rendered", 0)

    col_a, col_b, col_c = st.columns(3)
    with col_a:
        st.metric("Total Pages",    page_count or "Unknown")
    with col_b:
        st.metric("Pages Rendered", rendered)
    with col_c:
        text_ready = bool(paths and paths.get("text") and os.path.exists(paths["text"]))
        st.metric("Text Ready", "✅" if text_ready else "❌")

    if page_count < 1:
        st.warning("Page count not recorded — check the Library tab.")
        return

    st.markdown("---")

    # ------------------------------------------------------------------
    # Phase B — Range Slider + Page Analysis
    # ------------------------------------------------------------------
    st.markdown("#### Phase B — Select Range & Analyze")

    range_val = st.slider(
        "Page range",
        min_value=1,
        max_value=page_count,
        value=(1, min(10, page_count)),
        step=1,
        key="dex_range_slider",
        help=f"PoC cap: {_MAX_RANGE_PAGES} pages per batch. Start small to validate quality.",
    )
    start_page, end_page = range_val
    n_pages = end_page - start_page + 1

    if n_pages > _MAX_RANGE_PAGES:
        end_page = start_page + _MAX_RANGE_PAGES - 1
        n_pages  = _MAX_RANGE_PAGES
        st.warning(f"Range capped at {_MAX_RANGE_PAGES} pages.")

    st.caption(
        f"Selected: pages {start_page}–{end_page}  ({n_pages} pages)  |  "
        f"Rendered images: {rendered}"
    )

    if st.button("📊 Analyze Pages", key="dex_analyze_btn"):
        pdf_path = (paths or {}).get("original_pdf", "")
        if not pdf_path or not os.path.exists(pdf_path):
            st.error("Original PDF not found in library vault. Re-upload via the Library tab.")
        else:
            with st.spinner(f"Classifying {n_pages} pages with PyMuPDF…"):
                classification = classify_page_range(pdf_path, start_page, end_page)
            st.session_state["dex_classification"]  = classification
            st.session_state["dex_preflight_range"] = (start_page, end_page)
            st.session_state["dex_preflight_doc"]   = selected_doc["id"]
            st.session_state.pop("dex_results",      None)
            st.session_state.pop("dex_result_range", None)
            st.rerun()

    # Guard: only show pre-flight if analysis matches current selection
    classification  = st.session_state.get("dex_classification")
    preflight_range = st.session_state.get("dex_preflight_range")
    preflight_doc   = st.session_state.get("dex_preflight_doc")

    if (
        classification is None
        or preflight_range != (start_page, end_page)
        or preflight_doc   != selected_doc["id"]
    ):
        st.info("ℹ️ Click **📊 Analyze Pages** to classify page content and see the cost estimate.")
        return

    # ------------------------------------------------------------------
    # Pre-flight Cost Table
    # ------------------------------------------------------------------
    st.markdown("---")
    st.markdown("**Pre-flight: Model Routing & Cost Estimate**")

    rows       = []
    total_cost = 0.0
    n_text     = 0
    n_vision   = 0
    pages_dir  = (paths or {}).get("pages_dir", "")

    for pn in range(start_page, end_page + 1):
        ptype = classification.get(pn, "text")
        if ptype == "vision":
            in_tok, out_tok = _VISION_INPUT_TOKENS, _VISION_OUTPUT_TOKENS
            n_vision += 1
        else:
            in_tok, out_tok = _TEXT_INPUT_TOKENS, _TEXT_OUTPUT_TOKENS
            n_text  += 1
        cost        = estimate_cost(_DEFAULT_PROVIDER,
                                    _DEFAULT_VISION_MODEL if ptype == "vision" else _DEFAULT_TEXT_MODEL,
                                    in_tok, out_tok)
        total_cost += cost
        img_ready   = pages_dir and os.path.exists(os.path.join(pages_dir, f"page_{pn:03d}.png"))
        rows.append({
            "Page":        pn,
            "Type":        "🖼️ Vision" if ptype == "vision" else "📄 Text",
            "Model":       _DEFAULT_VISION_MODEL if ptype == "vision" else _DEFAULT_TEXT_MODEL,
            "~In Tok":     in_tok,
            "~Out Tok":    out_tok,
            "Est. Cost":   f"${cost:.5f}",
            "Image":       "✅" if img_ready else "⚠️",
        })

    col1, col2, col3, col4 = st.columns(4)
    with col1: st.metric("Pages",          n_pages)
    with col2: st.metric("Text Pages",     n_text,   help=f"→ {_DEFAULT_TEXT_MODEL}")
    with col3: st.metric("Vision Pages",   n_vision, help=f"→ {_DEFAULT_VISION_MODEL}")
    with col4: st.metric("Est. Total Cost", f"${total_cost:.4f}")

    st.caption(
        f"Auto-routing: **{n_vision} vision page(s)** (tables/charts detected) → "
        f"`{_DEFAULT_VISION_MODEL}`;  **{n_text} text page(s)** → `{_DEFAULT_TEXT_MODEL}`."
    )

    with st.expander(f"📋 Page-by-page routing ({n_pages} rows)", expanded=(n_pages <= 15)):
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    with st.expander("🧬 XBRL concept map injected into each prompt (~500 tokens)"):
        st.code(render_prompt_snippet(), language="text")
        st.caption(
            "Tier 1 core concepts guide the LLM. **rapidfuzz** maps extracted labels "
            "→ XBRL concept IDs locally after each call (zero API cost)."
        )

    # ------------------------------------------------------------------
    # API Configuration (model selector + key status)
    # ------------------------------------------------------------------
    st.markdown("---")
    st.markdown("**API Configuration**")

    provider, text_model = auth_manager.render_tab_model_selector(_USER_ID, "dex")
    api_key = auth_manager.get_api_key(_USER_ID, provider) if provider != "local_ollama" else "local"
    vision_model = _VISION_MODEL_FOR_PROVIDER.get(provider, _DEFAULT_VISION_MODEL)

    if api_key:
        st.success(f"✅ API key configured for **{provider}**")
        if vision_model:
            st.caption(
                f"Routing plan: text pages → `{text_model}`  |  "
                f"vision pages → `{vision_model}` (auto)"
            )
        else:
            st.caption(
                f"Provider **{provider}** has no vision model. "
                "Vision pages will use text-mode extraction with fitz."
            )
    else:
        st.warning(
            f"⚠️ No API key for **{provider}**. "
            "Configure it in the sidebar. Extraction will use mock data."
        )

    st.markdown("---")

    # ------------------------------------------------------------------
    # Extract Button
    # ------------------------------------------------------------------
    btn_label = (
        "🚀 Extract Selected Pages (Live)"
        if api_key
        else "🚀 Extract Selected Pages (Mock — no API key)"
    )
    if st.button(btn_label, type="primary", key="dex_extract_btn"):
        results  = {}
        pdf_path = (paths or {}).get("original_pdf", "")
        progress = st.progress(0, text="Initialising…")

        for idx, pn in enumerate(range(start_page, end_page + 1)):
            ptype    = classification.get(pn, "text")
            img_path = os.path.join(pages_dir, f"page_{pn:03d}.png") if pages_dir else ""
            progress.progress(
                int(idx / n_pages * 100),
                text=f"Page {pn}/{end_page}  [{ptype}]…",
            )

            if api_key:
                # --- Live extraction ---
                try:
                    result, in_tok, out_tok, actual_model, actual_ptype = _run_live_extraction(
                        img_path=img_path,
                        pdf_path=pdf_path,
                        page_num=pn,
                        page_type=ptype,
                        provider=provider,
                        text_model=text_model,
                        api_key=api_key,
                        paths=paths or {},
                    )
                    # --- Cost Logging ---
                    cost = estimate_cost(provider, actual_model, in_tok, out_tok)
                    auth_manager.db.log_usage({
                        "session_id":     st.session_state.get("app_session_id", "dex_tab"),
                        "client_id":      client_id,
                        "document_id":    selected_doc["id"],
                        "operation":      "data_extraction",
                        "model_provider": provider,
                        "model_name":     actual_model,
                        "input_tokens":   in_tok,
                        "output_tokens":  out_tok,
                        "estimated_cost": cost,
                    })
                    if "shared_token_usage" in st.session_state:
                        st.session_state.shared_token_usage["input"]  += in_tok
                        st.session_state.shared_token_usage["output"] += out_tok

                except Exception as exc:
                    # Per-page graceful fallback — don't crash the whole batch
                    result = _mock_extract_page(
                        img_path, paths or {}, pn, ptype,
                        status="error",
                        error_msg=str(exc),
                    )

            else:
                # --- Mock fallback (no API key) ---
                result = _mock_extract_page(img_path, paths or {}, pn, ptype, status="mock")

            results[pn] = result

        progress.progress(100, text="✅ Done.")
        progress.empty()
        st.session_state["dex_results"]      = results
        st.session_state["dex_result_range"] = (start_page, end_page)
        st.session_state["dex_result_doc"]   = selected_name

        # Auto-save ai_raw versions to vault.db so auditors can restore
        # their session even after a browser refresh or server restart.
        for _pn, _res in results.items():
            auth_manager.db.save_draft(
                document_id=selected_doc["id"],
                page_number=_pn,
                version_type="ai_raw",
                line_items=_res.get("line_items", []),
                notes="",
                saved_by=_USER_ID,
            )

        st.rerun()

    # ------------------------------------------------------------------
    # Phase D — Human-in-the-Loop Results View  (V9.1)
    # ------------------------------------------------------------------
    results = st.session_state.get("dex_results")
    if not results:
        return

    stale = (
        st.session_state.get("dex_result_range") != (start_page, end_page)
        or st.session_state.get("dex_result_doc") != selected_name
    )
    if stale:
        st.info("Previous results exist for a different range/document. Re-analyze and extract to refresh.")
        return

    st.markdown("---")
    st.markdown(f"#### Phase D — Results  ·  `{selected_name}`  ·  pages {start_page}–{end_page}")

    doc_id = selected_doc["id"]

    # ---- Summary metrics ----
    all_items   = [item for res in results.values() for item in res.get("line_items", [])]
    live_pages  = sum(1 for r in results.values() if r["_meta"].get("extraction_status") == "live_ok")
    error_pages = sum(1 for r in results.values() if r["_meta"].get("extraction_status") == "error")
    mock_pages  = len(results) - live_pages - error_pages

    stat1, stat2, stat3, stat4 = st.columns(4)
    with stat1: st.metric("Total Pages",    len(results))
    with stat2: st.metric("Live Extracted", live_pages,  help="Real API calls succeeded")
    with stat3: st.metric("Mock/Fallback",  mock_pages,  help="No API key or fallback")
    with stat4: st.metric("Errors",         error_pages, delta_color="inverse",
                          help="Live call failed; mock shown")

    if all_items:
        stats = summarise_tagging(all_items)
        x1, x2, x3 = st.columns(3)
        with x1: st.metric("Line Items",  stats["total"])
        with x2: st.metric("XBRL Tagged", stats["tagged"])
        with x3: st.metric("Coverage",    f"{stats['coverage_pct']}%")
        st.caption(
            "**XBRL tagging via rapidfuzz** — local, zero API cost. "
            "Add aliases to `data/xbrl_core_demo.json` to improve coverage."
        )

    # ---- Auto-Pour (moved before export so draft state is ready) ----
    # Guard: only initialise if the key is absent (preserves in-progress edits).
    # Priority: human_edited DB draft → detect mode from AI result → ai_raw.
    for _pn, _res in results.items():
        _edit_key  = f"dex_edit_{_pn}"
        _notes_key = f"dex_notes_{_pn}"
        _mode_key  = f"dex_mode_{_pn}"
        _prose_key = f"dex_prose_{_pn}"

        if _edit_key not in st.session_state:
            _db_draft = auth_manager.db.get_draft(doc_id, _pn, "human_edited")
            if _db_draft:
                _content = _db_draft["line_items"]  # may be list or dict
                if isinstance(_content, dict) and _content.get("_type") == "prose":
                    st.session_state[_mode_key]  = "prose"
                    st.session_state[_prose_key] = _content.get("text", "")
                    st.session_state[_edit_key]  = []
                else:
                    st.session_state[_mode_key]  = "table"
                    st.session_state[_edit_key]  = _content if isinstance(_content, list) else []
                    st.session_state[_prose_key] = ""
                st.session_state[_notes_key]                = _db_draft.get("notes", "")
                st.session_state[f"dex_edit_source_{_pn}"] = "db_restored"
            else:
                _def_mode = _detect_default_mode(_res)
                st.session_state[_mode_key]                 = _def_mode
                st.session_state[_edit_key]                 = list(_res.get("line_items", []))
                st.session_state[_prose_key]                = _res.get(
                    "text_block", _res.get("prose_text", "")
                )
                st.session_state[_notes_key]                = ""
                st.session_state[f"dex_edit_source_{_pn}"] = "ai_raw"

    # ---- Build page-draft list for bulk exports (uses post-Auto-Pour state) ----
    _page_drafts = [
        {
            "page_number": pn,
            "title":       results[pn].get("title", f"Page {pn}"),
            "content": (
                st.session_state.get(f"dex_edit_{pn}", results[pn].get("line_items", []))
                if st.session_state.get(f"dex_mode_{pn}", "table") == "table"
                else {
                    "_type": "prose",
                    "text":  st.session_state.get(
                        f"dex_prose_widget_{pn}",
                        st.session_state.get(f"dex_prose_{pn}", ""),
                    ),
                }
            ),
            "notes": st.session_state.get(
                f"dex_notes_widget_{pn}",
                st.session_state.get(f"dex_notes_{pn}", ""),
            ),
        }
        for pn in sorted(results.keys())
    ]

    # ---- Bulk export buttons ----
    dl_c1, dl_c2, dl_c3 = st.columns(3)

    with dl_c1:
        st.download_button(
            label="⬇️ Download All Pages (JSON)",
            data=json.dumps(
                {
                    "_export_meta": {
                        "document":         selected_name,
                        "pages":            f"{start_page}–{end_page}",
                        "live_pages":       live_pages,
                        "total_line_items": len(all_items),
                    },
                    "pages": {str(pn): res for pn, res in sorted(results.items())},
                },
                indent=2, ensure_ascii=False,
            ),
            file_name=f"extraction_{doc_id}_p{start_page:03d}-p{end_page:03d}.json",
            mime="application/json",
            key="dex_download_all_btn",
        )

    with dl_c2:
        all_txt = ("\n\n" + "=" * 72 + "\n\n").join(
            _format_page_as_text(
                selected_name,
                d["page_number"],
                d["title"],
                d["content"] if isinstance(d["content"], list) else [],
                d["notes"],
                version=(
                    "Human-Edited"
                    if st.session_state.get(f"dex_edit_source_{d['page_number']}") == "saved"
                    else "AI Raw"
                ),
                mode=st.session_state.get(f"dex_mode_{d['page_number']}", "table"),
                prose_text=(
                    d["content"].get("text", "")
                    if isinstance(d["content"], dict) else ""
                ),
            )
            for d in _page_drafts
        )
        st.download_button(
            label="📄 Export All Pages (.txt)",
            data=all_txt,
            file_name=f"extraction_{doc_id}_p{start_page:03d}-p{end_page:03d}.txt",
            mime="text/plain",
            key="dex_download_all_txt_btn",
        )

    with dl_c3:
        if _DOCX_AVAILABLE:
            try:
                _docx_bytes = generate_audit_word_report(
                    _page_drafts, doc_title=selected_name
                )
                st.download_button(
                    label="📝 Export All Pages (.docx)",
                    data=_docx_bytes,
                    file_name=f"extraction_{doc_id}_p{start_page:03d}-p{end_page:03d}.docx",
                    mime=(
                        "application/vnd.openxmlformats-officedocument"
                        ".wordprocessingml.document"
                    ),
                    key="dex_download_all_docx_btn",
                )
            except Exception as _docx_err:
                st.warning(f"⚠️ Word export error: {_docx_err}")
        else:
            st.info("📝 Word export: add `python-docx` to requirements.txt")

    st.markdown("---")
    st.caption(
        f"Scroll through {len(results)} page(s).  "
        "Images streamed from disk — memory-safe for large batches.  "
        "**Switch modes freely (📊 Table / 📝 Prose), then 💾 Save Version.**"
    )

    # ---- Scrolling card view ----
    with st.container(height=720):
        for pn in sorted(results.keys()):
            res    = results[pn]
            meta   = res.get("_meta", {})
            status = meta.get("extraction_status", "mock")
            img_path = (
                os.path.join(pages_dir, f"page_{pn:03d}.png")
                if pages_dir else ""
            )

            # Extraction status badge
            if status == "live_ok":
                model_badge = f"✅ Live · `{meta.get('extraction_method', 'llm')}`"
            elif status == "error":
                model_badge = "❌ Error → Mock fallback"
            else:
                model_badge = "⚠️ Mock data"

            # Editor persistence badge
            edit_source = st.session_state.get(f"dex_edit_source_{pn}", "ai_raw")
            if edit_source == "saved":
                edit_badge = " · ✅ Saved"
            elif edit_source == "db_restored":
                edit_badge = " · 📂 Restored"
            else:
                edit_badge = ""

            with st.expander(
                f"Page {pn}  ·  {res.get('title', 'Extracted Data')}  ·  {model_badge}{edit_badge}",
                expanded=(pn == start_page),
            ):
                col_img, col_editor = st.columns([2, 3])

                # ── Left: page image ──────────────────────────────────────
                with col_img:
                    st.markdown("**Page Image**")
                    if img_path and os.path.exists(img_path):
                        # Read as bytes so Streamlit streams directly from the vault
                        # path regardless of its static-file allow-list — fixes the
                        # "image only appears on export" bug on Zeabur.
                        with open(img_path, "rb") as _f:
                            _img_bytes = _f.read()
                        st.image(_img_bytes, caption=f"Page {pn}", use_container_width=True)
                    else:
                        st.warning(f"⚠️ Page {pn} image not rendered.")
                        _pdf_path = (paths or {}).get("original_pdf", "")
                        if (
                            _pdf_path and os.path.exists(_pdf_path)
                            and pages_dir
                            and _VISUAL_PROC_AVAILABLE
                        ):
                            if st.button(
                                "🖼️ Render This Page Now",
                                key=f"dex_render_page_{pn}",
                                help="Renders just this page to a PNG using PyMuPDF.",
                            ):
                                try:
                                    with st.spinner(f"Rendering page {pn}…"):
                                        with open(_pdf_path, "rb") as _pf:
                                            _pdf_bytes = _pf.read()
                                        _vproc = VisualPDFProcessor(_pdf_bytes)
                                        _vproc.render_pages_to_disk(
                                            output_dir=pages_dir,
                                            start_page=pn - 1,  # 0-based, inclusive
                                            end_page=pn,        # 0-based, exclusive
                                        )
                                    # Keep library's rendered-page count accurate
                                    _rendered_count = sum(
                                        1 for _f in os.listdir(pages_dir)
                                        if _f.startswith("page_") and _f.endswith(".png")
                                    )
                                    library_manager.mark_pages_rendered(
                                        doc_id, _rendered_count
                                    )
                                    st.toast(f"✅ Page {pn} rendered successfully.")
                                    st.rerun()
                                except Exception as _render_err:
                                    st.error(f"Render failed: {_render_err}")
                        else:
                            st.info(
                                "Go to Visual Lab → select this document → render pages."
                            )

                # ── Right: HITL editor ────────────────────────────────────
                with col_editor:
                    edit_key         = f"dex_edit_{pn}"
                    notes_key        = f"dex_notes_{pn}"
                    editor_key       = f"dex_editor_{pn}"
                    notes_widget_key = f"dex_notes_widget_{pn}"
                    mode_key         = f"dex_mode_{pn}"
                    prose_key        = f"dex_prose_{pn}"
                    prose_widget_key = f"dex_prose_widget_{pn}"

                    # Status banners
                    if edit_source == "db_restored":
                        st.info("📂 Previous human edits loaded from vault.")
                    if status == "error" and meta.get("error_msg"):
                        st.error(f"Extraction error: {meta['error_msg'][:200]}")
                    if status != "live_ok":
                        st.caption("⚠️ Mock data — configure an API key for live extraction.")

                    # Raw AI output (collapsible reference)
                    with st.expander("🔍 Raw AI Output (JSON)", expanded=False):
                        st.json(res, expanded=False)

                    st.markdown("**✏️ Human Review**")

                    # ── Mode selector ─────────────────────────────────────
                    # `index` only applies on first render; the widget's stored state
                    # persists across reruns, so switching is lossless for both modes.
                    _mode_idx = 0 if st.session_state.get(mode_key, "table") == "table" else 1
                    _chosen   = st.radio(
                        "Editor Mode",
                        options=["📊 Table", "📝 Prose"],
                        index=_mode_idx,
                        key=f"dex_mode_radio_{pn}",
                        horizontal=True,
                        help="Switch freely — your data is preserved in both modes.",
                    )
                    current_mode = "table" if _chosen.startswith("📊") else "prose"
                    # Sync chosen mode to canonical key (used by export + save logic)
                    st.session_state[mode_key] = current_mode

                    # ── Table mode ────────────────────────────────────────
                    if current_mode == "table":
                        committed_items = st.session_state.get(edit_key, [])
                        if committed_items:
                            pg       = summarise_tagging(committed_items)
                            xbrl_lbl = (
                                f"XBRL: {pg['tagged']}/{pg['total']} tagged "
                                f"({pg['coverage_pct']}%)"
                            )
                            if pg["coverage_pct"] >= 80:
                                st.success(xbrl_lbl)
                            elif pg["tagged"] > 0:
                                st.warning(xbrl_lbl)
                            else:
                                st.error(xbrl_lbl)

                        df_initial = _items_to_df(st.session_state.get(edit_key, []))
                        edited_df  = st.data_editor(
                            df_initial,
                            key=editor_key,
                            num_rows="dynamic",
                            use_container_width=True,
                            column_config={
                                "label": st.column_config.TextColumn(
                                    "Label", required=True,
                                ),
                                "value": st.column_config.TextColumn(
                                    "Value", required=True,
                                ),
                                "unit": st.column_config.SelectboxColumn(
                                    "Unit",
                                    options=["HKD", "USD", "GBP", "EUR", "%", "N/A"],
                                ),
                                "period": st.column_config.TextColumn("Period"),
                                "xbrl_concept": st.column_config.TextColumn(
                                    "XBRL Concept (auto)",
                                    disabled=True,
                                ),
                            },
                        )
                        edited_prose = None  # not active in table mode

                    # ── Prose mode ────────────────────────────────────────
                    else:
                        # Initialise widget key once so user typing survives reruns.
                        if prose_widget_key not in st.session_state:
                            st.session_state[prose_widget_key] = (
                                st.session_state.get(prose_key, "")
                            )
                        st.text_area(
                            "Prose Content",
                            key=prose_widget_key,
                            height=400,
                            placeholder=(
                                "Paste or type the financial narrative text here. "
                                "e.g. 'The Group recorded revenue of HKD 1.2 billion...'"
                            ),
                        )
                        edited_df    = None  # not active in prose mode
                        edited_prose = st.session_state.get(prose_widget_key, "")

                    # ── Auditor Notes (shared across both modes) ──────────
                    if notes_widget_key not in st.session_state:
                        st.session_state[notes_widget_key] = (
                            st.session_state.get(notes_key, "")
                        )
                    st.text_area(
                        "Auditor Notes",
                        key=notes_widget_key,
                        height=80,
                        placeholder=(
                            "e.g. Revenue figure confirmed against p.34. "
                            "COGS appears duplicated — flagged for review."
                        ),
                    )

                    # ── Formatted text (shared by export + copy buttons) ──
                    page_txt = _format_page_as_text(
                        selected_name,
                        pn,
                        res.get("title", "Extracted Data"),
                        edited_df.to_dict("records") if edited_df is not None else [],
                        st.session_state.get(notes_widget_key, ""),
                        version="Human-Edited" if edit_source == "saved" else "AI Raw",
                        mode=current_mode,
                        prose_text=edited_prose or "",
                    )

                    # ── Action row: Save | .txt | Copy ────────────────────
                    btn_c1, btn_c2, btn_c3 = st.columns(3)

                    with btn_c1:
                        if st.button(
                            "💾 Save Version",
                            key=f"dex_save_{pn}",
                            type="primary",
                            use_container_width=True,
                        ):
                            new_notes = st.session_state.get(notes_widget_key, "")
                            if current_mode == "table":
                                new_items    = edited_df.to_dict("records")
                                save_content = new_items
                                st.session_state[edit_key] = new_items
                                # Reset delta state so saved items become new base
                                st.session_state.pop(editor_key, None)
                            else:
                                prose_val    = st.session_state.get(prose_widget_key, "")
                                save_content = {"_type": "prose", "text": prose_val}
                                st.session_state[prose_key] = prose_val
                            st.session_state[notes_key]                = new_notes
                            st.session_state[f"dex_edit_source_{pn}"] = "saved"
                            auth_manager.db.save_draft(
                                document_id=doc_id,
                                page_number=pn,
                                version_type="human_edited",
                                line_items=save_content,
                                notes=new_notes,
                                saved_by=_USER_ID,
                            )
                            st.toast(f"✅ Page {pn} saved to vault.")
                            st.rerun()

                    with btn_c2:
                        st.download_button(
                            "📄 Export .txt",
                            data=page_txt,
                            file_name=f"page_{pn:03d}_{doc_id[:8]}.txt",
                            mime="text/plain",
                            key=f"dex_dl_txt_{pn}",
                            use_container_width=True,
                        )

                    with btn_c3:
                        # st.code has a built-in clipboard button — no JS needed.
                        show_key = f"dex_show_copy_{pn}"
                        if st.button(
                            "📋 Copy Text",
                            key=f"dex_copy_btn_{pn}",
                            use_container_width=True,
                        ):
                            st.session_state[show_key] = not st.session_state.get(
                                show_key, False
                            )

                    if st.session_state.get(f"dex_show_copy_{pn}", False):
                        st.code(page_txt, language=None)

    # ---- Clear ----
    st.markdown("---")
    if st.button("🔄 Clear Results & Reset", key="dex_clear_btn"):
        # Static keys
        for _k in (
            "dex_results", "dex_result_range", "dex_result_doc",
            "dex_classification", "dex_preflight_range", "dex_preflight_doc",
        ):
            st.session_state.pop(_k, None)
        # Dynamic per-page keys — editor state, notes, mode, prose, copy toggles
        _prefixes = (
            "dex_edit_", "dex_notes_", "dex_editor_",
            "dex_edit_source_", "dex_show_copy_",
            "dex_mode_", "dex_prose_",
        )
        for _k in list(st.session_state.keys()):
            if _k.startswith(_prefixes):
                st.session_state.pop(_k, None)
        st.rerun()
