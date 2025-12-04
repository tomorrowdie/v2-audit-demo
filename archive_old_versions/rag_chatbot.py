import streamlit as st
from PyPDF2 import PdfReader
from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain_google_genai import GoogleGenerativeAIEmbeddings
import google.generativeai as genai
from langchain.vectorstores import FAISS
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain.chains.question_answering import load_qa_chain
from langchain.prompts import PromptTemplate
import os


def get_pdf_text(pdf_docs):
    text = ""
    for pdf in pdf_docs:
        pdf_reader = PdfReader(pdf)
        for page in pdf_reader.pages:
            text += page.extract_text()
    return text


def get_text_chunks(text):
    """
    Improved chunking strategy with semantic boundaries and adaptive overlap
    """
    # Adaptive chunk size and overlap based on document length
    doc_length = len(text)

    if doc_length > 100000:  # Large documents
        chunk_size = 8000
        chunk_overlap = 2000  # 25% overlap
    elif doc_length > 50000:  # Medium documents
        chunk_size = 6000
        chunk_overlap = 1500  # 25% overlap
    else:  # Small documents
        chunk_size = 4000
        chunk_overlap = 1000  # 25% overlap

    # Use semantic separators to split on logical boundaries
    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=[
            "\n\n\n",  # Multiple line breaks (section breaks)
            "\n\n",  # Paragraph breaks
            "\n",  # Line breaks
            ". ",  # Sentence endings
            "! ",  # Exclamation endings
            "? ",  # Question endings
            "; ",  # Semicolon breaks
            ", ",  # Comma breaks
            " ",  # Space breaks
            ""  # Character level (fallback)
        ],
        length_function=len,
    )

    chunks = text_splitter.split_text(text)

    # Post-process chunks to ensure quality
    processed_chunks = []
    for i, chunk in enumerate(chunks):
        # Skip very small chunks (likely fragmented)
        if len(chunk.strip()) < 100:
            continue

        # Add chunk metadata for better context
        chunk_with_metadata = f"[Document Section {i + 1}]\n{chunk.strip()}"
        processed_chunks.append(chunk_with_metadata)

    return processed_chunks


def get_vector_store(text_chunks, api_key):
    """
    Create vector store with improved error handling
    """
    try:
        embeddings = GoogleGenerativeAIEmbeddings(
            model="models/embedding-001",
            google_api_key=api_key
        )
        vector_store = FAISS.from_texts(text_chunks, embedding=embeddings)
        vector_store.save_local("faiss_index")
        return True
    except Exception as e:
        st.error(f"Error creating vector store: {str(e)}")
        return False


def get_conversational_chain(api_key):
    """
    Enhanced prompt template for better context understanding
    """
    prompt_template = """
    You are an AI assistant analyzing documents. Use the provided context to answer questions accurately and comprehensively.

    Instructions:
    - Provide detailed answers based on the context
    - If the answer spans multiple sections, synthesize the information
    - If the answer is not in the context, clearly state "The answer is not available in the provided context"
    - Cite specific sections when possible
    - For numerical data, be precise and include units/context

    Context:
    {context}

    Question: {question}

    Detailed Answer:
    """

    model = ChatGoogleGenerativeAI(
        model="gemini-pro",
        temperature=0.3,
        google_api_key=api_key
    )
    prompt = PromptTemplate(template=prompt_template, input_variables=["context", "question"])
    chain = load_qa_chain(model, chain_type="stuff", prompt=prompt)
    return chain


def user_input(user_question, api_key):
    """
    Enhanced user input processing with better retrieval
    """
    try:
        embeddings = GoogleGenerativeAIEmbeddings(
            model="models/embedding-001",
            google_api_key=api_key
        )

        # Load the vector database
        new_db = FAISS.load_local("faiss_index", embeddings, allow_dangerous_deserialization=True)

        # Retrieve top-k most relevant chunks (reduced from default for cost optimization)
        docs = new_db.similarity_search(user_question, k=4)

        # Get conversational chain
        chain = get_conversational_chain(api_key)

        # Generate response
        response = chain(
            {"input_documents": docs, "question": user_question},
            return_only_outputs=True
        )

        # Display response with better formatting
        st.markdown("### 📋 Answer:")
        st.write(response["output_text"])

        # Show source chunks for transparency (optional)
        with st.expander("📖 View Source Context"):
            for i, doc in enumerate(docs):
                st.markdown(f"**Source {i + 1}:**")
                st.text(doc.page_content[:500] + "..." if len(doc.page_content) > 500 else doc.page_content)
                st.markdown("---")

    except Exception as e:
        st.error(f"Error processing question: {str(e)}")


def show_page():
    """
    Main function for the RAG Chatbot page
    """
    st.markdown("""
    ## 🤖 Document Genie: AI-Powered Document Analysis

    This intelligent chatbot uses Retrieval-Augmented Generation (RAG) with Google's Gemini-PRO to analyze your PDF documents. 
    Simply upload your documents, ask questions, and get precise, contextual answers.

    ### 🚀 Features:
    - **Smart Chunking**: Adaptive text splitting with semantic boundaries
    - **Cost Optimized**: Intelligent retrieval to minimize API costs
    - **Source Transparency**: View the exact document sections used for answers
    - **Multi-Document Support**: Analyze multiple PDFs simultaneously

    ### 📋 How to Use:
    1. Enter your Google API key below
    2. Upload PDF files in the sidebar
    3. Process the documents
    4. Ask questions about your documents
    """)

    # Initialize session state for API key
    if 'rag_api_key' not in st.session_state:
        st.session_state.rag_api_key = ""

    # API key input
    api_key = st.text_input(
        "🔑 Enter your Google API Key:",
        type="password",
        key="rag_api_key_input",
        help="Get your API key from: https://makersuite.google.com/app/apikey",
        value=st.session_state.rag_api_key
    )

    if api_key:
        st.session_state.rag_api_key = api_key

    # Main chat interface
    st.markdown("---")
    st.subheader("💬 Chat with Your Documents")

    user_question = st.text_input(
        "Ask a question about your uploaded documents:",
        key="rag_user_question",
        placeholder="e.g., What are the main findings in the research paper?"
    )

    if user_question and api_key:
        # Check if FAISS index exists
        if os.path.exists("faiss_index"):
            user_input(user_question, api_key)
        else:
            st.warning("⚠️ Please upload and process documents first before asking questions.")

    # Sidebar for document upload and processing
    with st.sidebar:
        st.title("📁 Document Management")

        pdf_docs = st.file_uploader(
            "Upload PDF Files",
            accept_multiple_files=True,
            key="rag_pdf_uploader",
            type=['pdf']
        )

        # Display current status
        if os.path.exists("faiss_index"):
            st.success("✅ Documents are processed and ready!")
        else:
            st.info("📄 No documents processed yet")

        # Add chunking strategy info
        with st.expander("ℹ️ Chunking Strategy Details"):
            st.markdown("""
            **Smart Document Processing:**
            - 📏 Adaptive chunk sizes (4K-8K chars)
            - 🔄 25% overlap for context preservation
            - 🎯 Semantic splitting on logical boundaries
            - 🔍 Quality filtering for better results
            - 💰 Cost-optimized retrieval (top 4 chunks)
            """)

        # Process button
        if st.button(
                "🚀 Process Documents",
                key="rag_process_button",
                disabled=not (pdf_docs and api_key),
                help="Upload PDFs and enter API key to enable processing"
        ):
            if pdf_docs and api_key:
                with st.spinner("🔄 Processing documents..."):
                    try:
                        # Extract text
                        raw_text = get_pdf_text(pdf_docs)

                        if raw_text.strip():
                            # Create chunks with improved strategy
                            text_chunks = get_text_chunks(raw_text)

                            # Display processing info
                            st.info(f"📊 Created {len(text_chunks)} chunks from {len(pdf_docs)} document(s)")

                            # Create vector store
                            if get_vector_store(text_chunks, api_key):
                                st.success("✅ Documents processed successfully! You can now ask questions.")
                                st.balloons()
                            else:
                                st.error("❌ Failed to process documents. Please check your API key and try again.")
                        else:
                            st.error("❌ No text could be extracted from the uploaded PDFs.")
                    except Exception as e:
                        st.error(f"❌ Error processing documents: {str(e)}")
            else:
                st.error("⚠️ Please upload PDF files and enter your API key before processing.")

        # Clear processed documents option
        if os.path.exists("faiss_index"):
            st.markdown("---")
            if st.button("🗑️ Clear Processed Documents", key="clear_docs_button"):
                try:
                    import shutil
                    if os.path.exists("faiss_index"):
                        shutil.rmtree("faiss_index")
                    st.success("✅ Processed documents cleared!")
                    st.rerun()
                except Exception as e:
                    st.error(f"❌ Error clearing documents: {str(e)}")