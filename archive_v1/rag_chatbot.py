import streamlit as st
from PyPDF2 import PdfReader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_anthropic import ChatAnthropic
from langchain_community.vectorstores import FAISS
from langchain.chains.question_answering import load_qa_chain
from langchain.prompts import PromptTemplate
from langchain_community.embeddings import HuggingFaceEmbeddings
import os
import re
from typing import List, Dict, Optional

# Claude Models Configuration
CLAUDE_MODELS = {
    'claude-sonnet-4-5-20250929': {
        'name': 'Claude Sonnet 4.5',
        'description': 'Smartest model, best for complex analysis',
        'tier': 'recommended'
    },
    'claude-opus-4-20250514': {
        'name': 'Claude Opus 4.1',
        'description': 'High intelligence, thorough responses',
        'tier': 'advanced'
    },
    'claude-3-5-sonnet-20241022': {
        'name': 'Claude 3.5 Sonnet',
        'description': 'Balanced performance and speed',
        'tier': 'standard'
    },
    'claude-3-haiku-20240307': {
        'name': 'Claude 3 Haiku',
        'description': 'Fastest and most cost-effective',
        'tier': 'economy'
    }
}

# Gemini Models Configuration (Strict Gemini 2.5 Only)
GEMINI_MODELS = {
    "gemini-2.5-pro": {
        "name": "Gemini 2.5 Pro (Powerful)",
        "description": "Most capable Gemini model, best for complex analysis",
        "cost": "High"
    },
    "gemini-2.5-flash": {
        "name": "Gemini 2.5 Flash (Fast)",
        "description": "Fast and cost-effective Gemini model",
        "cost": "Low"
    }
}

# Chunk Overlap Configuration
OVERLAP_CONFIGS = {
    '25': {
        'name': 'Standard (25%)',
        'icon': '💰',
        'description': 'Cost-effective, good for most documents',
        'use_cases': [
            '📰 News articles and blog posts',
            '📖 Books and narratives',
            '📝 General business documents',
            '💬 Conversational content'
        ],
        'pros': 'Lower cost, faster processing',
        'cons': 'May miss context at chunk boundaries'
    },
    '35': {
        'name': 'High Context (35%)',
        'icon': '🎯',
        'description': 'Balanced approach for complex documents',
        'use_cases': [
            '📚 Academic and research papers',
            '📊 Technical documentation',
            '💼 Detailed business reports',
            '🔬 Scientific articles'
        ],
        'pros': 'Better context preservation, fewer missed connections',
        'cons': 'Moderate increase in cost and processing time'
    },
    '40': {
        'name': 'Maximum (40%)',
        'icon': '🔒',
        'description': 'Maximum context preservation (⚠️ Higher cost)',
        'use_cases': [
            '⚖️ Legal contracts and agreements',
            '🏥 Medical records and clinical notes',
            '💵 Financial reports and audits',
            '🔬 Complex technical manuals'
        ],
        'pros': 'Maximum context retention, best accuracy',
        'cons': '20-30% higher costs, slower processing'
    }
}


def get_pdf_text(pdf_docs):
    """
    Extract text from PDFs with enhanced metadata tracking
    """
    text = ""
    processed_docs = 0

    for pdf_doc in pdf_docs:
        try:
            pdf_reader = PdfReader(pdf_doc)
            doc_text = ""

            for page_num, page in enumerate(pdf_reader.pages):
                try:
                    page_text = page.extract_text()
                    if page_text.strip():
                        # Add page marker for reference
                        doc_text += f"\n\n[Page {page_num + 1}]\n{page_text}"
                except Exception as e:
                    st.warning(f"Could not extract text from page {page_num + 1} of {pdf_doc.name}")
                    continue

            if doc_text.strip():
                # Add document separator and metadata
                text += f"\n\n[DOCUMENT: {pdf_doc.name}]\n{doc_text}"
                processed_docs += 1
            else:
                st.warning(f"No readable text found in {pdf_doc.name}")

        except Exception as e:
            st.error(f"Error processing {pdf_doc.name}: {str(e)}")
            continue

    if processed_docs > 0:
        st.info(f"✅ Successfully processed {processed_docs} out of {len(pdf_docs)} documents")

    return text


def contains_financial_data(chunk: str) -> bool:
    """Check if chunk contains financial data indicators"""
    financial_indicators = [
        r'\$[\d,]+\.?\d*\s*(million|billion|thousand)?',
        r'revenue', r'net\s+income', r'gross\s+profit',
        r'operating\s+income', r'cash\s+flow', r'total\s+assets',
        r'stockholders?\s+equity', r'earnings\s+per\s+share', r'ebitda'
    ]
    chunk_lower = chunk.lower()
    return any(re.search(pattern, chunk_lower, re.IGNORECASE) for pattern in financial_indicators)


def contains_numerical_data(chunk: str) -> bool:
    """Check if chunk contains significant numerical data"""
    numerical_patterns = [
        r'\d+%',  # Percentages
        r'\$[\d,]+',  # Dollar amounts
        r'\b\d{1,3}(?:,\d{3})+\b',  # Large numbers with commas
        r'\b\d+\.\d+\b'  # Decimal numbers
    ]
    return any(re.search(pattern, chunk) for pattern in numerical_patterns)


def extract_chunk_metadata(chunk: str) -> Dict:
    """Extract metadata from a text chunk"""
    metadata = {
        "document_name": None,
        "page_numbers": []
    }

    # Extract document name
    doc_match = re.search(r'\[DOCUMENT: ([^\]]+)\]', chunk)
    if doc_match:
        metadata["document_name"] = doc_match.group(1)

    # Extract page numbers
    page_matches = re.findall(r'\[Page (\d+)\]', chunk)
    if page_matches:
        metadata["page_numbers"] = [int(page) for page in page_matches]

    return metadata


def get_text_chunks(text, overlap_percentage=25):
    """
    High-quality chunking with enhanced metadata and semantic awareness
    """
    if not text.strip():
        raise ValueError("Input text is empty")

    doc_length = len(text)

    # Adaptive chunk size based on document length
    if doc_length > 150000:  # Large documents
        chunk_size = 12000
    elif doc_length > 75000:  # Medium documents
        chunk_size = 8000
    else:  # Small documents
        chunk_size = 6000

    # Calculate overlap
    chunk_overlap = int(chunk_size * (overlap_percentage / 100))

    # Enhanced separators for better semantic splitting
    separators = [
        "\n\n\n",  # Multiple line breaks
        "\n\n",  # Paragraph breaks
        "\n",  # Line breaks
        ". ",  # Sentence ends
        "! ",
        "? ",
        "; ",
        ": ",
        ", ",
        " ",  # Words
        ""  # Characters
    ]

    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=separators,
        length_function=len,
        is_separator_regex=False,
    )

    # Split text
    raw_chunks = text_splitter.split_text(text)

    # Enhance chunks with metadata
    enhanced_chunks = []
    for idx, chunk in enumerate(raw_chunks):
        metadata = extract_chunk_metadata(chunk)

        enhanced_chunk = {
            "content": chunk,
            "chunk_id": idx,
            "has_financial_data": contains_financial_data(chunk),
            "has_numerical_data": contains_numerical_data(chunk),
            "document_name": metadata["document_name"],
            "page_numbers": metadata["page_numbers"]
        }
        enhanced_chunks.append(enhanced_chunk)

    return enhanced_chunks


def get_vector_store(text_chunks, api_key=None):
    """
    Create FAISS vector store using FREE local embeddings
    Always uses local embeddings (HuggingFace sentence-transformers)
    """
    try:
        # Always use local embeddings (FREE!)
        embeddings = HuggingFaceEmbeddings(
            model_name="sentence-transformers/all-MiniLM-L6-v2",
            model_kwargs={'device': 'cpu'},
            encode_kwargs={'normalize_embeddings': True}
        )

        # Extract text content from enhanced chunks
        texts = [chunk["content"] for chunk in text_chunks]

        # Create metadata for each chunk
        metadatas = []
        for chunk in text_chunks:
            metadata = {
                "chunk_id": chunk["chunk_id"],
                "has_financial_data": chunk["has_financial_data"],
                "has_numerical_data": chunk["has_numerical_data"],
                "document_name": chunk.get("document_name", "Unknown"),
                "page_numbers": str(chunk.get("page_numbers", []))
            }
            metadatas.append(metadata)

        # Create FAISS vector store
        vector_store = FAISS.from_texts(
            texts=texts,
            embedding=embeddings,
            metadatas=metadatas
        )

        # Save to disk
        vector_store.save_local("faiss_index")

        # Save embedding type marker
        os.makedirs("faiss_index", exist_ok=True)
        with open("faiss_index/embedding_type.txt", "w") as f:
            f.write("local")

        return True

    except Exception as e:
        st.error(f"Error creating vector store: {str(e)}")
        return False


def get_conversational_chain(api_key, model_id=None):
    """
    Enhanced prompt template with high-quality analysis capability
    Uses Claude API only
    """
    prompt_template = """
    You are an AI assistant with expertise in document analysis. Use the provided context to answer questions accurately and comprehensively.

    Instructions:
    - Provide detailed answers based strictly on the context
    - If the answer spans multiple sections, synthesize the information coherently
    - If the answer is not in the context, clearly state "The answer is not available in the provided context"
    - When citing information, reference specific sections or page numbers when available
    - For numerical data, be precise and include units/context
    - Identify any patterns, trends, or inconsistencies across different sections
    - Structure complex answers with clear organization

    Context:
    {context}

    Question: {question}

    Detailed Answer:
    """

    # Use Claude API
    default_model = "claude-3-5-sonnet-20241022"
    selected_model = model_id if model_id else default_model

    model = ChatAnthropic(
        model=selected_model,
        anthropic_api_key=api_key,
        temperature=0.3,
        max_tokens=4096
    )

    prompt = PromptTemplate(
        template=prompt_template,
        input_variables=["context", "question"]
    )

    chain = load_qa_chain(
        model,
        chain_type="stuff",
        prompt=prompt
    )

    return chain


def user_input(user_question, api_key, model_id=None):
    """
    Enhanced user input handling with rich metadata display
    """
    try:
        # Load embeddings (always local)
        embeddings = HuggingFaceEmbeddings(
            model_name="sentence-transformers/all-MiniLM-L6-v2",
            model_kwargs={'device': 'cpu'},
            encode_kwargs={'normalize_embeddings': True}
        )

        # Load vector store
        new_db = FAISS.load_local(
            "faiss_index",
            embeddings,
            allow_dangerous_deserialization=True
        )

        # Enhanced similarity search with more results
        docs_and_scores = new_db.similarity_search_with_score(user_question, k=5)

        # Get conversational chain
        chain = get_conversational_chain(api_key, model_id)

        # Extract documents
        docs = [doc for doc, score in docs_and_scores]

        # Get response
        response = chain(
            {"input_documents": docs, "question": user_question},
            return_only_outputs=True
        )

        # Display answer
        st.markdown("### 🤖 Answer:")
        st.markdown(response["output_text"])

        # Display enhanced source context
        st.markdown("---")
        st.markdown("### 📚 Source Context:")

        for idx, (doc, score) in enumerate(docs_and_scores, 1):
            relevance = (1 - score) * 100
            metadata = doc.metadata

            # Build status indicators
            indicators = []
            if metadata.get('has_financial_data'):
                indicators.append('💰 Financial Data')
            if metadata.get('has_numerical_data'):
                indicators.append('📊 Numerical Data')

            with st.expander(f"📄 Source {idx} (Relevance: {relevance:.1f}%)"):
                # Display metadata
                if metadata.get('document_name'):
                    st.markdown(f"**📁 Document:** {metadata['document_name']}")

                if metadata.get('page_numbers'):
                    try:
                        pages = eval(metadata['page_numbers'])
                        if pages:
                            st.markdown(f"**📖 Pages:** {pages}")
                    except:
                        pass

                if indicators:
                    st.markdown(f"**🏷️ Contains:** {', '.join(indicators)}")

                # Display content
                st.markdown("**Content:**")
                st.text(doc.page_content[:1000] + ("..." if len(doc.page_content) > 1000 else ""))

    except Exception as e:
        st.error(f"Error processing question: {str(e)}")


def show_page():
    """
    Main Streamlit page with Claude-only configuration
    """
    # Initialize session state
    if 'rag_api_key' not in st.session_state:
        st.session_state.rag_api_key = ""
    if 'rag_selected_overlap' not in st.session_state:
        st.session_state.rag_selected_overlap = '25'
    if 'rag_overlap_percentage' not in st.session_state:
        st.session_state.rag_overlap_percentage = '25'

    # Header
    st.title("🤖 Enhanced RAG Chatbot - Claude Edition")
    st.markdown("### 💎 High-Quality Document Analysis with FREE Local Embeddings")

    # Main configuration
    st.markdown("---")
    st.subheader("🔑 API Configuration")

    # Claude API Key input
    api_key = st.text_input(
        "🔐 Enter your Claude API Key:",
        type="password",
        key="rag_api_key_input",
        help="Get your API key from: https://console.anthropic.com/",
        value=st.session_state.rag_api_key
    )

    if api_key:
        st.session_state.rag_api_key = api_key
        st.success("✅ Claude API key configured!")
    else:
        st.info("💡 Enter your Claude API key to continue. Get one at: https://console.anthropic.com/")

    # Embeddings info
    st.markdown("---")
    st.subheader("🔧 Document Processing")

    st.success("""
    ✅ **Using FREE Local Embeddings**
    - Model: `sentence-transformers/all-MiniLM-L6-v2`
    - Same quality as production systems
    - 100% offline, no API calls
    - No costs, no rate limits
    """)

    # Overlap configuration
    st.markdown("---")
    st.subheader("🔄 Chunk Overlap Strategy")

    st.info("""
    **What is overlap?** When splitting documents, overlap controls how much adjacent chunks share.
    - **25%**: Faster, lower cost, good for most documents
    - **35%**: Better context, balanced approach
    - **40%**: Maximum accuracy, higher cost (for critical documents)
    """)

    overlap_cols = st.columns(3)

    for idx, (overlap_id, config) in enumerate(OVERLAP_CONFIGS.items()):
        with overlap_cols[idx]:
            is_selected = st.session_state.rag_selected_overlap == overlap_id

            if st.button(
                    f"{config['icon']} {config['name']}\n\n{config['description']}",
                    key=f"overlap_btn_{overlap_id}",
                    use_container_width=True,
                    type="primary" if is_selected else "secondary"
            ):
                st.session_state.rag_selected_overlap = overlap_id
                st.session_state.rag_overlap_percentage = overlap_id

    selected_overlap_info = OVERLAP_CONFIGS[st.session_state.rag_selected_overlap]

    with st.expander(f"ℹ️ {selected_overlap_info['icon']} {selected_overlap_info['name']} - Click to see details"):
        st.markdown(f"**{selected_overlap_info['description']}**")
        st.markdown("\n**When to use:**")
        for use_case in selected_overlap_info['use_cases']:
            st.markdown(f"• {use_case}")
        st.markdown(f"\n**✅ Pros:** {selected_overlap_info['pros']}")
        st.markdown(f"**⚠️ Cons:** {selected_overlap_info['cons']}")

    # Model selection
    st.markdown("---")
    st.subheader("🤖 Select Claude Model")

    if 'rag_selected_model' not in st.session_state:
        st.session_state.rag_selected_model = None

    model_cols = st.columns(len(CLAUDE_MODELS))

    for idx, (model_id, model_info) in enumerate(CLAUDE_MODELS.items()):
        with model_cols[idx]:
            is_selected = st.session_state.rag_selected_model == model_id
            tier_emoji = "⭐" if model_info['tier'] == 'recommended' else "✨" if model_info[
                                                                                    'tier'] == 'advanced' else "💰" if \
            model_info['tier'] == 'economy' else "📌"

            if st.button(
                    f"{tier_emoji} {model_info['name']}\n\n{model_info['description']}",
                    key=f"model_btn_{model_id}",
                    use_container_width=True,
                    type="primary" if is_selected else "secondary"
            ):
                st.session_state.rag_selected_model = model_id

    if st.session_state.rag_selected_model and st.session_state.rag_selected_model in CLAUDE_MODELS:
        selected_model_info = CLAUDE_MODELS[st.session_state.rag_selected_model]
        st.info(f"✅ Selected: **{selected_model_info['name']}** ({st.session_state.rag_selected_model})")
    else:
        # Set default to recommended model
        for model_id, model_info in CLAUDE_MODELS.items():
            if model_info['tier'] == 'recommended':
                st.session_state.rag_selected_model = model_id
                st.info(f"✅ Default: **{model_info['name']}** ({model_id})")
                break

    # Main chat interface
    st.markdown("---")
    st.subheader("💬 Chat with Your Documents")

    user_question = st.text_input(
        "Ask a question about your uploaded documents:",
        key="rag_user_question",
        placeholder="e.g., What are the main findings? What financial data is mentioned?"
    )

    if user_question and api_key:
        if os.path.exists("faiss_index"):
            user_input(user_question, api_key, st.session_state.rag_selected_model)
        else:
            st.warning("⚠️ Please upload and process documents first before asking questions.")
    elif user_question and not api_key:
        st.warning("⚠️ Please enter your Claude API key first.")

    # Sidebar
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
            st.success("✅ Documents processed and ready!")

            if 'last_overlap_used' in st.session_state:
                st.caption(f"📊 Overlap: {st.session_state.last_overlap_used}%")

            st.caption(f"🔧 Embeddings: Local (Free)")

            if 'last_chunks_info' in st.session_state:
                info = st.session_state.last_chunks_info
                st.caption(f"📦 Chunks: {info.get('total', 0)}")
                if info.get('financial', 0) > 0:
                    st.caption(f"💰 Financial: {info['financial']}")
        else:
            st.info("📄 No documents processed yet")

        # Processing info
        with st.expander("ℹ️ RAG Processing Features"):
            st.markdown("""
            **Advanced Features:**
            - 📏 Adaptive chunk sizes (6K-12K chars)
            - 🔄 Configurable overlap (25%, 35%, 40%)
            - 🎯 Semantic splitting on logical boundaries
            - 💰 Financial data detection
            - 📊 Numerical data tracking
            - 📖 Page number preservation
            - 🔍 Enhanced metadata for better retrieval

            **Embeddings:**
            - **Local**: Free, offline, high-quality
            - Model: all-MiniLM-L6-v2
            - No API calls, no costs!
            """)

        # Process button
        if st.button(
                "🚀 Process Documents",
                key="rag_process_button",
                disabled=not pdf_docs,
                help="Upload PDFs to enable processing"
        ):
            if pdf_docs:
                with st.spinner("🔄 Processing documents with high-quality analysis..."):
                    try:
                        # Extract text
                        raw_text = get_pdf_text(pdf_docs)

                        if raw_text.strip():
                            overlap_pct = int(st.session_state.rag_overlap_percentage)

                            # Create enhanced chunks
                            text_chunks = get_text_chunks(raw_text, overlap_percentage=overlap_pct)

                            # Count financial and numerical chunks
                            financial_count = sum(1 for c in text_chunks if c.get('has_financial_data'))
                            numerical_count = sum(1 for c in text_chunks if c.get('has_numerical_data'))

                            st.info(
                                f"📊 Created {len(text_chunks)} enhanced chunks ({financial_count} with financial data, {numerical_count} with numerical data)")

                            # Store info
                            st.session_state.last_overlap_used = overlap_pct
                            st.session_state.last_chunks_info = {
                                'total': len(text_chunks),
                                'financial': financial_count,
                                'numerical': numerical_count
                            }

                            # Create vector store (always uses free local embeddings)
                            if get_vector_store(text_chunks, api_key):
                                st.success(
                                    f"✅ Documents processed with {overlap_pct}% overlap using FREE local embeddings!")
                                st.balloons()
                            else:
                                st.error("❌ Failed to process documents.")
                        else:
                            st.error("❌ No text could be extracted from the PDFs.")
                    except Exception as e:
                        st.error(f"❌ Error: {str(e)}")
            else:
                st.error("⚠️ Please upload PDF files first.")

        # Clear documents
        if os.path.exists("faiss_index"):
            st.markdown("---")
            if st.button("🗑️ Clear Processed Documents", key="clear_docs_button"):
                try:
                    import shutil
                    if os.path.exists("faiss_index"):
                        shutil.rmtree("faiss_index")
                    if 'last_overlap_used' in st.session_state:
                        del st.session_state.last_overlap_used
                    if 'last_chunks_info' in st.session_state:
                        del st.session_state.last_chunks_info
                    st.success("✅ Documents cleared!")
                    st.rerun()
                except Exception as e:
                    st.error(f"❌ Error: {str(e)}")


if __name__ == "__main__":
    show_page()