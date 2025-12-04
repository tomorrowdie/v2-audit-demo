"""
IPO Publication AI Assistant - Simple Test Version
Basic functionality test without Unicode characters.
"""

import streamlit as st
import os
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Page configuration
st.set_page_config(
    page_title="IPO Publication AI Assistant",
    page_icon=":office:",
    layout="wide"
)

def main():
    st.title("IPO Publication AI Assistant")
    st.write("**AI-powered document analysis for IPO companies and financial publications**")

    # Test API key input
    api_key = st.text_input(
        "Enter your Claude API Key:",
        type="password",
        help="Get your API key from: https://console.anthropic.com/"
    )

    if api_key:
        st.success("API key entered successfully!")

        # Test file upload
        uploaded_files = st.file_uploader(
            "Upload PDF documents:",
            accept_multiple_files=True,
            type=['pdf']
        )

        if uploaded_files:
            st.success(f"Uploaded {len(uploaded_files)} file(s)")

            if st.button("Process Documents"):
                st.info("Processing would happen here...")
                st.balloons()

        # Test query input
        question = st.text_input("Ask a question about your documents:")
        if question:
            st.write(f"You asked: {question}")
            st.info("AI response would appear here...")

    # Sidebar
    with st.sidebar:
        st.title("Status")
        st.info("Application running successfully!")

        st.markdown("### Features:")
        st.markdown("- Claude API Integration")
        st.markdown("- PDF Document Processing")
        st.markdown("- AI-Powered Analysis")
        st.markdown("- Financial Document Focus")

if __name__ == "__main__":
    main()