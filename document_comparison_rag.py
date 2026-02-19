"""

RAG-Based Semantic Document Comparison - Orchestrator

Cross-Lingual Audit for Printing Companies


Refactored V6.5:

- Reads directly from Vault paths (st.session_state.doc_paths).

- Implements Tab 2 (Vector Compare) with Sensitivity Slider.

- Preserves Tab 3 (Semantic Audit) logic.

"""


import streamlit as st

import json

import os

from datetime import datetime

from typing import Dict, List


# LangChain / Vector Store

try:

    from langchain_community.vectorstores import FAISS

    from langchain_huggingface import HuggingFaceEmbeddings

except ImportError:

    from langchain_community.embeddings import HuggingFaceEmbeddings


from config import EMBEDDING_MODEL, EMBEDDING_DEVICE, NORMALIZE_EMBEDDINGS, ENTITY_ANALYSIS_MAX_CHARS, SECTION_COMPARISON_MAX_CHARS


# Core Logic

from core.pdf_processor import extract_pdf_text_with_sections, sections_from_text

from core.audit_engine import (

    RiskItem,

    extract_key_entities,

    semantic_section_comparison,

    compare_entities,

)


# --- TAB 2: VECTOR COMPARISON (The Apple Hunt) ---


def render_comparison_tab(doc_paths: Dict):

    """

    Render the UI for Tab 2: Vector-based comparison.

    detects 'Missing Content' by comparing vector similarity.

    """

    st.subheader("🔍 Vector-Based Document Comparison")

    

    # 1. Sensitivity Control (The "Apple Hunt" Tool)

    col1, col2 = st.columns([2, 1])

    with col1:

        st.info("Compare Document A (Original) vs. Document B (New) to find removed or altered sections.")

    with col2:

        threshold = st.slider(

            "Sensitivity Threshold", 

            min_value=0.0, max_value=1.0, value=0.78, step=0.01,

            help="Higher (>0.8) = Stricter. Flags text as 'Removed' if no high-similarity match is found."

        )


    # 2. Run Button

    if st.button("🚀 Run Vector Comparison", type="primary"):

        p1_index = doc_paths.get("doc1_index")

        p2_index = doc_paths.get("doc2_index")

        

        if not p1_index or not p2_index:

            st.error("❌ Vector indices not found in Vault.")

            return


        with st.spinner("Analyzing vector distance..."):

            results = compare_vectors(p1_index, p2_index, threshold)

        

        # 3. Display Results

        display_vector_results(results)



def compare_vectors(index_path_a: str, index_path_b: str, threshold: float) -> List[Dict]:

    """

    Load FAISS indices and compare Chunk A -> Index B.

    If best_score < threshold, mark as REMOVED.

    """

    results = []

    

    # Load Embeddings & Indices

    embeddings = HuggingFaceEmbeddings(

        model_name=EMBEDDING_MODEL,

        model_kwargs={"device": EMBEDDING_DEVICE},

        encode_kwargs={"normalize_embeddings": NORMALIZE_EMBEDDINGS},

    )

    

    try:

        # Allow dangerous deserialization because we trust our own local vault files

        faiss_a = FAISS.load_local(index_path_a, embeddings, allow_dangerous_deserialization=True)

        faiss_b = FAISS.load_local(index_path_b, embeddings, allow_dangerous_deserialization=True)

    except Exception as e:

        st.error(f"Error loading vector stores: {e}")

        return []


    # Iterate through all chunks in Doc A (Reference)

    # Note: FAISS doesn't expose all docs easily, so we use the docstore.

    # This relies on the fact that we created the index with metadatas.

    docstore_a = faiss_a.docstore._dict

    

    for doc_id, doc in docstore_a.items():

        content_a = doc.page_content

        # Extract just the "Content:" part if we used Contextual RAG formatting

        if "Content: " in content_a:

            clean_content_a = content_a.split("Content: ")[1]

        else:

            clean_content_a = content_a


        # Search in Doc B

        # similarity_search_with_score returns L2 distance (lower is better) for Euclidean

        # But we normalized embeddings, so it's inner product (higher is better) OR cosine distance.

        # FAISS default behavior depends on the index type. 

        # Assuming our standard setup, score is usually L2 distance (0=identical, >1=different).

        # We need to convert distance to similarity or just use a distance threshold.

        # Let's use specific threshold logic for "Missing".

        

        matches = faiss_b.similarity_search_with_score(clean_content_a, k=1)

        

        if matches:

            best_doc, best_score = matches[0]

            # FAISS L2 Distance: 0.0 is exact match. 

            # Threshold Input (0.0 - 1.0) is "Similarity". 

            # We need to invert or map.

            # Let's assume user wants Similarity. 

            # Approx: Similarity = 1 / (1 + distance) or just treat threshold as distance limit.

            # Let's use a simpler logic: Distance > (1 - threshold) * 2  => Missing

            # For this demo, let's treat the slider as a "Strictness" meter.

            # Strictness 0.8 => Max Distance allowed 0.2

            

            max_distance = (1.0 - threshold) * 1.5 # Heuristic tuning

            

            if best_score > max_distance:

                results.append({

                    "status": "REMOVED",

                    "text": clean_content_a[:200] + "...",

                    "score": best_score,

                    "match": best_doc.page_content[:100] + "..."

                })

            else:

                # It exists. We can ignore or log as "Unchanged"

                pass

        else:

            results.append({"status": "MISSING", "text": clean_content_a, "score": -1})

            

    return results



def display_vector_results(results: List[Dict]):

    """Render the results of the vector comparison."""

    if not results:

        st.success("✅ Documents appear structurally identical (based on vector analysis).")

        return

        

    st.warning(f"⚠️ Found {len(results)} potential missing sections.")

    

    for item in results:

        with st.expander(f"🔴 Missing/Changed: {item['text'][:50]}...", expanded=True):

            st.markdown("**Original Text (Doc A):**")

            st.error(item['text'])

            st.caption(f"Best Match in Doc B (Distance: {item['score']:.4f}):")

            st.info(item.get('match', 'No match found'))



# --- TAB 3: SEMANTIC AUDIT (Legacy V6 Compatible) ---


def run_semantic_audit(

    source_pdf_path: str,

    target_pdf_path: str,

    api_provider: str,

    api_key: str,

    model: str,

    progress_callback=None,

    audit_mode: str = "Error Detection",

) -> Dict:

    """

    Run full semantic audit comparing source vs target documents.

    V6.5: Now accepts vault paths (ending in .txt) seamlessly.

    """

    try:

        # Step 1: Extract source

        if progress_callback:

            progress_callback(10, "Extracting source document...")


        source_text, source_sections = _load_document(source_pdf_path)


        if progress_callback:

            progress_callback(20, "Extracting target document...")


        target_text, target_sections = _load_document(target_pdf_path)


        if not source_text or not target_text:

            return {"success": False, "error": "Could not extract text from documents"}


        # Step 2: Extract entities

        if progress_callback:

            progress_callback(30, "Extracting entities from source...")

        source_entities = extract_key_entities(source_text, api_provider, api_key, model)


        if progress_callback:

            progress_callback(40, "Extracting entities from target...")

        target_entities = extract_key_entities(target_text, api_provider, api_key, model)


        # Step 3: Section-by-section semantic comparison

        if progress_callback:

            progress_callback(50, f"Comparing {len(source_sections)} sections semantically...")


        all_risk_items = []

        for idx, source_section_data in enumerate(source_sections):

            if progress_callback:

                progress = 50 + int((idx / len(source_sections)) * 35)

                progress_callback(progress, f"Auditing Section {idx + 1}/{len(source_sections)}...")


            source_content = source_section_data["content"]

            if idx < len(target_sections):

                target_content = target_sections[idx]["content"]

            else:

                target_content = target_sections[-1]["content"] if target_sections else ""


            risks = semantic_section_comparison(

                source_content, target_content,

                source_entities, target_entities,

                api_provider, api_key, model,

                audit_mode=audit_mode,

            )

            all_risk_items.extend(risks)


        # Step 4: Entity-level comparison

        if progress_callback:

            progress_callback(85, "Cross-checking entities...")


        entity_risks = compare_entities(source_entities, target_entities)

        all_risk_items.extend(entity_risks)


        if progress_callback:

            progress_callback(100, "Audit complete!")


        # Estimate token usage (chars / 4 heuristic):
        # - 2 entity-extraction calls (source + target, capped at ENTITY_ANALYSIS_MAX_CHARS each)
        # - N section-comparison calls (capped at SECTION_COMPARISON_MAX_CHARS × 2 each)
        _n = len(source_sections)
        _entity_in  = min(len(source_text), ENTITY_ANALYSIS_MAX_CHARS) + min(len(target_text), ENTITY_ANALYSIS_MAX_CHARS)
        _section_in = _n * SECTION_COMPARISON_MAX_CHARS * 2
        est_input_tokens  = (_entity_in + _section_in) // 4
        est_output_tokens = max(
            len(str([r.to_dict() for r in all_risk_items])) // 4,
            (_n + 2) * 50,   # minimum: ~50 output tokens per call
        )

        return {

            "success": True,

            "source_entities": source_entities,

            "target_entities": target_entities,

            "risk_items": all_risk_items,

            "input_tokens":  est_input_tokens,

            "output_tokens": est_output_tokens,

            "summary": {

                "total_risks": len(all_risk_items),

                "critical_count": len([r for r in all_risk_items if r.risk_level == "CRITICAL"]),

                "warning_count": len([r for r in all_risk_items if r.risk_level == "WARNING"]),

                "source_doc_size": len(source_text),

                "target_doc_size": len(target_text),

                "source_sections": len(source_sections),

                "target_sections": len(target_sections),

            },

        }


    except Exception as e:

        return {"success": False, "error": str(e)}



def _load_document(path: str):

    """Load a document from .txt or .pdf, returning (full_text, sections_list)."""

    if path.endswith(".txt"):

        with open(path, "r", encoding="utf-8") as f:

            text = f.read()

        sections = sections_from_text(text)

        return text, sections

    else:

        with open(path, "rb") as f:

            return extract_pdf_text_with_sections(f)



def display_audit_results(results: Dict):

    """Display semantic audit results in Streamlit UI."""

    if not results.get("success"):

        st.error(f"Audit failed: {results.get('error')}")

        return


    summary = results["summary"]


    col1, col2, col3, col4 = st.columns(4)

    with col1:

        st.metric("Total Risk Items", summary["total_risks"],

                   delta=f"{summary['critical_count']} critical")

    with col2:

        st.metric("Critical Issues", summary["critical_count"], delta_color="inverse")

    with col3:

        st.metric("Warnings", summary["warning_count"])

    with col4:

        st.metric("Source Pages", summary["source_sections"])


    st.markdown("---")


    risk_items = results["risk_items"]

    if not risk_items:

        st.success("No semantic errors detected!")

        return


    critical_risks = [r for r in risk_items if r.risk_level == "CRITICAL"]

    warning_risks = [r for r in risk_items if r.risk_level == "WARNING"]


    if critical_risks:

        st.subheader("CRITICAL Issues (Must Fix)")

        for idx, risk in enumerate(critical_risks):

            with st.expander(

                f"[{risk.category}] {risk.error_description[:60]}...",

                expanded=(idx == 0),

            ):

                col1, col2 = st.columns(2)

                with col1:

                    st.markdown("**Source (Correct):**")

                    st.code(risk.source_text, language="text")

                with col2:

                    st.markdown("**Target (Error):**")

                    st.code(risk.target_text, language="text")

                st.markdown("**Issue:**")

                st.write(risk.error_description)

                st.markdown("**Correction Needed:**")

                st.success(risk.correction_needed)

                st.markdown(f"**Confidence:** {risk.confidence}")


    if warning_risks:

        st.subheader("Warnings (Review)")

        for idx, risk in enumerate(warning_risks):

            with st.expander(

                f"[{risk.category}] {risk.error_description[:60]}...",

                expanded=False,

            ):

                col1, col2 = st.columns(2)

                with col1:

                    st.markdown("**Source:**")

                    st.code(risk.source_text, language="text")

                with col2:

                    st.markdown("**Target:**")

                    st.code(risk.target_text, language="text")

                st.markdown("**Issue:**")

                st.write(risk.error_description)

                st.markdown(f"**Confidence:** {risk.confidence}")

    

    # Export

    st.markdown("---")

    if st.button("Export Audit Report as JSON"):

        audit_report = {

            "timestamp": datetime.now().isoformat(),

            "summary": summary,

            "risk_items": [r.to_dict() for r in risk_items],

        }

        st.json(audit_report)

        json_str = json.dumps(audit_report, indent=2, ensure_ascii=False)

        st.download_button(

            label="Download Report",

            data=json_str,

            file_name=f"audit_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json",

            mime="application/json",

        )