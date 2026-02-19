"""
RAG Semantic Audit & Comparison — Enterprise Audit Platform
V8: Document Library, XBRL Data Extraction, Phase 8C Live.

Tab layout (always visible):
  Welcome · Library · Vector Compare · Semantic Audit · Ask Auditor · Visual Lab · Data Extraction
Debug only (SHOW_DEBUG_TABS=True):
  + Cost Center
"""
import streamlit as st
import os
import shutil

# --- CONFIGURATION ---
st.set_page_config(page_title="Enterprise Audit Platform", page_icon="🔬", layout="wide")

# --- IMPORTS ---
try:
    from document_comparison_rag import run_semantic_audit, display_audit_results
    from core.auth import auth_manager
    from core.agent_brain import process_query
    from core.project_manager import ProjectManager
    from core.library_manager import LibraryManager
    from tabs.welcome_tab import render_welcome_tab
    from tabs.visual_audit_v7 import render_visual_lab
    from tabs.library_tab import render_library_tab, render_doc_pair_selector
    from tabs.cost_center_tab import render_cost_center_tab
    from tabs.data_extraction_tab import render_data_extraction_tab
    from config import SHOW_DEBUG_TABS, DEFAULT_CLIENT_ID, estimate_cost
except ImportError as e:
    st.error(f"CRITICAL ERROR: Missing Modules. {e}")
    st.stop()

USER_ID = "dev_admin"


def _lib_doc_paths(paths_a: dict, paths_b: dict) -> dict:
    """Map library resolve_paths() dicts to the legacy doc_paths format used by Tabs 3–5."""
    return {
        "doc1_text":    paths_a["text"],
        "doc1_summary": paths_a["summary"],
        "doc1_index":   paths_a["faiss_index"],
        "doc2_text":    paths_b["text"],
        "doc2_summary": paths_b["summary"],
        "doc2_index":   paths_b["faiss_index"],
    }


def cleanup_legacy_dirs():
    """V6.5: Remove old root-level comparison files to keep the directory clean."""
    legacy_dirs  = ["comparison_doc1", "comparison_doc2"]
    legacy_files = [
        "comparison_doc1_text.txt", "comparison_doc2_text.txt",
        "comparison_doc1_summary.txt", "comparison_doc2_summary.txt",
    ]
    for d in legacy_dirs:
        if os.path.exists(d) and os.path.isdir(d):
            try:
                shutil.rmtree(d)
            except Exception:
                pass
    for f in legacy_files:
        if os.path.exists(f):
            try:
                os.remove(f)
            except Exception:
                pass


def main():
    cleanup_legacy_dirs()

    st.title("🔬 Enterprise Audit Platform")

    # --- SIDEBAR ---
    st.sidebar.title("⚙️ Configuration")
    auth_manager.render_sidebar_key_manager(user_id=USER_ID)

    # --- Managers ---
    project_mgr = ProjectManager(db=auth_manager.db)
    library_mgr = LibraryManager(db=auth_manager.db)

    # --- SESSION STATE ---
    if "doc_paths" not in st.session_state:
        st.session_state.doc_paths = {
            "doc1_text": None, "doc2_text": None,
            "doc1_summary": None, "doc2_summary": None,
            "doc1_index": None, "doc2_index": None,
        }
    if "app_session_id" not in st.session_state:
        import uuid
        st.session_state.app_session_id = str(uuid.uuid4())
    if "shared_token_usage" not in st.session_state:
        st.session_state.shared_token_usage = {"input": 0, "output": 0}

    # --- TABS ---
    # Main workflow tabs are always visible.
    # Cost Center is shown only when SHOW_DEBUG_TABS is True (developer mode).
    if SHOW_DEBUG_TABS:
        tab_welcome, tab_lib, tab2, tab3, tab4, tab5, tab6, tab7 = st.tabs([
            "🏠 Welcome",
            "📚 Library",
            "🔍 Vector Compare",
            "🔬 Semantic Audit",
            "🧠 Ask Auditor",
            "🧪 Visual Lab",
            "🧬 Data Extraction",
            "💰 Cost Center",
        ])
    else:
        tab_welcome, tab_lib, tab2, tab3, tab4, tab5, tab6 = st.tabs([
            "🏠 Welcome",
            "📚 Library",
            "🔍 Vector Compare",
            "🔬 Semantic Audit",
            "🧠 Ask Auditor",
            "🧪 Visual Lab",
            "🧬 Data Extraction",
        ])
        tab7 = None

    # Helper: resolve API key for a given provider
    def _resolve_key(prov):
        if prov == "local_ollama":
            return "local"
        return auth_manager.get_api_key(USER_ID, prov)

    # =========================================================================
    # TAB: WELCOME (always first)
    # =========================================================================
    with tab_welcome:
        render_welcome_tab()

    # =========================================================================
    # TAB: LIBRARY (always visible)
    # =========================================================================
    with tab_lib:
        render_library_tab(library_manager=library_mgr, client_id=DEFAULT_CLIENT_ID)

    # =========================================================================
    # TAB: VECTOR COMPARE
    # =========================================================================
    with tab2:
        paths_a, paths_b = render_doc_pair_selector(
            library_mgr, DEFAULT_CLIENT_ID,
            key_prefix="v2", require_index=True,
        )
        if paths_a and paths_b:
            effective_paths = _lib_doc_paths(paths_a, paths_b)
        else:
            effective_paths = st.session_state.doc_paths

        p1 = effective_paths.get("doc1_index")
        p2 = effective_paths.get("doc2_index")

        if p1 and p2 and os.path.exists(p1) and os.path.exists(p2):
            st.success("✅ Vector Stores Ready")
            from document_comparison_rag import render_comparison_tab
            try:
                render_comparison_tab(effective_paths)
            except TypeError:
                st.info("Visual comparison interface updating...")
        else:
            st.info(
                "ℹ️ Build embeddings via the Library tab first, "
                "then select documents above."
            )

    # =========================================================================
    # TAB: SEMANTIC AUDIT
    # =========================================================================
    with tab3:
        st.subheader("Semantic Variance Analysis")
        provider_audit, model_audit = auth_manager.render_tab_model_selector(
            USER_ID, "tab_audit"
        )
        api_key_audit = _resolve_key(provider_audit)

        paths_a, paths_b = render_doc_pair_selector(
            library_mgr, DEFAULT_CLIENT_ID,
            key_prefix="v3", require_index=False,
        )
        if paths_a and paths_b:
            effective_paths = _lib_doc_paths(paths_a, paths_b)
        else:
            effective_paths = st.session_state.doc_paths

        txt1 = effective_paths.get("doc1_text")
        txt2 = effective_paths.get("doc2_text")

        doc1_ready = bool(txt1 and os.path.exists(txt1))
        doc2_ready = bool(txt2 and os.path.exists(txt2))

        if doc1_ready and doc2_ready:
            st.success("✅ Documents Ready")
            audit_mode = st.radio(
                "Audit Mode:", ["Error Detection", "Variance Analysis (YoY)"]
            )

            if "audit_results" not in st.session_state:
                st.session_state["audit_results"] = None

            if st.button("🚀 Run Audit", type="primary"):
                if not api_key_audit:
                    st.error("❌ Missing API Key.")
                else:
                    progress_bar = st.progress(0)
                    status_text  = st.empty()

                    def update_progress(val, msg):
                        progress_bar.progress(val / 100)
                        status_text.text(msg)

                    results = run_semantic_audit(
                        txt1, txt2,
                        provider_audit, api_key_audit, model_audit,
                        update_progress, audit_mode=audit_mode,
                    )
                    st.session_state["audit_results"] = results
                    status_text.empty()
                    progress_bar.empty()

                    if results.get("success"):
                        in_tok  = results.get("input_tokens", 0)
                        out_tok = results.get("output_tokens", 0)
                        cost    = estimate_cost(provider_audit, model_audit, in_tok, out_tok)
                        auth_manager.db.log_usage({
                            "session_id":     st.session_state.app_session_id,
                            "client_id":      DEFAULT_CLIENT_ID,
                            "document_id":    None,
                            "operation":      "semantic_audit",
                            "model_provider": provider_audit,
                            "model_name":     model_audit,
                            "input_tokens":   in_tok,
                            "output_tokens":  out_tok,
                            "estimated_cost": cost,
                        })
                        st.session_state.shared_token_usage["input"]  += in_tok
                        st.session_state.shared_token_usage["output"] += out_tok

            total_in  = st.session_state.shared_token_usage["input"]
            total_out = st.session_state.shared_token_usage["output"]
            if total_in or total_out:
                st.caption(f"Session tokens — input: ~{total_in:,}  output: ~{total_out:,}")

            if st.session_state.get("audit_results"):
                display_audit_results(st.session_state["audit_results"])
        else:
            st.info("ℹ️ Select documents above, or upload via the Library tab first.")

    # =========================================================================
    # TAB: ASK AUDITOR (V2 Brain)
    # =========================================================================
    with tab4:
        st.subheader("Ask the Auditor")
        st.caption("Powered by Router + Memory. Ask questions about your documents.")
        provider_chat, model_chat = auth_manager.render_tab_model_selector(
            USER_ID, "tab_chat"
        )
        api_key_chat = _resolve_key(provider_chat)

        if "agent_chat_history" not in st.session_state:
            st.session_state["agent_chat_history"] = []
        if "agent_messages" not in st.session_state:
            st.session_state["agent_messages"] = []

        if not api_key_chat:
            st.warning("⚠️ Please configure your API Key in the sidebar.")
        else:
            for msg in st.session_state["agent_messages"]:
                with st.chat_message(msg["role"]):
                    st.write(msg["content"])
                    if msg.get("thinking"):
                        with st.expander("🧠 Thinking Process"):
                            st.write(msg["thinking"])
                    if msg.get("intent"):
                        st.caption(f"Route: {msg['intent']}")

            if user_input := st.chat_input("Ask about your documents..."):
                st.session_state["agent_messages"].append(
                    {"role": "user", "content": user_input}
                )
                with st.chat_message("user"):
                    st.write(user_input)

                with st.chat_message("assistant"):
                    try:
                        with st.spinner("Thinking..."):
                            result = process_query(
                                question=user_input,
                                chat_history=st.session_state["agent_chat_history"],
                                provider=provider_chat,
                                api_key=api_key_chat,
                                model=model_chat,
                                doc_paths=st.session_state.doc_paths,
                            )
                        st.write(result["generation"])
                        if result.get("thinking"):
                            with st.expander("🧠 Thinking Process"):
                                st.write(result["thinking"])
                        st.caption(f"Route: {result.get('intent', 'unknown')}")
                        st.session_state["agent_messages"].append({
                            "role":    "assistant",
                            "content": result["generation"],
                            "thinking": result.get("thinking", ""),
                            "intent":   result.get("intent", ""),
                        })
                        st.session_state["agent_chat_history"] = result["chat_history"]

                        in_tok  = result.get("input_tokens", 0)
                        out_tok = result.get("output_tokens", 0)
                        cost    = estimate_cost(provider_chat, model_chat, in_tok, out_tok)
                        auth_manager.db.log_usage({
                            "session_id":     st.session_state.app_session_id,
                            "client_id":      DEFAULT_CLIENT_ID,
                            "document_id":    None,
                            "operation":      "ask_auditor",
                            "model_provider": provider_chat,
                            "model_name":     model_chat,
                            "input_tokens":   in_tok,
                            "output_tokens":  out_tok,
                            "estimated_cost": cost,
                        })
                        st.session_state.shared_token_usage["input"]  += in_tok
                        st.session_state.shared_token_usage["output"] += out_tok

                    except Exception as e:
                        error_msg = f"An error occurred: {e}"
                        st.error(error_msg)
                        st.session_state["agent_messages"].append(
                            {"role": "assistant", "content": error_msg}
                        )

            total_in  = st.session_state.shared_token_usage["input"]
            total_out = st.session_state.shared_token_usage["output"]
            if total_in or total_out:
                st.caption(f"Session tokens — input: ~{total_in:,}  output: ~{total_out:,}")

            if st.session_state["agent_messages"]:
                if st.button("🗑️ Clear Chat", key="clear_agent_chat"):
                    st.session_state["agent_chat_history"] = []
                    st.session_state["agent_messages"] = []
                    st.rerun()

    # =========================================================================
    # TAB: VISUAL LAB (V7)
    # =========================================================================
    with tab5:
        render_visual_lab(
            project_manager=project_mgr,
            auth_manager=auth_manager,
            library_manager=library_mgr,
        )

    # =========================================================================
    # TAB: DATA EXTRACTION (Phase 8C)
    # =========================================================================
    with tab6:
        render_data_extraction_tab(library_mgr, DEFAULT_CLIENT_ID)

    # =========================================================================
    # TAB: COST CENTER (debug only)
    # =========================================================================
    if tab7 is not None:
        with tab7:
            render_cost_center_tab(db=auth_manager.db, client_id=DEFAULT_CLIENT_ID)


if __name__ == "__main__":
    main()
