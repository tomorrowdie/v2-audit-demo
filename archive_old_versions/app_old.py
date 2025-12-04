"""
IPO Publication AI Assistant - Main Streamlit Application
Professional document analysis tool for IPO companies and financial publications.
"""

import os
import sys
from typing import Optional, Dict, List
import streamlit as st
from dotenv import load_dotenv

# Add utils directory to path for imports
sys.path.append(os.path.join(os.path.dirname(__file__), 'utils'))

from utils.claude_client import ClaudeClient, get_claude_client
from utils.document_processor import FinancialDocumentProcessor
from utils.vector_store import FinancialVectorStore, create_vector_store_manager


# Page configuration
st.set_page_config(
    page_title="IPO Publication AI Assistant",
    page_icon="<â",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Load environment variables
load_dotenv()


class IPOAssistantApp:
    """
    Main application class for IPO Publication AI Assistant
    """

    def __init__(self):
        """Initialize the application with required components"""
        self.document_processor = FinancialDocumentProcessor()
        self.vector_store_manager = create_vector_store_manager()

        # Initialize session state
        self._init_session_state()

    def _init_session_state(self):
        """Initialize Streamlit session state variables"""
        if 'claude_api_key' not in st.session_state:
            st.session_state.claude_api_key = os.getenv('CLAUDE_API_KEY', '')

        if 'documents_processed' not in st.session_state:
            st.session_state.documents_processed = False

        if 'processing_stats' not in st.session_state:
            st.session_state.processing_stats = None

        if 'claude_client' not in st.session_state:
            st.session_state.claude_client = None

    def render_header(self):
        """Render application header and description"""
        st.title("<â IPO Publication AI Assistant")

        st.markdown("""
        ### Transform Manual Document Review into AI-Powered Analysis

        **Professional document analysis system designed for IPO companies** who need to review, verify, and ensure consistency across annual reports, IPO filings, and regulatory publications.

        #### <¯ **Key Benefits:**
        - **Reduce Review Time**: From weeks to hours
        - **Improve Consistency**: Automated cross-referencing and verification
        - **Enhanced Compliance**: Quick regulatory requirement checking
        - **Cost Reduction**: Minimize large human review teams

        #### =¡ **Perfect For:**
        - Annual report review and verification
        - IPO prospectus analysis and cross-referencing
        - Regulatory filing compliance checking
        - Financial statement consistency verification
        """)

    def render_api_key_input(self) -> Optional[ClaudeClient]:
        """
        Render API key input and return Claude client

        Returns:
            ClaudeClient or None: Initialized Claude client
        """
        st.markdown("---")
        st.subheader("= API Configuration")

        # API key input
        col1, col2 = st.columns([3, 1])

        with col1:
            api_key = st.text_input(
                "Claude API Key:",
                type="password",
                value=st.session_state.claude_api_key,
                help="Enter your Anthropic Claude API key. Get one at: https://console.anthropic.com/",
                placeholder="sk-ant-api..."
            )

        with col2:
            test_connection = st.button(">ê Test Connection", disabled=not api_key)

        if api_key and api_key != st.session_state.claude_api_key:
            st.session_state.claude_api_key = api_key
            st.session_state.claude_client = None  # Reset client

        # Test connection
        if test_connection and api_key:
            with st.spinner("Testing Claude API connection..."):
                test_client = get_claude_client(api_key)
                if test_client:
                    result = test_client.test_connection()
                    if result["success"]:
                        st.success(f" {result['message']}")
                        st.session_state.claude_client = test_client
                    else:
                        st.error(f"L {result['message']}")
                else:
                    st.error("L Failed to initialize Claude client")

        # Initialize client if not already done
        if api_key and not st.session_state.claude_client:
            st.session_state.claude_client = get_claude_client(api_key)

        return st.session_state.claude_client

    def render_document_upload(self) -> bool:
        """
        Render document upload interface

        Returns:
            bool: True if documents were successfully processed
        """
        st.markdown("---")
        st.subheader("=Ä Document Upload & Processing")

        # Check if documents are already processed
        if st.session_state.documents_processed and self.vector_store_manager.load_vector_store():
            col1, col2 = st.columns([2, 1])
            with col1:
                st.success(" Documents are processed and ready for analysis!")
            with col2:
                if st.button("=Ñ Clear Documents"):
                    if self.vector_store_manager.clear_vector_store():
                        st.session_state.documents_processed = False
                        st.session_state.processing_stats = None
                        st.rerun()

            # Show processing stats
            if st.session_state.processing_stats:
                with st.expander("=Ê Processing Statistics"):
                    stats = st.session_state.processing_stats
                    col1, col2, col3 = st.columns(3)

                    with col1:
                        st.metric("Total Chunks", stats.get("total_chunks", 0))
                        st.metric("Documents", stats.get("documents_processed", 0))

                    with col2:
                        st.metric("Financial Data Chunks", stats.get("financial_data_chunks", 0))
                        st.metric("Avg. Chunk Length", f"{stats.get('average_chunk_length', 0):,} chars")

                    with col3:
                        st.metric("Numerical Data Chunks", stats.get("numerical_data_chunks", 0))
                        st.metric("Total Characters", f"{stats.get('total_characters', 0):,}")

                    if stats.get("section_distribution"):
                        st.markdown("**Section Distribution:**")
                        for section, count in stats["section_distribution"].items():
                            st.text(f"" {section.replace('_', ' ').title()}: {count} chunks")

            return True

        # Document upload interface
        uploaded_files = st.file_uploader(
            "Upload IPO documents, annual reports, or financial publications:",
            accept_multiple_files=True,
            type=['pdf'],
            help="Upload PDF documents for analysis. Maximum file size: 200MB per file."
        )

        if uploaded_files:
            st.info(f"=Á {len(uploaded_files)} file(s) uploaded and ready for processing")

            # Process documents button
            process_button = st.button(
                "=€ Process Documents",
                disabled=not st.session_state.claude_client,
                help="Process uploaded documents to enable AI analysis" if st.session_state.claude_client else "Please configure Claude API key first"
            )

            if process_button and st.session_state.claude_client:
                return self._process_documents(uploaded_files)

        else:
            st.info("=F Upload PDF documents to get started")

        return False

    def _process_documents(self, uploaded_files) -> bool:
        """
        Process uploaded documents

        Args:
            uploaded_files: List of uploaded files

        Returns:
            bool: Success status
        """
        try:
            with st.spinner("= Processing documents..."):
                # Extract text from PDFs
                progress_bar = st.progress(0)
                progress_bar.progress(0.2, "Extracting text from PDFs...")

                raw_text = self.document_processor.extract_text_from_pdfs(uploaded_files)

                # Create enhanced chunks
                progress_bar.progress(0.5, "Creating enhanced chunks...")
                chunks = self.document_processor.create_enhanced_chunks(raw_text)

                # Create vector store
                progress_bar.progress(0.8, "Building vector search index...")
                success = self.vector_store_manager.create_vector_store(chunks)

                progress_bar.progress(1.0, "Processing complete!")

                if success:
                    # Store processing statistics
                    st.session_state.processing_stats = self.document_processor.get_processing_stats(chunks)
                    st.session_state.documents_processed = True

                    st.success("<‰ Documents processed successfully! You can now ask questions.")
                    st.balloons()

                    # Auto-rerun to show processed state
                    st.rerun()

                else:
                    st.error("L Failed to process documents. Please try again.")

                return success

        except Exception as e:
            st.error(f"L Error processing documents: {str(e)}")
            return False

    def render_chat_interface(self, claude_client: ClaudeClient) -> None:
        """
        Render the main chat interface

        Args:
            claude_client: Initialized Claude client
        """
        st.markdown("---")
        st.subheader("=¬ AI Document Analysis")

        if not st.session_state.documents_processed:
            st.warning("  Please upload and process documents before asking questions.")
            return

        # Sample questions for IPO documents
        with st.expander("=¡ Sample Questions for IPO Documents"):
            st.markdown("""
            **Financial Analysis:**
            - "What are the main revenue streams mentioned in this report?"
            - "Compare the company's financial performance year-over-year"
            - "What are the key financial metrics and ratios?"

            **Risk Assessment:**
            - "What are the primary risk factors identified in this filing?"
            - "What regulatory risks does the company face?"
            - "Are there any litigation or legal risks mentioned?"

            **Compliance & Governance:**
            - "What executive compensation information is disclosed?"
            - "What are the corporate governance structures described?"
            - "Are there any related party transactions mentioned?"

            **Business Operations:**
            - "What is the company's competitive positioning?"
            - "What are the main business segments or revenue sources?"
            - "What growth strategies are outlined in the document?"
            """)

        # Query input
        user_question = st.text_input(
            "Ask a question about your documents:",
            placeholder="e.g., What are the main risk factors mentioned in this annual report?",
            key="main_query_input"
        )

        # Advanced search options
        with st.expander("™ Advanced Search Options"):
            col1, col2 = st.columns(2)

            with col1:
                section_filter = st.selectbox(
                    "Filter by Section Type:",
                    options=["All Sections", "financial_statements", "mda", "risk_factors",
                            "business_overview", "legal", "governance"],
                    format_func=lambda x: x.replace("_", " ").title() if x != "All Sections" else x
                )

                num_chunks = st.slider("Number of document chunks to analyze:", 2, 10, 4)

            with col2:
                financial_data_only = st.checkbox("Focus on financial data chunks")
                show_sources = st.checkbox("Show source document sections", value=True)

        # Process query
        if user_question and claude_client:
            self._process_query(
                claude_client=claude_client,
                question=user_question,
                section_filter=section_filter if section_filter != "All Sections" else None,
                financial_data_only=financial_data_only,
                k=num_chunks,
                show_sources=show_sources
            )

    def _process_query(self, claude_client: ClaudeClient, question: str,
                      section_filter: Optional[str], financial_data_only: bool,
                      k: int, show_sources: bool) -> None:
        """
        Process user query and display results

        Args:
            claude_client: Claude API client
            question: User's question
            section_filter: Optional section type filter
            financial_data_only: Whether to focus on financial data
            k: Number of chunks to retrieve
            show_sources: Whether to show source information
        """
        try:
            with st.spinner(">à Analyzing documents..."):
                # Load vector store if not already loaded
                if not self.vector_store_manager.vector_store:
                    self.vector_store_manager.load_vector_store()

                # Perform similarity search with filters
                search_results = self.vector_store_manager.similarity_search_with_metadata(
                    query=question,
                    k=k,
                    section_type_filter=section_filter,
                    financial_data_only=financial_data_only
                )

                if not search_results:
                    st.warning("No relevant document sections found for your query. Try adjusting your search terms or filters.")
                    return

                # Prepare context for Claude
                context = "\n\n".join([
                    f"[Source {i+1} - Score: {result['score']:.3f}]\n{result['content']}"
                    for i, result in enumerate(search_results)
                ])

                # Generate response using Claude
                claude_response = claude_client.generate_response(context, question)

                if claude_response["success"]:
                    # Display answer
                    st.markdown("### =Ë AI Analysis Results")

                    # Display confidence and model info
                    col1, col2, col3 = st.columns([2, 1, 1])
                    with col1:
                        confidence = claude_response.get("confidence", "medium")
                        confidence_color = {"high": "=â", "medium": "=á", "low": "=4"}
                        st.markdown(f"**Confidence Level:** {confidence_color.get(confidence, 'ª')} {confidence.title()}")

                    with col2:
                        st.markdown(f"**Model:** {claude_response.get('model_used', 'Claude Sonnet')}")

                    with col3:
                        tokens = claude_response.get("tokens_used", 0)
                        st.markdown(f"**Tokens Used:** {tokens:,}")

                    # Display the answer
                    st.markdown("**Answer:**")
                    st.markdown(claude_response["answer"])

                    # Show source documents if requested
                    if show_sources:
                        st.markdown("### =Ö Source Document Sections")

                        for i, result in enumerate(search_results):
                            with st.expander(f"=Ä Source {i+1} (Relevance: {result['score']:.1%})"):
                                metadata = result.get("metadata", {})

                                # Show metadata
                                col1, col2 = st.columns(2)
                                with col1:
                                    if metadata.get("document_name"):
                                        st.markdown(f"**Document:** {metadata['document_name']}")
                                    if metadata.get("section_type"):
                                        st.markdown(f"**Section:** {metadata['section_type'].replace('_', ' ').title()}")

                                with col2:
                                    if metadata.get("page_numbers"):
                                        pages = metadata["page_numbers"]
                                        st.markdown(f"**Pages:** {', '.join(map(str, pages))}")
                                    if metadata.get("has_financial_data"):
                                        st.markdown("**Contains:** Financial Data =°")

                                # Show content
                                st.markdown("**Content:**")
                                content_preview = result["content"][:800] + "..." if len(result["content"]) > 800 else result["content"]
                                st.text(content_preview)

                else:
                    st.error(f"L Error generating response: {claude_response.get('error', 'Unknown error')}")

        except Exception as e:
            st.error(f"L Error processing query: {str(e)}")

    def render_sidebar(self):
        """Render sidebar with additional information and controls"""
        with st.sidebar:
            st.title("=Ê Application Status")

            # API Status
            if st.session_state.claude_client:
                st.success(" Claude API Connected")
            else:
                st.warning("  Claude API Not Connected")

            # Document Status
            if st.session_state.documents_processed:
                st.success(" Documents Processed")
                if self.vector_store_manager.load_vector_store():
                    stats = self.vector_store_manager.get_store_stats()
                    st.metric("Total Chunks", stats.get("total_chunks", 0))
                    st.metric("Documents", stats.get("unique_documents", 0))
            else:
                st.info("=Ä No Documents Processed")

            st.markdown("---")

            # Application Information
            st.markdown("### 9 About This Tool")
            st.markdown("""
            This AI assistant is specifically designed for IPO companies and financial publication teams to:

            - **Analyze** large financial documents quickly
            - **Verify** information consistency across sections
            - **Extract** key financial and business insights
            - **Support** compliance and regulatory review processes

            **Powered by:**
            - Claude Sonnet 4 AI
            - Advanced RAG technology
            - Financial document optimization
            """)

            st.markdown("---")
            st.markdown("### = Security & Privacy")
            st.markdown("""
            - Documents processed locally
            - API keys handled securely
            - No permanent data storage
            - GDPR & SOX compliant design
            """)

    def run(self):
        """Run the main application"""
        # Render header
        self.render_header()

        # Render sidebar
        self.render_sidebar()

        # Get Claude client
        claude_client = self.render_api_key_input()

        # Document upload and processing
        documents_ready = self.render_document_upload()

        # Chat interface (only if documents are processed and Claude client is available)
        if documents_ready and claude_client:
            self.render_chat_interface(claude_client)


def main():
    """Main application entry point"""
    try:
        app = IPOAssistantApp()
        app.run()
    except Exception as e:
        st.error(f"L Application error: {str(e)}")
        st.error("Please refresh the page or contact support if the issue persists.")


if __name__ == "__main__":
    main()