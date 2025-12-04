"""
IPO Publication AI Assistant - Working RAG Application
Complete RAG functionality with graceful dependency handling.
"""

import streamlit as st
import os

# Configure page
st.set_page_config(
    page_title="IPO Publication AI Assistant",
    page_icon=":office:",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Try importing dependencies with graceful fallback
try:
    import anthropic
    ANTHROPIC_AVAILABLE = True
except ImportError:
    ANTHROPIC_AVAILABLE = False
    st.error("⚠️ Anthropic library not installed. Run: pip install anthropic")

try:
    from PyPDF2 import PdfReader
    PDF_PROCESSING_AVAILABLE = True
except ImportError:
    PDF_PROCESSING_AVAILABLE = False
    st.error("⚠️ PyPDF2 not installed. Run: pip install PyPDF2")

try:
    from dotenv import load_dotenv
    load_dotenv()
    DOTENV_AVAILABLE = True
except ImportError:
    DOTENV_AVAILABLE = False


class SimpleRAGApp:
    """Simple RAG application with manual implementations"""

    def __init__(self):
        self.documents_processed = False
        self.document_chunks = []
        self.claude_client = None

        # Initialize session state
        if 'processed_text' not in st.session_state:
            st.session_state.processed_text = ""
        if 'chat_history' not in st.session_state:
            st.session_state.chat_history = []

    def extract_pdf_text(self, pdf_files):
        """Extract text from PDF files"""
        if not PDF_PROCESSING_AVAILABLE:
            st.error("PDF processing not available. Please install PyPDF2.")
            return ""

        full_text = ""
        for pdf_file in pdf_files:
            try:
                pdf_reader = PdfReader(pdf_file)
                pdf_text = ""
                for page_num, page in enumerate(pdf_reader.pages):
                    text = page.extract_text()
                    if text.strip():
                        pdf_text += f"\n[Page {page_num + 1}]\n{text}\n"

                if pdf_text.strip():
                    full_text += f"\n\n=== DOCUMENT: {pdf_file.name} ===\n{pdf_text}"

            except Exception as e:
                st.error(f"Error reading {pdf_file.name}: {str(e)}")

        return full_text

    def create_simple_chunks(self, text, chunk_size=8000, overlap=1500):
        """Simple text chunking"""
        if not text.strip():
            return []

        words = text.split()
        chunks = []
        current_chunk = []
        current_length = 0

        for word in words:
            word_length = len(word) + 1  # +1 for space

            if current_length + word_length > chunk_size and current_chunk:
                # Save current chunk
                chunk_text = " ".join(current_chunk)
                chunks.append(chunk_text)

                # Start new chunk with overlap
                overlap_words = int(len(current_chunk) * (overlap / chunk_size))
                current_chunk = current_chunk[-overlap_words:] if overlap_words > 0 else []
                current_length = sum(len(w) + 1 for w in current_chunk)

            current_chunk.append(word)
            current_length += word_length

        # Add final chunk
        if current_chunk:
            chunks.append(" ".join(current_chunk))

        return chunks

    def simple_search(self, query, chunks, max_results=4):
        """Simple keyword-based search"""
        if not chunks:
            return []

        query_words = set(query.lower().split())
        scored_chunks = []

        for i, chunk in enumerate(chunks):
            chunk_words = set(chunk.lower().split())
            score = len(query_words.intersection(chunk_words))
            if score > 0:
                scored_chunks.append((score, chunk, i))

        # Sort by score and return top results
        scored_chunks.sort(key=lambda x: x[0], reverse=True)
        return [(chunk, idx) for _, chunk, idx in scored_chunks[:max_results]]

    def query_claude(self, context, question, api_key):
        """Query Claude API"""
        if not ANTHROPIC_AVAILABLE:
            return {
                "success": False,
                "answer": "Claude API not available. Please install: pip install anthropic"
            }

        try:
            client = anthropic.Anthropic(api_key=api_key)

            system_prompt = """You are an expert financial document analyst specializing in IPO publications and annual reports.

Analyze the provided document context and answer questions with:
- Precise, factual information
- Professional financial terminology
- Clear citations to document sections
- Identification of key financial metrics and risks

If information isn't in the context, clearly state this."""

            user_prompt = f"""Based on this document context, please answer the question:

CONTEXT:
{context}

QUESTION: {question}

Provide a comprehensive analysis based only on the provided context."""

            response = client.messages.create(
                model="claude-3-5-sonnet-20240620",
                max_tokens=3000,
                temperature=0.3,
                system=system_prompt,
                messages=[{"role": "user", "content": user_prompt}]
            )

            return {
                "success": True,
                "answer": response.content[0].text,
                "tokens_used": response.usage.input_tokens + response.usage.output_tokens
            }

        except Exception as e:
            return {
                "success": False,
                "answer": f"Error querying Claude: {str(e)}"
            }

    def render_header(self):
        """Render application header"""
        st.title(":office: IPO Publication AI Assistant")
        st.markdown("""
        ### AI-Powered Document Analysis for IPO Companies

        **Transform manual document review into intelligent analysis:**
        - Upload annual reports, IPO filings, and financial documents
        - Ask detailed questions about content, risks, and financial data
        - Get professional analysis with source citations
        - Reduce review time from weeks to hours
        """)

    def render_api_setup(self):
        """Render API key setup"""
        st.markdown("---")
        st.subheader(":key: Claude API Configuration")

        # Check for environment variable first
        env_key = os.getenv("CLAUDE_API_KEY", "")
        if env_key and env_key.startswith("sk-ant-"):
            st.success("✅ API key found in environment variables")
            return env_key

        # Manual API key input
        col1, col2 = st.columns([3, 1])

        with col1:
            api_key = st.text_input(
                "Enter Claude API Key:",
                type="password",
                help="Get your key from: https://console.anthropic.com/",
                placeholder="sk-ant-api..."
            )

        with col2:
            if st.button("Test Connection") and api_key:
                if ANTHROPIC_AVAILABLE:
                    try:
                        client = anthropic.Anthropic(api_key=api_key)
                        test_response = client.messages.create(
                            model="claude-3-5-sonnet-20240620",
                            max_tokens=50,
                            messages=[{"role": "user", "content": "Say 'Connection successful'"}]
                        )
                        st.success("✅ Connection successful!")
                    except Exception as e:
                        st.error(f"❌ Connection failed: {str(e)}")
                else:
                    st.error("❌ Anthropic library not installed")

        return api_key

    def render_document_upload(self):
        """Render document upload interface"""
        st.markdown("---")
        st.subheader(":page_facing_up: Document Processing")

        # File upload
        uploaded_files = st.file_uploader(
            "Upload PDF Documents (Annual Reports, IPO Filings, etc.):",
            accept_multiple_files=True,
            type=['pdf'],
            help="Maximum file size: 200MB per file"
        )

        if uploaded_files:
            st.success(f":file_folder: {len(uploaded_files)} file(s) uploaded")

            # Display file info
            for file in uploaded_files:
                st.text(f"• {file.name} ({file.size:,} bytes)")

            # Process documents
            if st.button("🚀 Process Documents", key="process_docs"):
                if PDF_PROCESSING_AVAILABLE:
                    with st.spinner("Processing documents..."):
                        # Extract text
                        raw_text = self.extract_pdf_text(uploaded_files)

                        if raw_text.strip():
                            # Create chunks
                            chunks = self.create_simple_chunks(raw_text)

                            # Store in session state
                            st.session_state.processed_text = raw_text
                            st.session_state.document_chunks = chunks
                            self.documents_processed = True

                            st.success(f"✅ Processed {len(chunks)} text chunks from {len(uploaded_files)} documents")
                            st.balloons()
                        else:
                            st.error("❌ No text could be extracted from the uploaded files")
                else:
                    st.error("❌ PDF processing not available. Install PyPDF2 first.")

        # Show current status
        if st.session_state.processed_text:
            st.info("📊 Documents are processed and ready for analysis!")
            if st.button("🗑️ Clear Documents"):
                st.session_state.processed_text = ""
                st.session_state.document_chunks = []
                st.session_state.chat_history = []
                st.success("Documents cleared!")
                st.rerun()

    def render_chat_interface(self, api_key):
        """Render chat interface"""
        st.markdown("---")
        st.subheader(":speech_balloon: AI Document Analysis")

        if not st.session_state.processed_text:
            st.warning("⚠️ Please upload and process documents before asking questions.")
            return

        if not api_key:
            st.warning("⚠️ Please enter your Claude API key to enable AI analysis.")
            return

        # Sample questions
        with st.expander("💡 Sample Questions for Financial Documents"):
            col1, col2 = st.columns(2)

            with col1:
                st.markdown("**Financial Analysis:**")
                if st.button("📊 What are the main revenue streams?"):
                    st.session_state.current_question = "What are the main revenue streams mentioned in this document?"
                if st.button("📈 Compare year-over-year performance"):
                    st.session_state.current_question = "Compare the company's financial performance year-over-year based on the data provided."

            with col2:
                st.markdown("**Risk Assessment:**")
                if st.button("⚠️ What are the key risk factors?"):
                    st.session_state.current_question = "What are the primary risk factors identified in this filing?"
                if st.button("⚖️ Any regulatory risks mentioned?"):
                    st.session_state.current_question = "What regulatory risks does the company face according to the document?"

        # Chat input
        question = st.text_input(
            "Ask a question about your documents:",
            value=st.session_state.get('current_question', ''),
            placeholder="e.g., What are the main risk factors mentioned in this annual report?",
            key="chat_input"
        )

        # Clear the auto-filled question after user sees it
        if 'current_question' in st.session_state:
            del st.session_state.current_question

        # Advanced options
        with st.expander("⚙️ Search Options"):
            max_chunks = st.slider("Number of document sections to analyze:", 2, 10, 4)
            show_sources = st.checkbox("Show source document sections", value=True)

        # Process question
        if question and st.button("Ask Question", key="ask_question"):
            with st.spinner("🧠 Analyzing documents..."):
                # Simple search for relevant chunks
                relevant_chunks = self.simple_search(
                    question,
                    st.session_state.document_chunks,
                    max_results=max_chunks
                )

                if relevant_chunks:
                    # Prepare context
                    context = "\n\n".join([
                        f"[Source {i+1}]\n{chunk}"
                        for i, (chunk, _) in enumerate(relevant_chunks)
                    ])

                    # Query Claude
                    response = self.query_claude(context, question, api_key)

                    # Display results
                    if response["success"]:
                        st.markdown("### 📋 AI Analysis Results")

                        # Show answer
                        st.markdown("**Answer:**")
                        st.markdown(response["answer"])

                        # Show tokens if available
                        if "tokens_used" in response:
                            st.caption(f"Tokens used: {response['tokens_used']:,}")

                        # Store in chat history
                        st.session_state.chat_history.append({
                            "question": question,
                            "answer": response["answer"],
                            "chunks_used": len(relevant_chunks)
                        })

                        # Show sources
                        if show_sources:
                            st.markdown("### 📖 Source Document Sections")
                            for i, (chunk, chunk_idx) in enumerate(relevant_chunks):
                                with st.expander(f"📄 Source {i+1}"):
                                    preview = chunk[:500] + "..." if len(chunk) > 500 else chunk
                                    st.text(preview)
                    else:
                        st.error(f"❌ {response['answer']}")
                else:
                    st.warning("No relevant document sections found for your question.")

        # Show chat history
        if st.session_state.chat_history:
            st.markdown("### 📚 Previous Questions")
            for i, chat in enumerate(reversed(st.session_state.chat_history[-3:])):  # Show last 3
                with st.expander(f"Q: {chat['question'][:50]}..."):
                    st.markdown(f"**Question:** {chat['question']}")
                    st.markdown(f"**Answer:** {chat['answer']}")
                    st.caption(f"Used {chat['chunks_used']} document sections")

    def render_sidebar(self):
        """Render sidebar"""
        with st.sidebar:
            st.title(":bar_chart: Status Dashboard")

            # API Status
            if ANTHROPIC_AVAILABLE:
                st.success("✅ Claude API Available")
            else:
                st.error("❌ Claude API Not Available")
                st.code("pip install anthropic")

            # PDF Processing Status
            if PDF_PROCESSING_AVAILABLE:
                st.success("✅ PDF Processing Available")
            else:
                st.error("❌ PDF Processing Not Available")
                st.code("pip install PyPDF2")

            # Document Status
            if st.session_state.processed_text:
                st.success("✅ Documents Processed")
                chunks_count = len(st.session_state.document_chunks)
                st.metric("Text Chunks", chunks_count)
                st.metric("Total Characters", f"{len(st.session_state.processed_text):,}")
            else:
                st.info("📄 No Documents Processed")

            st.markdown("---")
            st.markdown("### 🎯 Perfect For:")
            st.markdown("- Annual report analysis")
            st.markdown("- IPO filing review")
            st.markdown("- Risk factor identification")
            st.markdown("- Financial data verification")
            st.markdown("- Compliance checking")

            st.markdown("---")
            st.markdown("### 🔒 Privacy & Security")
            st.markdown("- Documents processed locally")
            st.markdown("- No permanent storage")
            st.markdown("- Secure API handling")

    def run(self):
        """Run the application"""
        self.render_header()
        self.render_sidebar()

        api_key = self.render_api_setup()
        self.render_document_upload()
        self.render_chat_interface(api_key)


if __name__ == "__main__":
    app = SimpleRAGApp()
    app.run()