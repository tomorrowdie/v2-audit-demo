"""
Contextual RAG Document Upload Module
Phase 1: Cloud APIs (Claude/Gemini)
Phase 2: Local Ollama (Fully Integrated)
V6.5: Deep Clean — Saves directly to Vault, updates st.session_state.doc_paths,
      and removes dependencies on root-level 'comparison_doc1' folders.
"""

import streamlit as st
from langchain_community.vectorstores import FAISS

try:
    from langchain_huggingface import HuggingFaceEmbeddings
except ImportError:
    from langchain_community.embeddings import HuggingFaceEmbeddings

import os
import shutil
from typing import Optional, Callable

from core.auth.registry import build_llm
from config import (
    EMBEDDING_MODEL,
    EMBEDDING_DEVICE,
    NORMALIZE_EMBEDDINGS,
    SUMMARY_MAX_CHARS,
    CHUNK_CONTEXT_MAX_CHARS,
    CHUNK_BATCH_SIZE,
)
from core.pdf_processor import extract_pdf_text, intelligent_chunking


# --- LLM Helpers ---

def _make_llm(provider: str, api_key: str, model: str = None):
    """Build an LLM via the unified registry."""
    return build_llm(provider=provider, api_key=api_key, model=model)


def generate_pdf_summary(
    pdf_text: str, provider: str, api_key: str, model: str
) -> Optional[str]:
    """Generate a global summary using the Central Brain."""
    try:
        llm = _make_llm(provider, api_key, model)
        text_for_summary = pdf_text[:SUMMARY_MAX_CHARS]
        prompt = f"""You are analyzing a document for a financial/business context.
Generate a concise 2-3 sentence summary.

DOCUMENT TEXT:
{text_for_summary}

SUMMARY:"""
        response = llm.invoke(prompt)
        return response.content.strip()
    except Exception as e:
        print(f"Error generating summary: {e}")
        return "Document containing business/financial information"


def _build_chunk_prompt(chunk: str, pdf_summary: str) -> str:
    """Build the prompt for a single chunk context generation."""
    chunk_trimmed = chunk[:CHUNK_CONTEXT_MAX_CHARS]
    return f"""Generate a brief 1-sentence "Cheat Note" for this chunk.

CONTEXT: {pdf_summary}
CHUNK: {chunk_trimmed}

CHEAT NOTE:"""


def generate_chunk_contexts_batch(
    chunks: list,
    pdf_summary: str,
    provider: str,
    api_key: str,
    model: str,
    progress_callback: Optional[Callable] = None,
) -> list:
    """
    Generate context for ALL chunks using batched LLM calls.
    """
    llm = _make_llm(provider, api_key, model)
    contexts = []
    total = len(chunks)

    for batch_start in range(0, total, CHUNK_BATCH_SIZE):
        batch_end = min(batch_start + CHUNK_BATCH_SIZE, total)
        batch_chunks = chunks[batch_start:batch_end]
        batch_prompts = [_build_chunk_prompt(c, pdf_summary) for c in batch_chunks]

        try:
            # llm.batch() sends all prompts in one network round-trip
            batch_responses = llm.batch(batch_prompts)
            for resp in batch_responses:
                contexts.append(resp.content.strip())
        except Exception:
            # Fallback: if batch fails, process individually
            for prompt in batch_prompts:
                try:
                    resp = llm.invoke(prompt)
                    contexts.append(resp.content.strip())
                except Exception:
                    contexts.append(f"Contains: {batch_chunks[len(contexts) - batch_start][:100]}...")

        if progress_callback:
            progress = 40 + int((batch_end / total) * 40)
            progress_callback(progress, f"Processing chunks {batch_end}/{total}...")

    return contexts


# --- Main RAG Pipeline ---

def create_rag_vector_store(
    text: str,
    store_name: str,
    provider: str,
    api_key: str,
    model: str,
    progress_callback: Optional[Callable] = None,
    project_manager=None,
    project_id: str | None = None,
    doc_key: str | None = None,
) -> bool:
    """
    Create a vector store using Contextual RAG approach.
    V6.5: If project_manager is present, saves ONLY to Vault (no root files).
    """
    try:
        embeddings = HuggingFaceEmbeddings(
            model_name=EMBEDDING_MODEL,
            model_kwargs={"device": EMBEDDING_DEVICE},
            encode_kwargs={"normalize_embeddings": NORMALIZE_EMBEDDINGS},
        )

        # Step 1: Global summary
        if progress_callback:
            progress_callback(15, "Generating document summary...")
        pdf_summary = generate_pdf_summary(text, provider, api_key, model)

        # Step 2: Chunk
        if progress_callback:
            progress_callback(30, "Splitting document into chunks...")
        chunks = intelligent_chunking(text)

        # Step 3: Batch context generation
        if progress_callback:
            progress_callback(40, f"Generating context for {len(chunks)} chunks (batched)...")

        contexts = generate_chunk_contexts_batch(
            chunks, pdf_summary, provider, api_key, model, progress_callback
        )

        # Step 4: Build texts + metadata
        texts_with_context = []
        metadatas = []
        for idx, (chunk, context) in enumerate(zip(chunks, contexts)):
            texts_with_context.append(f"Context: {context}\n\nContent: {chunk}")
            metadatas.append({
                "original_chunk": chunk,
                "chunk_context": context,
                "pdf_summary": pdf_summary,
                "chunk_index": idx,
                "chunk_count": len(chunks),
            })

        # Step 5: Create vector store
        if progress_callback:
            progress_callback(80, "Creating vector embeddings...")
        vector_store = FAISS.from_texts(
            texts=texts_with_context,
            embedding=embeddings,
            metadatas=metadatas,
        )

        summary_text = f"DOCUMENT SUMMARY:\n{pdf_summary}\n\nCHUNK COUNT: {len(chunks)}\n"

        # Step 6: Save Logic (V6.5)
        if project_manager and project_id and doc_key:
            if progress_callback:
                progress_callback(90, "Saving to Vault...")
            # Save to Vault via ProjectManager
            doc_dir = project_manager.save_artifacts(
                project_id, doc_key, text, summary_text, vector_store,
            )
            
            # UPDATE STATE: Now we know the exact paths
            if "doc_paths" not in st.session_state:
                st.session_state.doc_paths = {}
            
            st.session_state.doc_paths[f"{doc_key}_text"] = os.path.join(doc_dir, "raw_text.txt")
            st.session_state.doc_paths[f"{doc_key}_summary"] = os.path.join(doc_dir, "summary.txt")
            st.session_state.doc_paths[f"{doc_key}_index"] = os.path.join(doc_dir, "faiss_index")
            
        else:
            # Legacy Fallback (only if no project manager)
            if progress_callback:
                progress_callback(90, "Saving locally (legacy mode)...")
            vector_store.save_local(f"comparison_{store_name}")
            with open(f"comparison_{store_name}_text.txt", "w", encoding="utf-8") as f:
                f.write(text)
            with open(f"comparison_{store_name}_summary.txt", "w", encoding="utf-8") as f:
                f.write(summary_text)

        if progress_callback:
            progress_callback(100, "Vector store created successfully!")
        return True

    except Exception as e:
        print(f"Error in create_rag_vector_store: {e}")
        return False


# --- Streamlit UI ---

def _check_ready(doc_key):
    """Helper to check if a doc is ready using dynamic paths."""
    if "doc_paths" not in st.session_state:
        return False
    path = st.session_state.doc_paths.get(f"{doc_key}_text")
    return path and os.path.exists(path)

def _get_path(doc_key, type_suffix):
    """Helper to safely get path from state."""
    key = f"{doc_key}_{type_suffix}"
    return st.session_state.doc_paths.get(key)

def _process_document(
    doc_file, store_name: str, provider: str, api_key: str, model: str,
    project_manager=None, project_id: str | None = None, doc_key: str | None = None,
):
    """Shared upload+process logic for both Document A and Document B."""
    progress_bar = st.progress(0)
    status_text = st.empty()

    def update_progress(value, message):
        progress_bar.progress(value / 100)
        status_text.text(message)

    try:
        update_progress(5, "Step 1/4: Extracting text from PDF...")
        text = extract_pdf_text(doc_file)
        if not text:
            status_text.error("Could not extract text from PDF")
            return False

        update_progress(10, "Step 2/4: Processing with Contextual RAG...")
        if create_rag_vector_store(
            text, store_name, provider, api_key, model, update_progress,
            project_manager=project_manager,
            project_id=project_id,
            doc_key=doc_key,
        ):
            st.success(f"Document processed successfully with Contextual RAG! ({len(text):,} characters)")
            st.balloons()
            return True
        else:
            status_text.error("Error creating RAG vector store")
            return False
    except Exception as e:
        status_text.error(f"Error: {e}")
        return False


def upload_and_process_rag(
    provider: str, api_key: str, model: str = None, project_manager=None, user_id: str = "dev_admin",
):
    """Main entry point for Contextual RAG document upload. Called from app.py."""

    if "rag_doc1_processed" not in st.session_state:
        st.session_state.rag_doc1_processed = False
    if "rag_doc2_processed" not in st.session_state:
        st.session_state.rag_doc2_processed = False
    
    # Init doc_paths if missing
    if "doc_paths" not in st.session_state:
        st.session_state.doc_paths = {
            "doc1_text": None, "doc2_text": None,
            "doc1_summary": None, "doc2_summary": None,
            "doc1_index": None, "doc2_index": None
        }

    st.title("Contextual RAG Document Upload")
    st.markdown("### Upload & Process Documents with Contextual RAG")

    st.markdown("""
    **What is Contextual RAG?**
    - Generates a global summary of your document
    - Creates "Cheat Notes" for each section
    - Embeds context + content for smarter retrieval
    - Preserves original content for accurate display
    """)

    st.info(
        f"**This program uses Contextual RAG for intelligent document processing.**\n"
        f"Using **{provider}** provider for LLM processing."
    )

    # Check readiness via V6.5 dynamic paths
    doc1_exists = _check_ready("doc1")
    doc2_exists = _check_ready("doc2")

    if doc1_exists and doc2_exists:
        st.success("Both documents are already processed with Contextual RAG!")
        col1, col2 = st.columns(2)
        for col, name in [(col1, "doc1"), (col2, "doc2")]:
            label = "A" if name == "doc1" else "B"
            with col:
                text_path = _get_path(name, "text")
                if text_path and os.path.exists(text_path):
                    with open(text_path, "r", encoding="utf-8") as f:
                        text = f.read()
                    st.info(f"**Document {label}**: {len(text):,} characters")
                
                summary_path = _get_path(name, "summary")
                if summary_path and os.path.exists(summary_path):
                    with open(summary_path, "r", encoding="utf-8") as f:
                        summary = f.read()
                    with st.expander(f"View Document {label} Summary"):
                        st.markdown(summary)
        st.markdown("---")
        st.warning("Upload new documents will overwrite existing ones!")

    # Document upload section
    st.markdown("---")
    st.subheader("Upload Documents")

    col1, col2 = st.columns(2)

    # Resolve project context from both uploaders before processing
    doc1_file = None
    doc2_file = None

    # Document A
    with col1:
        st.markdown("#### Document A (Original/Reference)")
        doc1_file = st.file_uploader("Upload Document A", type=["pdf"], key="doc1_upload_rag")
        if _check_ready("doc1"):
            st.success("Document A ready (Contextual RAG)")
            text_path = _get_path("doc1", "text")
            if text_path and os.path.exists(text_path):
                with open(text_path, "r", encoding="utf-8") as f:
                    st.caption(f"Length: {len(f.read()):,} characters")

    # Document B
    with col2:
        st.markdown("#### Document B (New/Modified)")
        doc2_file = st.file_uploader("Upload Document B", type=["pdf"], key="doc2_upload_rag")
        if _check_ready("doc2"):
            st.success("Document B ready (Contextual RAG)")
            text_path = _get_path("doc2", "text")
            if text_path and os.path.exists(text_path):
                with open(text_path, "r", encoding="utf-8") as f:
                    st.caption(f"Length: {len(f.read()):,} characters")

    # --- Process with dedup ---
    if doc1_file and doc2_file:
        # Check for existing project via hash dedup
        project_id = None
        if project_manager:
            file1_bytes = doc1_file.getvalue()
            file2_bytes = doc2_file.getvalue()
            project = project_manager.get_or_create(
                user_id, file1_bytes, doc1_file.name, file2_bytes, doc2_file.name,
            )
            if not project["is_new"]:
                st.info(f"Project already exists: **{project['name']}**")
                if st.button("Load existing project (skip processing)", key="dedup_load"):
                    # V6.5: Load paths from Vault
                    paths = project_manager.activate_project(project["id"])
                    st.session_state.doc_paths = paths
                    
                    st.session_state.rag_doc1_processed = True
                    st.session_state.rag_doc2_processed = True
                    st.session_state.active_project_id = project["id"]
                    st.rerun()
            project_id = project["id"]

        if st.button("Process Both with Contextual RAG", key="process_both_rag", type="primary"):
            # Process doc1
            doc1_file.seek(0)
            ok1 = _process_document(
                doc1_file, "doc1", provider, api_key, model,
                project_manager=project_manager, project_id=project_id, doc_key="doc1",
            )
            if ok1:
                st.session_state.rag_doc1_processed = True
            # Process doc2
            doc2_file.seek(0)
            ok2 = _process_document(
                doc2_file, "doc2", provider, api_key, model,
                project_manager=project_manager, project_id=project_id, doc_key="doc2",
            )
            if ok2:
                st.session_state.rag_doc2_processed = True
            # Mark project complete
            if ok1 and ok2 and project_manager and project_id:
                project_manager.mark_complete(project_id)
                st.session_state.active_project_id = project_id
            if ok1 and ok2:
                st.rerun()

    elif doc1_file:
        with col1:
            if st.button("Process with Contextual RAG", key="process_doc1_rag"):
                # Warning: Partial processing doesn't fully support V6.5 Vault logic as well as batch
                if _process_document(doc1_file, "doc1", provider, api_key, model):
                    st.session_state.rag_doc1_processed = True
                    st.rerun()
    elif doc2_file:
        with col2:
            if st.button("Process with Contextual RAG", key="process_doc2_rag"):
                if _process_document(doc2_file, "doc2", provider, api_key, model):
                    st.session_state.rag_doc2_processed = True
                    st.rerun()

    # Next step
    if _check_ready("doc1") and _check_ready("doc2"):
        st.markdown("---")
        st.success("Both documents are ready with Contextual RAG!")
        st.info(
            "**Upload Complete!**\n\n"
            "Next step: Go back to the main menu and select **\"Document Comparison\"** to analyze differences."
        )

    # Clear button
    st.markdown("---")
    if st.button("Clear All Processed Documents"):
        # V6.5: Clean Session State
        st.session_state.doc_paths = {
            "doc1_text": None, "doc2_text": None,
            "doc1_summary": None, "doc2_summary": None,
            "doc1_index": None, "doc2_index": None
        }
        st.session_state.rag_doc1_processed = False
        st.session_state.rag_doc2_processed = False
        st.session_state.pop("active_project_id", None)
        st.success("Session cleared! (Vault data preserved)")
        st.rerun()


if __name__ == "__main__":
    st.set_page_config(page_title="Contextual RAG Upload", page_icon="📤", layout="wide")
    st.error("This module should be called from app.py with API credentials")