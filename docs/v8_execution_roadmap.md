# V8 Technical Execution Roadmap
**Author:** Claude (CTO / Lead Architect)
**Date:** 2026-02-18
**Scope:** Phases 8A, 8B, 8C — From Comparison Tool to Financial Data Platform

---

## 0. The Big Picture (One Diagram)

```
 CURRENT STATE (V7)                        FUTURE STATE (V8)
 ─────────────────                         ─────────────────

 ┌─────────────┐                           ┌──────────────────────────┐
 │  Upload A+B  │──▶ Pair Processing       │   Document Library       │
 │  (per session)│   (locked together)      │   (per client, forever)  │
 └──────┬──────┘                           └────────┬─────────────────┘
        │                                           │
        ▼                                    ┌──────┴──────┐
 ┌─────────────┐                             ▼             ▼
 │  Compare A↔B │                     ┌───────────┐  ┌───────────┐
 │  (hardcoded) │                     │ Compare    │  │ Extract   │
 └─────────────┘                      │ Any A ↔ B  │  │ Tables    │
                                      │ (dynamic)  │  │ → JSON    │
                                      └───────────┘  └───────────┘
                                             │             │
                                             └──────┬──────┘
                                                    ▼
                                             ┌───────────┐
                                             │ Cost Meter │
                                             │ (per call) │
                                             └───────────┘
```

The transformation is from **session-based pair processing** to **persistent single-file library with composable operations**.

---

## 1. Architectural Question #1: Future-Proof `documents` Schema

### The Problem

If we design `documents` only for text/comparison in Phase 8A, we'll need destructive migrations when Phase 8C adds structured extraction. We need to design once.

### Solution: "Capabilities" Column Pattern

Instead of adding columns for every future feature (`xbrl_path`, `tables_extracted`, `formulas_json`...), we use a **capabilities + artifacts directory** pattern:

```sql
CREATE TABLE documents (
    -- Identity
    id              TEXT PRIMARY KEY,          -- First 16 chars of SHA-256
    client_id       TEXT NOT NULL,
    file_hash       TEXT NOT NULL,             -- Full SHA-256 (dedup)

    -- Metadata (user-facing)
    display_name    TEXT NOT NULL,             -- Editable label ("2024 Q4 Annual Report")
    original_name   TEXT NOT NULL,             -- Original upload filename
    file_size       INTEGER,
    page_count      INTEGER,
    doc_type        TEXT DEFAULT 'unknown',    -- 'annual_report', 'interim', 'prospectus', 'other'

    -- Processing status (bitmask-like via JSON)
    capabilities    TEXT DEFAULT '{}',         -- JSON: tracks what has been processed
    -- Example: {"text": true, "embeddings": true, "pages_rendered": 42,
    --           "tables_extracted": 5, "xbrl_tagged": false}

    -- Storage
    disk_path       TEXT NOT NULL,             -- vault/clients/{id}/library/{hash_short}/
    status          TEXT DEFAULT 'uploading',  -- uploading | processing | ready | error

    -- Timestamps
    created_at      TEXT DEFAULT (datetime('now')),
    updated_at      TEXT DEFAULT (datetime('now'))
);

CREATE UNIQUE INDEX idx_documents_client_hash ON documents(client_id, file_hash);
CREATE INDEX idx_documents_client ON documents(client_id);
```

### Why `capabilities` as JSON?

Each document can have a different set of processed artifacts depending on what the user has done with it:

| Document | Text | Embeddings | Page Images | Tables Extracted | XBRL Tagged |
|----------|------|------------|-------------|-----------------|-------------|
| 2024_Q4.pdf | yes | yes | 42/42 | 5 tables | yes |
| Draft_v2.pdf | yes | yes | 10/120 | 0 | no |
| Prospectus.pdf | yes | no | 0 | 0 | no |

A flat `capabilities` JSON lets Phase 8C add `"tables_extracted": 5` without any schema migration. The UI reads this to show badges ("Extracted", "XBRL Ready", etc.).

### Artifact Directory Layout (Final)

```
vault/clients/{client_id}/library/{doc_id}/
    ├── original.pdf                    # Phase 8A: immutable source
    ├── raw_text.txt                    # Phase 8A: full extracted text
    ├── summary.txt                     # Phase 8A: LLM summary
    ├── page_texts.json                 # Phase 8A: {page_num: text}
    ├── page_map.json                   # Phase 8A: chunk-to-page mapping
    ├── chunks.json                     # Phase 8A: chunked text with page provenance
    ├── faiss_index/                    # Phase 8A: vector embeddings
    │   ├── index.faiss
    │   └── index.pkl
    ├── pages/                          # Phase 8A: rendered PNG images
    │   ├── page_001.png
    │   └── ...
    ├── tables/                         # Phase 8C: extracted tables
    │   ├── page_003_table_1.json       # Structured extraction result
    │   ├── page_003_table_1.png        # Cropped table image (evidence)
    │   └── ...
    └── xbrl/                           # Phase 8C: XBRL mappings
        └── tagged_items.json           # {line_item: ifrs_tag} mappings
```

**Key insight:** Every artifact is a file in a known subdirectory. The `capabilities` JSON in the DB tells the UI which subdirectories have content. No need to scan disk.

### The `comparisons` Table (Lightweight)

```sql
CREATE TABLE comparisons (
    id              TEXT PRIMARY KEY,
    client_id       TEXT NOT NULL,
    doc_a_id        TEXT NOT NULL,     -- FK → documents.id
    doc_b_id        TEXT NOT NULL,     -- FK → documents.id
    comparison_type TEXT NOT NULL,     -- 'vector' | 'semantic' | 'visual' | 'table_diff'
    status          TEXT DEFAULT 'pending',
    results_path    TEXT,              -- Path to comparison results JSON
    created_at      TEXT DEFAULT (datetime('now'))
);
```

Comparisons are now **ephemeral operations** between two library documents. They don't own the documents — they just reference them.

---

## 2. Architectural Question #2: The "Single File" Workflow

### Current Flow (V7)

```
Tab 1: Upload Doc A + Doc B → Process as Pair → Locked together
Tab 2: Compare (hardcoded to "the pair")
Tab 5: Visual Lab (re-upload Doc A + Doc B per session)
```

### New Flow (V8)

#### New Tab 0: Document Library (Home)

This replaces the current Tab 1 upload section. It becomes the command center.

```
┌──────────────────────────────────────────────────────────┐
│  📚 Document Library                    [+ Upload New]   │
│                                                          │
│  ┌─────────────────────────────────────────────────────┐ │
│  │ Name                  Pages  Status        Actions  │ │
│  │ ─────────────────────────────────────────────────── │ │
│  │ 2024_Q4_Annual.pdf     42    ✅ Ready     [🔍][📊] │ │
│  │ 2023_Q4_Annual.pdf     38    ✅ Ready     [🔍][📊] │ │
│  │ Draft_v2.pdf           120   ⏳ Text Only [🔍]     │ │
│  │ Prospectus.pdf          8    📤 Uploading  ---      │ │
│  └─────────────────────────────────────────────────────┘ │
│                                                          │
│  Actions: [🔍] = View/Preview  [📊] = Extract Tables   │
└──────────────────────────────────────────────────────────┘
```

**Upload flow:**
1. User clicks "+ Upload New" → file uploader appears
2. System: hash file → check DB for dedup → if new: extract text, build chunks, save to library
3. Document appears in table with status "Processing" → "Ready"
4. No pairing. No second file required. File exists independently.

#### Tab 2/3/5: Dynamic Document Selection

Replace the upload widgets with **library dropdowns**:

```
┌──────────────────────────────────────────────────────────┐
│  🔍 Vector Compare                                       │
│                                                          │
│  Document A (Original):  [▼ 2023_Q4_Annual.pdf     ]    │
│  Document B (New/Modified): [▼ 2024_Q4_Annual.pdf  ]    │
│                                                          │
│  [🚀 Run Comparison]                                     │
│                                                          │
│  (Results appear below...)                               │
└──────────────────────────────────────────────────────────┘
```

**How the dropdown works:**
1. Query: `SELECT id, display_name, page_count FROM documents WHERE client_id = ? AND status = 'ready'`
2. Render as `st.selectbox` with display format: `"2024_Q4_Annual.pdf (42 pages)"`
3. On selection change: load the document's `faiss_index` and `raw_text.txt` from its library path
4. Comparison results saved to `comparisons` table (not tied to either document's directory)

**What changes in each tab:**

| Tab | Current | V8 |
|-----|---------|-----|
| Tab 1 (Upload) | Upload A+B, process as pair | Becomes "Library" — upload single files, manage library |
| Tab 2 (Vector) | Reads from `doc_paths` in session state | Two dropdowns selecting from library. Loads FAISS on selection |
| Tab 3 (Semantic) | Reads from `doc_paths` | Same dropdown pattern. Reads `raw_text.txt` from library paths |
| Tab 4 (Ask Auditor) | Reads from `doc_paths["doc1_index"]` | Dropdown: "Which document?" Loads that document's FAISS |
| Tab 5 (Visual Lab) | Re-uploads PDFs per session | Two dropdowns. Rendered pages already in library. Instant |

**Critical benefit for Tab 5:** Currently Tab 5 requires re-uploading PDFs and re-rendering pages every session. With the library, pages are already rendered and stored. Loading a document for visual comparison becomes instant — no processing, no rendering, just read from disk.

#### The `_resolve_doc` Helper

Every tab needs to go from "user selected a document" to "I have paths to all artifacts." This is a single function:

```python
# Conceptual — not code yet
def resolve_doc(doc_id: str) -> dict:
    """Given a document ID, return all artifact paths."""
    doc = db.get_document(doc_id)
    base = doc["disk_path"]
    return {
        "text":       os.path.join(base, "raw_text.txt"),
        "summary":    os.path.join(base, "summary.txt"),
        "index":      os.path.join(base, "faiss_index"),
        "page_texts": os.path.join(base, "page_texts.json"),
        "pages_dir":  os.path.join(base, "pages"),
        "tables_dir": os.path.join(base, "tables"),       # 8C
        "capabilities": json.loads(doc["capabilities"]),
    }
```

This replaces the current `st.session_state.doc_paths` dict. Instead of paths flowing from upload → session state → tabs, paths are resolved on-demand from the library.

---

## 3. Architectural Question #3: XBRL Extraction Pipeline

### The Challenge

Financial tables in PDFs are the hardest document structure to extract:
- Merged cells, spanning headers, subtotals with indentation hierarchy
- Currency symbols mixed with parenthetical negatives: `(1,234)` = -1234
- Footnote references embedded in cells: `Revenue¹`
- Cross-page table continuations

### Approach Comparison

| Approach | Strengths | Weaknesses | Verdict |
|----------|-----------|------------|---------|
| **Text-only parsing** (regex on raw_text) | Fast, no API cost | Loses column alignment, breaks on multi-column layouts | Reject |
| **Vision model on page image** | Preserves spatial layout, handles any format | Expensive per call, model may hallucinate numbers | Best for detection |
| **Hybrid: Vision detect + Text verify** | Vision finds tables, text extraction provides exact numbers | Two-step pipeline, more complex | **Recommended** |

### Recommended Pipeline: "See + Read + Tag"

```
Step 1: SEE (Vision Model — Qwen-VL-Max)
    Input:  Page PNG image (from library/pages/)
    Prompt: "Identify all financial tables on this page.
             Return bounding boxes and table type (P&L, Balance Sheet, Cash Flow, Notes)."
    Output: [{type: "balance_sheet", bbox: [x1,y1,x2,y2], rows: 12, cols: 4}]

Step 2: READ (Text Model — Qwen-Max)
    Input:  Cropped page text (from page_texts.json, filtered to bbox region)
            + The page image crop (for visual confirmation)
    Prompt: "Extract this financial table into structured JSON.
             Follow this schema exactly: {label, value, prior_value, unit, indent_level}"
    Output: Structured JSON with every line item

Step 3: TAG (Text Model — classification)
    Input:  The extracted JSON line items
    Prompt: "Map each line item to the closest IFRS/GAAP taxonomy tag.
             Reference: ifrs-full:Revenue, ifrs-full:CostOfSales, ..."
    Output: [{label: "Revenue", value: 1200000, tag: "ifrs-full:Revenue"}, ...]
```

### Why Three Steps Instead of One?

A single "extract everything" prompt fails because:
1. **Accuracy degrades** when you ask a model to do detection + extraction + classification simultaneously
2. **Verification is impossible** — if the output is wrong, you can't tell which step failed
3. **Cost control** — Step 1 (vision) is expensive. Steps 2-3 (text) are cheap. If Step 1 finds no tables on a page, Steps 2-3 are skipped entirely

### Data Model for Extracted Tables

```python
# Conceptual schema
class ExtractedLineItem:
    label: str              # "Total Revenue"
    value: float            # 1200000.0
    prior_value: float      # 1050000.0 (if YoY comparison available)
    unit: str               # "HKD thousands"
    indent_level: int       # 0=header, 1=category, 2=line item, 3=sub-item
    is_total: bool          # True for subtotal/total rows
    footnote_refs: list     # ["1", "2"] — footnote markers
    xbrl_tag: str           # "ifrs-full:Revenue" (from Step 3)
    confidence: float       # 0.0-1.0 — model confidence

class ExtractedTable:
    table_type: str         # "balance_sheet" | "income_statement" | "cash_flow" | "notes"
    page_number: int
    title: str              # "Consolidated Statement of Profit or Loss"
    period: str             # "For the year ended 31 December 2024"
    currency: str           # "HKD"
    scale: str              # "thousands" | "millions"
    items: list[ExtractedLineItem]
    source_bbox: dict       # {x1, y1, x2, y2} on the page image
    source_image: str       # Path to cropped table PNG (evidence)
```

### Where XBRL Fits

XBRL tagging is Step 3 — a classification problem. The model maps `"Revenue"` → `ifrs-full:Revenue`. This works well because:
- IFRS/GAAP taxonomies are well-defined (~5000 tags)
- Financial labels are fairly standardized ("Revenue", "Cost of Sales", "EBITDA")
- We can provide the taxonomy as context to the LLM

**What we do NOT need:** A full XBRL document generator. Financial printers don't need us to produce the XML filing. They need the **tagged data** so they can plug it into their existing XBRL software (Workiva, CoreFiling, etc.).

Our output is a JSON file with line items + tags. That's the deliverable.

---

## 4. Phase-by-Phase Execution Plan

### Phase 8A: The Foundation (3 sessions)

**Session 1: Database + LibraryManager**
1. Add `documents` and `comparisons` tables to `database.py` (alongside existing `projects`)
2. Create `core/library_manager.py`:
   - `upload_document(client_id, file_bytes, filename)` → hash, dedup, save, return doc_id
   - `get_document(doc_id)` → dict with all metadata + paths
   - `list_documents(client_id)` → for dropdown population
   - `rename_document(doc_id, new_name)`
   - `delete_document(doc_id)` → remove from disk + DB
   - `resolve_paths(doc_id)` → the artifact path resolver
3. Processing pipeline: extract text → generate chunks → build FAISS → save page_texts → update `capabilities`

**Session 2: Library Tab + Migration**
1. Rewrite Tab 1 as "Document Library" (table view + upload + manage)
2. Write `scripts/migrate_to_library.py` to convert V6/V7 projects
3. Test: upload a single PDF, verify it appears in library, verify all artifacts saved

**Session 3: Rewire Comparison Tabs**
1. Update Tabs 2, 3, 5 to use library dropdowns instead of uploads
2. Create shared `_render_doc_selector(client_id, label)` widget
3. Update Tab 4 (Ask Auditor) to select a single document from library
4. Deprecate `project_manager.py` (keep but don't use)

### Phase 8B: The Meter (1 session)

**Session 4: Cost Ledger**
1. Add `usage_log` table to `database.py`
2. Create `core/usage_ledger.py`:
   - `log_usage(client_id, doc_id, operation, model, input_tokens, output_tokens)`
   - `get_daily_summary(client_id, date_range)` → for dashboard
   - `get_model_breakdown(client_id)` → for "Cost by Model" view
   - `get_session_total(session_id)` → replaces current `v7_token_usage`
3. Add `TOKEN_PRICING` dict to `config.py`
4. Replace all `_track_tokens()` calls with `usage_ledger.log_usage()`
5. Add collapsible "Cost Dashboard" to Library tab

### Phase 8C: The Alpha Engine (3-4 sessions)

**Session 5: Vision Infrastructure**
1. Create `core/table_extractor.py`:
   - `detect_tables(page_image_path, provider, api_key, model)` → list of detected tables with bboxes
   - Uses Qwen-VL-Max or Gemini Vision via `build_llm()`
2. Add vision model routing to `registry.py` (the `qwen-vl-max` models are already registered)
3. Test on 3-4 sample financial pages

**Session 6: Structured Extraction**
1. `extract_table_data(page_text, bbox, provider, api_key, model)` → ExtractedTable JSON
2. Pydantic models for `ExtractedTable` and `ExtractedLineItem`
3. Validation: check numbers parse, check hierarchy makes sense
4. Save results to `library/{doc_id}/tables/page_NNN_table_N.json`
5. Update document `capabilities` with `"tables_extracted": count`

**Session 7: XBRL Tagging + Export**
1. `tag_line_items(extracted_table, taxonomy)` → adds XBRL tags
2. Bundle IFRS-lite taxonomy as a JSON reference file (~200 most common tags)
3. Export functions:
   - `export_to_excel(extracted_tables)` → `.xlsx` with openpyxl
   - `export_to_json(extracted_tables)` → clean JSON download
4. UI: "Extract Tables" button on library documents, results viewer in a new tab

**Session 8: Integration + Polish**
1. Table extraction results viewable in Tab 5 (Visual Lab) alongside page images
2. "Table Diff" mode: compare extracted tables between two documents (YoY)
3. Cost tracking for all vision + extraction calls
4. Error handling for pages with no tables, corrupted images, etc.

---

## 5. Risk Register

| # | Risk | Phase | Severity | Mitigation |
|---|------|-------|----------|------------|
| 1 | Vision model hallucinating numbers | 8C | **Critical** | Always verify vision output against text extraction. Display confidence scores. Human-in-the-loop approval before export. |
| 2 | FAISS indices break when moved | 8A | Low | They don't — FAISS files are path-independent. Verified in V6 migration. |
| 3 | Library dropdown slow with 100+ documents | 8A | Medium | SQL query with `LIMIT` + search/filter. Paginate if needed. |
| 4 | Vision API cost explosion | 8C | High | Only process pages user explicitly selects. Show cost estimate before running. Batch vision calls. |
| 5 | Multi-column table detection fails | 8C | Medium | Fall back to text-only extraction for simple tables. Flag complex layouts for human review. |
| 6 | Migration script corrupts V7 data | 8A | Medium | Non-destructive migration: copy (don't move), keep old `projects` table, verify before cleanup. |
| 7 | Session state incompatibility | 8A | Low | Library mode uses new `lib_*` prefix keys. Old `v7_*` keys still work for backward compat during transition. |

---

## 6. What Changes, What Stays

| Component | Status | Notes |
|-----------|--------|-------|
| `core/pdf_processor.py` | **Stays** | Still used for text extraction in library upload pipeline |
| `core/pdf_visual_processor.py` | **Stays** | Still used for page rendering in library upload pipeline |
| `core/project_manager.py` | **Deprecated** | Replaced by `library_manager.py`. Keep for migration backward compat |
| `core/agent_brain.py` | **Modified** | Reads FAISS path from library resolver instead of `doc_paths` |
| `core/auth/*` | **Stays** | No changes needed |
| `document_upload_rag.py` | **Absorbed** | Upload logic moves into `library_manager.py`. The contextual RAG pipeline (summary + chunks + embeddings) becomes a method on LibraryManager |
| `document_comparison_rag.py` | **Modified** | `render_comparison_tab()` gets library dropdowns instead of `doc_paths` param |
| `tabs/visual_audit_v7.py` | **Modified** | Upload section replaced with library dropdowns. Rendering/audit logic stays |
| `config.py` | **Extended** | Add `TOKEN_PRICING`, `VAULT_CLIENTS_DIR` |
| `database.py` | **Extended** | Add `documents`, `comparisons`, `usage_log` tables |

---

## 7. The "Killer Feature" Argument

The strategic value of this platform is not comparison (everyone can do that). The killer feature is **Phase 8C: turning PDF pixels into live structured data.**

A financial printer currently does this:
1. Receive PDF from client
2. Human reads every number, manually types into XBRL software
3. Human cross-references prior year manually
4. Takes 2-3 days per filing

With our platform:
1. Upload PDF to library
2. Click "Extract Tables" → structured JSON in 30 seconds
3. Click "Tag XBRL" → taxonomy mapping in 10 seconds
4. Export to Excel → human reviews and corrects
5. Takes 2-3 hours per filing (10x speedup)

Phase 8A and 8B are infrastructure. Phase 8C is the product.

---

*Awaiting PM approval on this roadmap. Key decision needed: confirm client_id strategy (single-tenant `dev_admin` for now, or multi-tenant from the start?).*
