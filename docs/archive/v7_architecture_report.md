# V7: Page-Aware Visual Audit — Architecture Report

**Author:** Claude (Lead Developer)
**Date:** 2026-02-18
**Status:** Proposal — Awaiting Review

---

## 1. Executive Summary

V6.5 gives us text-based RAG with vault persistence. V7 adds two missing capabilities:

1. **Page Provenance** — Every text chunk knows which PDF page(s) it came from.
2. **Visual Evidence** — PDF pages are rendered as PNG thumbnails and displayed alongside text in a side-by-side "Card View" UI.

The surgery touches 3 layers: extraction (pymupdf), storage (vault images), and presentation (Streamlit columns). The core RAG pipeline (embeddings, FAISS, LLM calls) remains unchanged.

---

## 2. Library Choice: PyMuPDF (fitz)

### Recommendation: Replace PyPDF2 with PyMuPDF

| Capability | PyPDF2 (current) | PyMuPDF (proposed) |
|---|---|---|
| Text extraction | Basic (misses some layouts) | Superior (preserves reading order, tables) |
| Page rendering to image | Not supported | Native: `page.get_pixmap()` returns PNG |
| Page count / metadata | Yes | Yes |
| Speed (50-page PDF) | ~2s | ~0.5s |
| License | BSD | AGPL-3.0 (free for internal/non-distributed use) |
| Install | `pip install PyPDF2` | `pip install PyMuPDF` |

### Why not keep PyPDF2 + add a separate image library?

Adding `pdf2image` (Poppler) or `Pillow` would require a system-level dependency (Poppler binaries on Windows). PyMuPDF is pure-pip, handles both text AND image rendering in one library, and extracts text more accurately for financial documents with columns/tables.

### License Note

PyMuPDF is AGPL-3.0. For our internal enterprise audit tool (not distributed as a product), this is fine. If we ever distribute the app as a SaaS product, we'd need to evaluate a commercial license or isolate the pymupdf calls behind an API boundary.

### Migration Risk: LOW

- `extract_pdf_text()` and `extract_pdf_text_with_sections()` in `core/pdf_processor.py` are the ONLY two places PyPDF2 is used.
- Both functions have identical signatures and return types. We swap the internals, not the interface.
- PyPDF2 stays in `requirements.txt` temporarily as a fallback import (try pymupdf, except use PyPDF2).

---

## 3. Data Structure Changes

### 3.1 Vault Directory Layout (After V7)

```
vault/projects/{uuid}/
    doc1/
        raw_text.txt          # (existing) Full extracted text
        summary.txt           # (existing) LLM-generated summary
        faiss_index/          # (existing) FAISS vector store
        pages/                # (NEW) Rendered page images
            page_001.png
            page_002.png
            ...
            page_050.png
        page_map.json         # (NEW) Chunk-to-page mapping
    doc2/
        ...same structure...
```

### 3.2 Image Storage Details

- **Format:** PNG (lossless, good for text documents)
- **Resolution:** 150 DPI (sufficient for thumbnails + zoom; ~1275x1650px for A4)
  - Thumbnails displayed at 300px width (CSS-scaled, no separate thumbnail file)
  - "Enlarged" view shows the full 150 DPI image in a Streamlit modal/expander
- **Naming:** `page_001.png` (zero-padded 3 digits, supports up to 999 pages)
- **Size estimate:** ~50-150KB per page at 150 DPI PNG = ~5-7MB for a 50-page document
- **When generated:** During the Upload flow (Step 1, before chunking)

### 3.3 Chunk-to-Page Mapping

This is the core architectural challenge. Here's how it works:

**Problem:** `intelligent_chunking()` uses `RecursiveCharacterTextSplitter` which splits by character count, not by page boundaries. A single chunk can span two pages, and a single page can produce multiple chunks.

**Solution: Two-phase approach**

**Phase A — Extraction (pdf_processor.py):**
The new `extract_pdf_text()` already inserts `[Page N]` markers. We preserve these markers through the pipeline.

**Phase B — Chunking (pdf_processor.py):**
After `intelligent_chunking()` produces chunks, we post-process each chunk to find which `[Page N]` markers it contains (or which marker appeared most recently before it). This gives us a `page_numbers: List[int]` for each chunk.

**New return type for `intelligent_chunking()`:**

```python
# Current: returns List[str]
# V7: returns List[dict]
[
    {
        "text": "Revenue increased by 15% compared to...",
        "page_numbers": [5],         # Single page
        "primary_page": 5,           # The "main" page for thumbnail display
    },
    {
        "text": "...continued from previous section. The board approved...",
        "page_numbers": [5, 6],      # Spans two pages
        "primary_page": 5,           # First page = primary
    },
]
```

**Phase C — FAISS Metadata (document_upload_rag.py):**
The `metadatas` list in `create_rag_vector_store()` gains new fields:

```python
metadatas.append({
    "original_chunk": chunk["text"],
    "chunk_context": context,
    "pdf_summary": pdf_summary,
    "chunk_index": idx,
    "chunk_count": len(chunks),
    "page_numbers": chunk["page_numbers"],    # NEW
    "primary_page": chunk["primary_page"],    # NEW
})
```

### 3.4 page_map.json (Reverse Index)

Saved alongside the FAISS index for quick lookups without loading the full vector store:

```json
{
    "total_pages": 50,
    "chunks_by_page": {
        "1": [0, 1],
        "2": [1, 2, 3],
        "5": [10, 11, 12]
    },
    "pages_by_chunk": {
        "0": [1],
        "1": [1, 2],
        "10": [5]
    }
}
```

This enables the UI to answer: "User clicked page 5 thumbnail — show me all chunks from that page" and vice versa.

---

## 4. Processing Workflow Changes

### Current Upload Flow (V6.5)

```
PDF File
  -> extract_pdf_text()          [PyPDF2, returns string with [Page N] markers]
  -> intelligent_chunking()      [returns List[str], PAGE INFO LOST HERE]
  -> generate_pdf_summary()      [LLM call]
  -> generate_chunk_contexts()   [batched LLM calls]
  -> FAISS.from_texts()          [embeds chunks, no page metadata]
  -> save to vault/
```

### Proposed Upload Flow (V7)

```
PDF File (kept in memory as bytes)
  |
  |--[Step 1: Render Pages]-----> page_001.png, page_002.png, ...
  |                                Saved to vault/{uuid}/doc1/pages/
  |
  |--[Step 2: Extract Text]-----> Full text with [Page N] markers
  |                                (PyMuPDF replaces PyPDF2)
  |
  |--[Step 3: Page-Aware Chunk]--> List[dict] with text + page_numbers
  |                                (intelligent_chunking_v7)
  |
  |--[Step 4: Summary]----------> LLM generates document summary
  |                                (unchanged)
  |
  |--[Step 5: Chunk Contexts]---> Batched LLM "cheat notes"
  |                                (unchanged)
  |
  |--[Step 6: Embed + Save]-----> FAISS index with page metadata
  |                                + page_map.json
  |                                + raw_text.txt, summary.txt
```

### Key Differences

| Step | V6.5 | V7 |
|------|------|-----|
| 1 | N/A | Render all pages to PNG (PyMuPDF) |
| 2 | PyPDF2 | PyMuPDF (better text quality) |
| 3 | `List[str]` chunks, no page info | `List[dict]` chunks with `page_numbers` |
| 6 | FAISS metadata has `chunk_index` only | FAISS metadata adds `page_numbers`, `primary_page` |
| 6 | No page_map | `page_map.json` saved for quick reverse lookup |

### Performance Impact

- **Step 1 (new):** ~2-5 seconds for 50 pages at 150 DPI. Runs once during upload. Negligible compared to the LLM calls in Steps 4-5 which take 30-60 seconds.
- **Disk usage:** +5-7MB per 50-page document. Acceptable for local vault.

---

## 5. Files Modified

| File | Change | Scope |
|------|--------|-------|
| `core/pdf_processor.py` | Replace PyPDF2 with PyMuPDF, add `render_pages()`, update `intelligent_chunking()` to return page metadata | **Major rewrite** |
| `document_upload_rag.py` | Call `render_pages()` during upload, pass page metadata to FAISS, save `page_map.json` | **Medium edit** |
| `document_comparison_rag.py` | Tab 2 UI rewrite for Card View with thumbnails | **Major rewrite** (UI only) |
| `core/project_manager.py` | `save_artifacts()` also saves page images dir | **Small edit** |
| `config.py` | Add `PAGE_IMAGE_DPI = 150`, `PAGE_IMAGE_FORMAT = "png"` | **Trivial** |
| `requirements.txt` | Add `PyMuPDF`, keep `PyPDF2` as fallback | **Trivial** |
| `app.py` | No changes (Tab 2 already delegates to `render_comparison_tab`) | **None** |

---

## 6. UI Design: The "Card View" (Tab 2)

### Layout Mockup (Streamlit Columns)

```
+-----------------------------------------------------------------------+
| Tab 2: Visual Comparison                                               |
|                                                                        |
| [Sensitivity Slider: 0.78] ==================O=====  [Run Comparison]  |
|                                                                        |
| +--- FINDING #1 (REMOVED) ----------------------------------------+  |
| |                                                                    | |
| |  +-- Document A (Original) --+    +-- Document B (New) ----------+ | |
| |  |                           |    |                              | | |
| |  |  [Page 5 Thumbnail]      |    |  [Page 5 Thumbnail]         | | |
| |  |  +-------------------+   |    |  +-------------------+      | | |
| |  |  |                   |   |    |  |                   |      | | |
| |  |  |   (click to zoom) |   |    |  |   (click to zoom) |      | | |
| |  |  +-------------------+   |    |  +-------------------+      | | |
| |  |                           |    |                              | | |
| |  |  "Revenue increased by   |    |  "Revenue increased by      | | |
| |  |   15% to $2.3M in FY24"  |    |   12% to $2.1M in FY24"    | | |
| |  |                           |    |                              | | |
| |  |  Score: 0.34 (REMOVED)   |    |  Best Match (Distance: 0.34)| | |
| |  +---------------------------+    +------------------------------+ | |
| +--------------------------------------------------------------------+ |
|                                                                        |
| +--- FINDING #2 (REMOVED) ----------------------------------------+  |
| |  ...same card layout...                                           | |
| +--------------------------------------------------------------------+ |
+------------------------------------------------------------------------+
```

### Streamlit Implementation Strategy

```python
# Pseudocode for the Card View
for finding in results:
    with st.expander(f"Finding: {finding['text'][:50]}...", expanded=True):
        col_a, col_b = st.columns(2)

        with col_a:
            st.markdown("**Document A (Original)**")
            page_num = finding["primary_page_a"]
            img_path = f"vault/projects/{uuid}/doc1/pages/page_{page_num:03d}.png"
            st.image(img_path, caption=f"Page {page_num}", width=300)
            st.error(finding["text_a"])  # Red background = removed

        with col_b:
            st.markdown("**Document B (New)**")
            page_num = finding["primary_page_b"]
            img_path = f"vault/projects/{uuid}/doc2/pages/page_{page_num:03d}.png"
            st.image(img_path, caption=f"Page {page_num}", width=300)
            st.info(finding["text_b"])   # Blue background = best match

        st.caption(f"Vector Distance: {finding['score']:.4f}")
```

### "Click to Enlarge" Behavior

Streamlit has no native lightbox. Two options:

- **Option A (Simple):** Use `st.expander("View Full Page")` with `st.image(width=None)` inside. The image renders at full 150 DPI resolution. Zero dependencies.
- **Option B (Fancy):** Use `streamlit-modal` or `streamlit-image-zoom` community component. Adds a dependency.

**Recommendation:** Option A. It works, it's native, and it ships faster.

### Matching Pages Between Documents

When a chunk from Doc A (page 5) is flagged as "REMOVED", we need to find the *corresponding* page in Doc B. Two strategies:

1. **Same-page assumption:** If Doc A chunk is from page 5, show Doc B page 5. Works when documents have the same structure (e.g., annual reports from consecutive years). This is the 80% case for our audit use case.

2. **Best-match page:** The FAISS similarity search already returns the best-matching chunk from Doc B, which has its own `primary_page` metadata. Use that. This handles structural changes (pages inserted/removed).

**Recommendation:** Use strategy 2 (best-match page from FAISS metadata). It's more accurate and we already have the data from the vector comparison.

---

## 7. Migration & Backward Compatibility

### Existing Projects (V6.5)

Projects created before V7 will NOT have `pages/` directories or `page_map.json`. The UI must handle this gracefully:

```python
pages_dir = os.path.join(doc_dir, "pages")
if os.path.isdir(pages_dir):
    # V7: Show thumbnail
    st.image(...)
else:
    # V6.5 fallback: Show text-only card (current behavior)
    st.info("Page thumbnails not available for this project.")
```

No need to re-process old projects. They continue to work in text-only mode.

### Re-processing Trigger

Add a button: "Regenerate Page Thumbnails" that runs ONLY the image rendering step on an existing project's original PDF. But this requires keeping the original PDF — which we currently DON'T store.

**Decision needed:** Should we start saving the original PDF bytes in the vault? Cost: ~1-5MB per PDF. Benefit: enables re-processing, re-chunking with different settings, and thumbnail generation for old projects.

**Recommendation:** Yes, save the original PDF as `vault/projects/{uuid}/doc1/original.pdf`. It's a small cost for significant future flexibility (re-chunking, re-embedding with different models, PDF download from UI).

---

## 8. Implementation Order (Proposed Phases)

### Phase 7A: Foundation (No UI changes)
1. Add `PyMuPDF` to requirements
2. Rewrite `core/pdf_processor.py` internals (PyPDF2 -> PyMuPDF)
3. Add `render_pages()` function
4. Update `intelligent_chunking()` to return page metadata
5. Verify: existing upload flow still works, text extraction quality same or better

### Phase 7B: Storage
6. Update `document_upload_rag.py` to call `render_pages()` and save images
7. Update FAISS metadata to include `page_numbers` / `primary_page`
8. Save `page_map.json` alongside FAISS index
9. (Optional) Save original PDF bytes to vault
10. Verify: new uploads create `pages/` directory with PNGs

### Phase 7C: UI
11. Rewrite `render_comparison_tab()` in `document_comparison_rag.py` for Card View
12. Wire up `st.image()` with vault page paths
13. Add "click to enlarge" via `st.expander`
14. Handle V6.5 backward compat (no thumbnails for old projects)
15. Verify: full end-to-end visual comparison works

### Estimated Effort
- Phase 7A: ~1 session (low risk, pure backend)
- Phase 7B: ~1 session (medium risk, storage format changes)
- Phase 7C: ~1 session (low risk, UI only, no backend changes)

---

## 9. Open Questions for Review

1. **DPI Setting:** 150 DPI is a reasonable default. Should we make it configurable per-project (e.g., 72 for drafts, 300 for high-fidelity audit)?

2. **Original PDF Storage:** Should we save `original.pdf` in the vault? (Recommended: yes, +1-5MB per doc, enables re-processing.)

3. **Page Matching Strategy:** Same-page-number vs. best-match-from-FAISS? (Recommended: best-match-from-FAISS.)

4. **Tab 3 (Semantic Audit):** Should Tab 3 also get thumbnails, or keep it text-only for now? (Recommended: text-only for V7, add thumbnails in V7.5 if needed.)

5. **Max Pages:** Should we set a limit (e.g., 200 pages) to prevent memory issues during image rendering? At 150 DPI, 200 pages = ~20-30MB of images.

---

## 10. Summary

V7 is a **medium-complexity upgrade** that adds significant user value (visual evidence) with manageable risk. The key architectural decisions are:

- **PyMuPDF** replaces PyPDF2 (better text + native image rendering)
- **Page metadata** flows through the entire pipeline: extraction -> chunking -> FAISS -> UI
- **Images stored as PNGs** in `vault/projects/{uuid}/doc{N}/pages/`
- **Backward compatible** with V6.5 projects (text-only fallback)
- **3-phase rollout** minimizes risk (foundation -> storage -> UI)

No changes to the LLM pipeline, embedding model, or LangGraph agent. The "brain" stays the same; we're upgrading its "eyes".
