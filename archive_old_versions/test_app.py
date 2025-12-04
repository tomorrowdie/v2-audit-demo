"""
IPO Publication AI Assistant - Minimal Test Version
"""

import streamlit as st

st.set_page_config(
    page_title="IPO Publication AI Assistant",
    page_icon=":office:",
    layout="wide"
)

st.title("IPO Publication AI Assistant")
st.write("**AI-powered document analysis for IPO companies**")

st.success("Application is working! Dependencies need to be installed.")

# Test basic functionality
col1, col2 = st.columns(2)

with col1:
    st.header("Setup Required:")
    st.markdown("""
    1. **Install Dependencies:**
    ```bash
    pip install -r requirements.txt
    ```

    2. **Set Claude API Key:**
    - Get key from: https://console.anthropic.com/
    - Add to .env file or enter below

    3. **Upload PDF Documents:**
    - Annual reports, IPO filings, etc.
    """)

with col2:
    st.header("Core Features:")
    st.markdown("""
    - **Claude Sonnet 4 Integration**
    - **Financial Document Processing**
    - **Section-Aware Chunking**
    - **Professional UI**
    - **Source Transparency**
    - **Advanced Search Filters**
    """)

# Basic input test
api_key = st.text_input("Test API Key Input:", type="password")
if api_key:
    st.info(f"API key entered (length: {len(api_key)} characters)")

# File upload test
uploaded_files = st.file_uploader(
    "Test File Upload:",
    accept_multiple_files=True,
    type=['pdf']
)

if uploaded_files:
    st.success(f"Files uploaded: {[f.name for f in uploaded_files]}")

st.sidebar.success("✅ Basic Streamlit functionality working!")
st.sidebar.info("Install dependencies to enable full functionality")