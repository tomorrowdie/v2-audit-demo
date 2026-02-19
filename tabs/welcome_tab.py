"""
Welcome Tab — Enterprise Audit Platform
Landing page guide for new users (Alan, Rio, and stakeholder review sessions).
"""
import streamlit as st


def render_welcome_tab() -> None:
    """Render the Welcome landing page tab."""

    st.markdown("## Welcome to the Enterprise Audit Platform")
    st.markdown(
        "This platform uses AI to accelerate financial document review. "
        "Follow the steps below to get started."
    )

    st.markdown("---")

    # --- Workflow Steps ---
    st.markdown("### Quick-Start Workflow")

    with st.container(border=True):
        st.markdown("#### Step 1 — Add Your API Keys")
        st.markdown(
            "Open the **⚙️ Configuration** panel in the **left sidebar** and add your API key.\n\n"
            "- Supported providers: **Alibaba Qwen**, **OpenAI**, **Anthropic Claude**, **Google Gemini**\n"
            "- Keys are encrypted and stored in local memory only — never sent to any third-party server.\n"
            "- You only need one provider to use the full platform."
        )
        st.info("Tip: **Alibaba Qwen** (qwen-max / qwen-vl-max) is recommended — lowest cost for audit workloads.")

    with st.container(border=True):
        st.markdown("#### Step 2 — Upload PDFs to the Library")
        st.markdown(
            "Go to the **📚 Library** tab.\n\n"
            "- Upload one or more financial statement PDFs.\n"
            "- The platform extracts text, builds a vector index, and renders page images automatically.\n"
            "- Processing is **local and fast** — no document content leaves your machine."
        )

    with st.container(border=True):
        st.markdown("#### Step 3 — Vector Compare (Fast, Free)")
        st.markdown(
            "Go to the **🔍 Vector Compare** tab.\n\n"
            "- Select two documents from your Library.\n"
            "- Instantly identifies **structural differences** — moved sections, added/removed items.\n"
            "- Uses local embeddings — **zero API cost**."
        )

    with st.container(border=True):
        st.markdown("#### Step 4 — Semantic Audit (AI-Powered)")
        st.markdown(
            "Go to the **🔬 Semantic Audit** tab.\n\n"
            "- Select two documents and click **Run Audit**.\n"
            "- The AI reads both documents section-by-section and flags discrepancies, "
            "variances, and potential misstatements.\n"
            "- Supports two audit modes:\n"
            "  - **Error Detection** — finds inconsistencies between the two documents\n"
            "  - **Variance Analysis (YoY)** — compares year-on-year changes in figures"
        )

    with st.container(border=True):
        st.markdown("#### Step 5 — Ask the Auditor")
        st.markdown(
            "Go to the **🧠 Ask Auditor** tab.\n\n"
            "- Ask natural-language questions about the documents: "
            "*\"What is the revenue trend over 3 years?\"*, *\"Summarise the key risks.\"*\n"
            "- The AI references your uploaded documents and maintains conversation context.\n"
            "- Full chat history with thinking trace available."
        )

    with st.container(border=True):
        st.markdown("#### Step 6 — Visual Lab (Page-by-Page Review)")
        st.markdown(
            "Go to the **🧪 Visual Lab** tab.\n\n"
            "- Render any page of a PDF as a high-quality image.\n"
            "- Chat with the AI about what it sees on a specific page.\n"
            "- Useful for reviewing complex tables, charts, and footnotes that text extraction misses."
        )

    with st.container(border=True):
        st.markdown("#### Step 7 — Data Extraction Lab (XBRL-lite)")
        st.markdown(
            "Go to the **🧬 Data Extraction** tab.\n\n"
            "- Select a page range from any Library document.\n"
            "- The platform **auto-routes** each page to the cheapest model:\n"
            "  - Text-heavy pages → fast text model\n"
            "  - Tables and charts → vision model\n"
            "- Extracts structured JSON with **XBRL concept tagging** (IFRS labels auto-matched).\n"
            "- Download results as a JSON file for downstream reporting."
        )

    st.markdown("---")

    # --- Platform Notes ---
    col_a, col_b = st.columns(2)

    with col_a:
        st.markdown("### Privacy & Security")
        st.markdown(
            "- All documents are stored **locally** on this machine\n"
            "- API keys are **AES-encrypted** in a local SQLite vault\n"
            "- No data is sent to any analytics service\n"
            "- The `vault/` directory is excluded from version control"
        )

    with col_b:
        st.markdown("### Cost Guide")
        st.markdown(
            "| Operation | Approx. Cost |\n"
            "|-----------|-------------|\n"
            "| Vector Compare | Free (local) |\n"
            "| Semantic Audit (10 sections) | ~$0.002 |\n"
            "| Data Extraction (1 text page) | ~$0.001 |\n"
            "| Data Extraction (1 vision page) | ~$0.003 |\n"
            "| Ask Auditor (per query) | ~$0.001–$0.005 |\n\n"
            "_All estimates based on Alibaba Qwen pricing._"
        )

    st.markdown("---")
    st.caption(
        "Enterprise Audit Platform · V8 · Built with Streamlit + LangChain + PyMuPDF · "
        "XBRL tagging powered by rapidfuzz (local, zero-cost)"
    )
