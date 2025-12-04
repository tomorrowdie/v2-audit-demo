import streamlit as st
from PyPDF2 import PdfReader
from langchain_community.embeddings import HuggingFaceEmbeddings
from langchain_community.vectorstores import FAISS
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_anthropic import ChatAnthropic
from langchain.prompts import PromptTemplate
from langchain.docstore.document import Document
import os
import shutil

# --- New: Contextual Processor ---
class ContextualProcessor:
    def __init__(self, api_key):
        # Use Claude for development stage; can switch to ChatOllama for future deployment
        self.llm = ChatAnthropic(
            model="claude-3-haiku-20240307", # Using Haiku because it's fast and cheap, sufficient for summarization
            anthropic_api_key=api_key,
            temperature=0,
            max_tokens=1024
        )
    
    def generate_document_summary(self, full_text: str) -> str:
        """Generate a global summary of the entire document"""
        # If the document is too long, take only the beginning, middle, and end for the summary (to save tokens)
        if len(full_text) > 20000:
            summary_context = full_text[:5000] + "\n...\n" + full_text[-5000:]
        else:
            summary_context = full_text

        prompt = f"""
        You are an AI analyst. Please provide a concise summary (2-3 sentences) of the following document. 
        Identify the company name, the type of document (e.g., financial report, legal notice), and the main subject.
        
        Document Content:
        {summary_context}
        
        Summary:
        """
        response = self.llm.invoke(prompt)
        return response.content

    def generate_chunk_context(self, chunk: str, doc_summary: str) -> str:
        """Generate context (Cheat Note) for each chunk"""
        prompt = f"""
        <document_summary>
        {doc_summary}
        </document_summary>
        
        <chunk>
        {chunk}
        </chunk>
        
        Based on the document summary, explain the specific context of the chunk above in 1 short sentence.
        Start with "This section is about..." or "This discusses...".
        Do NOT repeat the content, just give context.
        
        Context:
        """
        try:
            response = self.llm.invoke(prompt)
            return response.content.strip()
        except Exception:
            return "" # If an error occurs, prefer leaving it empty rather than crashing the program

# ----------------------------------

def extract_pdf_text(pdf_file) -> str:
    """Extract text from PDF file with page markers"""
    try:
        pdf_reader = PdfReader(pdf_file)
        text = ""
        for page_num, page in enumerate(pdf_reader.pages):
            page_text = page.extract_text()
            if page_text.strip():
                text += f"\n\n[Page {page_num + 1}]\n{page_text}"
        return text
    except Exception as e:
        st.error(f"Error reading PDF: {str(e)}")
        return ""

def create_vector_store(text: str, store_name: str, api_key: str = None) -> bool:
    """Create a Contextual vector store"""
    try:
        # 1. Initialize Embeddings (Keep using Local to save money)
        embeddings = HuggingFaceEmbeddings(
            model_name="sentence-transformers/all-MiniLM-L6-v2",
            model_kwargs={'device': 'cpu'},
            encode_kwargs={'normalize_embeddings': True}
        )

        # 2. Adjust chunking strategy
        # Note: Contextual RAG doesn't need huge chunks like 8000
        # Smaller chunks (e.g., 2000-3000) with context are more accurate
        text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=3000, # Reduced from 8000 to 3000
            chunk_overlap=300,
            length_function=len
        )
        raw_chunks = text_splitter.split_text(text)

        final_documents = []
        
        # 3. Add Contextual Logic (if API Key exists)
        if api_key:
            status_text = st.empty()
            progress_bar = st.progress(0)
            
            processor = ContextualProcessor(api_key)
            
            # A. Generate Global Summary
            status_text.text("🤖 Generating Global Document Summary...")
            doc_summary = processor.generate_document_summary(text)
            st.info(f"📝 Document Summary: {doc_summary}")
            
            # B. Contextualize each chunk
            status_text.text("🧠 Contextualizing Chunks (Adding 'Cheat Notes')...")
            total_chunks = len(raw_chunks)
            
            for i, chunk_text in enumerate(raw_chunks):
                # Update progress bar
                progress = (i / total_chunks)
                progress_bar.progress(progress)
                
                # Generate Context
                chunk_context = processor.generate_chunk_context(chunk_text, doc_summary)
                
                # *** Critical Step ***
                # Prepend context to the original content
                combined_content = f"__CONTEXT: {chunk_context}__\n\n{chunk_text}"
                
                # Save Document Object
                # page_content = combined_content (Used for searching)
                # metadata = original_content (Used for final display, don't want users to see the Cheat Note)
                doc = Document(
                    page_content=combined_content,
                    metadata={
                        "original_content": chunk_text, 
                        "context": chunk_context
                    }
                )
                final_documents.append(doc)
            
            progress_bar.progress(1.0)
            status_text.text("✅ Contextualization Complete!")
            
        else:
            # If no Key, revert to old method (Fallback)
            st.warning("⚠️ No API Key provided. Using standard chunking without context.")
            final_documents = [Document(page_content=c, metadata={"original_content": c}) for c in raw_chunks]

        # 4. Build Vector Store
        vector_store = FAISS.from_documents(final_documents, embeddings)
        vector_store.save_local(f"comparison_{store_name}")

        # 5. Save raw text
        with open(f"comparison_{store_name}_text.txt", "w", encoding="utf-8") as f:
            f.write(text)

        return True
    except Exception as e:
        st.error(f"Error creating vector store: {str(e)}")
        return False

# --- UI Section Modifications ---
# Inside show_page(), you need to add an API Key input for document_upload to use
# Because the upload process now requires LLM intervention