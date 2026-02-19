# V8 Implementation Strategy Report
**Author:** Claude (Chief Software Architect)
**Date:** 2026-02-18
**Status:** Architecture Review — Awaiting Approval

---

## Executive Summary

V8 transforms the system from a "pair comparison tool" into a "client document library platform." This report analyzes the three proposed steps, identifies migration risks, recommends database choices, and evaluates the feasibility of generative editing for financial printers.

**Verdict:** Step 1 and Step 1.5 are achievable in ~2 implementation sessions. Step 2 requires a hard constraint decision (Word-in/Word-out) before any code is written.

---

## 1. Data Migration Strategy (Step 1: Document Library)

### Current State

```
vault/projects/
  ├── {12-char-hex}/           # V6 pair projects
  │   ├── doc1/
  │   │   ├── raw_text.txt
  │   │   ├── summary.txt
  │   │   └── faiss_index/
  │   └── doc2/
  │       └── (same structure)
  └── v7_{10-char-hex}/        # V7 visual projects
      ├── v7_doc_a/
      │   ├── raw_text.txt
      │   ├── page_texts.json
      │   ├── page_map.json
      │   ├── chunks.json
      │   ├── pages/           # PNG images
      │   └── originals/source.pdf
      └── v7_doc_b/
          └── (same structure)
```

The `projects` table stores pair metadata: `doc1_hash`, `doc2_hash`, `doc1_filename`, `doc2_filename`.

### Proposed V8 Structure

```
vault/
  ├── clients/{client_id}/
  │   └── library/
  │       ├── {file_hash_short}/
  │       │   ├── original.pdf
  │       │   ├── raw_text.txt
  │       │   ├── page_texts.json
  │       │   ├── page_map.json
  │       │   ├── chunks.json
  │       │   ├── faiss_index/
  │       │   ├── summary.txt
  │       │   └── pages/
  │       └── {another_file}/
  │           └── ...
  ├── comparisons/{comparison_id}/
  │   └── audit_results.json   # Results of A-vs-B comparisons
  └── usage_logs.db            # Step 1.5
```

### The Key Insight: Files Become First-Class Citizens

Currently, a file only exists as part of a pair. In V8, each file is independently ingested into the library. A "comparison" becomes a lightweight record pointing at two library entries.

### New Database Schema

```sql
-- Replaces `projects` table
CREATE TABLE documents (
    id              TEXT PRIMARY KEY,       -- SHA-256 hash (first 16 chars)
    client_id       TEXT NOT NULL,
    original_name   TEXT NOT NULL,          -- User-visible name (editable)
    file_hash       TEXT NOT NULL UNIQUE,   -- Full SHA-256 (dedup key)
    file_size       INTEGER,
    page_count      INTEGER,
    status          TEXT DEFAULT 'processing',  -- processing | ready | error
    disk_path       TEXT NOT NULL,
    created_at      TEXT DEFAULT (datetime('now')),
    updated_at      TEXT DEFAULT (datetime('now'))
);
CREATE INDEX idx_documents_client ON documents(client_id);
CREATE INDEX idx_documents_hash ON documents(file_hash);

-- Lightweight comparison records
CREATE TABLE comparisons (
    id              TEXT PRIMARY KEY,
    client_id       TEXT NOT NULL,
    doc_a_id        TEXT NOT NULL REFERENCES documents(id),
    doc_b_id        TEXT NOT NULL REFERENCES documents(id),
    comparison_type TEXT DEFAULT 'visual',   -- visual | vector | semantic
    created_at      TEXT DEFAULT (datetime('now')),
    results_path    TEXT                     -- Path to audit_results.json
);
```

### Migration Plan (Zero Data Loss)

**Phase A: Schema migration (non-destructive)**
1. Add the new `documents` and `comparisons` tables alongside the existing `projects` table.
2. Do NOT drop `projects` yet.

**Phase B: Data migration script**
```
For each row in `projects` where status='complete':
    1. Read doc1_hash, doc2_hash, disk_path
    2. For each doc (doc1, doc2):
        a. Check if file_hash already exists in `documents` → skip if so
        b. Copy artifacts from {disk_path}/doc{N}/ → vault/clients/{user_id}/library/{hash_short}/
        c. INSERT into `documents`
    3. INSERT into `comparisons` linking doc_a_id and doc_b_id
    4. Mark old project row as `status='migrated'`
```

**Phase C: V7 project migration**
V7 projects are trickier because they store the original PDF. This is actually better — we can extract the hash from `originals/source.pdf` and create proper library entries.

**Phase D: Code cutover**
- Update `ProjectManager` → `LibraryManager` (new class, old one stays for backward compat)
- Update Tab 1: Replace upload with "Add to Library" + "Select from Library"
- Update Tabs 2, 3, 5: Replace upload widgets with library dropdowns
- Only after all tabs work: drop the old `projects` table

**Risk Assessment:**
| Risk | Severity | Mitigation |
|------|----------|------------|
| Migration script crashes mid-way | Medium | Run inside a transaction; keep `projects` table intact until verified |
| V7 projects have no DB row (they bypass `projects` table) | Low | Scan `vault/projects/v7_*` directories directly |
| FAISS indices need re-embedding if moved | **None** | FAISS `index.faiss` + `index.pkl` are portable files — path-independent |
| Existing session state keys break | Low | Library mode uses new `lib_*` state keys; old `v7_*` keys still work |

---

## 2. Database Choice for Cost Ledger (Step 1.5)

### Option A: JSON File (`usage_logs.json`)

**Pros:** Zero dependencies, human-readable, trivial to implement.
**Cons:** No indexing, no aggregation queries, file locking issues with concurrent writes, O(n) for any query, file grows unbounded.

### Option B: SQLite (`usage_logs.db`)

**Pros:** ACID transactions, indexed queries, built-in aggregation (`SUM`, `GROUP BY`), already a dependency (vault.db uses it), handles thousands of rows trivially.
**Cons:** Slightly more setup (schema + CRUD methods).

### Recommendation: SQLite (Strong)

This is not a close call. The roadmap explicitly mentions "Cost by Model", "Cost by Project", "Daily Cost" — these are SQL aggregation queries. JSON would require loading the entire file into memory and filtering in Python for every dashboard render.

We already have `VaultDatabase` with connection management. Adding a `usage_log` table is ~30 lines.

### Proposed Schema

```sql
CREATE TABLE usage_log (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp       TEXT DEFAULT (datetime('now')),
    client_id       TEXT,
    document_id     TEXT,           -- FK to documents.id (nullable for general queries)
    operation       TEXT NOT NULL,  -- 'ocr', 'mini_audit', 'page_chat', 'semantic_audit', 'embedding'
    model_provider  TEXT NOT NULL,  -- 'alibaba_qwen', 'openai', 'anthropic', etc.
    model_name      TEXT NOT NULL,  -- 'qwen-max', 'gpt-4', etc.
    input_tokens    INTEGER DEFAULT 0,
    output_tokens   INTEGER DEFAULT 0,
    estimated_cost  REAL DEFAULT 0.0,  -- USD, calculated from token pricing table
    session_id      TEXT               -- Groups calls within one browser session
);
CREATE INDEX idx_usage_timestamp ON usage_log(timestamp);
CREATE INDEX idx_usage_client ON usage_log(client_id);
CREATE INDEX idx_usage_model ON usage_log(model_provider, model_name);
```

### Cost Estimation Logic

Rather than hardcoding prices, maintain a simple pricing dict in `config.py`:

```python
TOKEN_PRICING = {
    # (provider, model): (input_price_per_1k, output_price_per_1k) in USD
    ("alibaba_qwen", "qwen-max"):      (0.016, 0.064),
    ("alibaba_qwen", "qwen3-max"):     (0.016, 0.064),
    ("openai", "gpt-4"):               (0.03, 0.06),
    ("anthropic", "claude-3-5-sonnet"): (0.003, 0.015),
    # ... fallback
    ("_default", "_default"):           (0.01, 0.03),
}
```

### Integration Point

Replace the current `_track_tokens()` in `visual_audit_v7.py` (which only updates a session counter) with a call to `UsageLedger.log()` that:
1. Writes to SQLite (persistent)
2. Also increments `st.session_state.v7_token_usage` (for the live badge)

This is a **drop-in replacement** — the session counter still works, but now it's also persisted.

---

## 3. Step 2 Feasibility: Generative Editing & XBRL

### 3a. PDF-to-Word Reconstruction via AI

**The Question:** Can we reliably convert a PDF back to an editable Word document using AI?

**Short Answer: No. Not for financial documents.**

**Why:**
1. **Layout fidelity** — Financial documents have complex multi-column layouts, nested tables, footnotes, headers/footers, and precise formatting. AI models generate *text*, not *layout geometry*.
2. **Table integrity** — A financial statement table with merged cells, currency alignment, and subtotals cannot be reconstructed from OCR text alone. The spatial relationships are lost.
3. **Regulatory precision** — Financial printers need pixel-perfect output. An AI that occasionally moves a decimal point or drops a footnote is a liability, not a tool.
4. **PDF is a "dead end" format** — PDF is a *rendering* format, not an *authoring* format. Going backward (PDF → Word) is fundamentally lossy. Tools like `pdf2docx` can approximate layout, but the output always requires manual cleanup.

**What works today:**
- `pdf2docx` + `python-docx`: ~70-80% layout fidelity for simple documents. Tables often break.
- Adobe Acrobat Export: ~85% fidelity, best commercial option. Still needs human review.
- AI-assisted: Claude/GPT can regenerate *content* in Word format, but cannot preserve *layout*.

### Recommended Architecture: Word-In → AI-Edit → Word-Out

```
                    ┌─────────────┐
    .docx input ──▶│  Parse DOCX  │──▶ Structured sections (headings, tables, paragraphs)
                    └──────┬──────┘
                           │
                           ▼
                    ┌─────────────┐
                    │   AI Edit    │──▶ LLM modifies text/numbers within the structure
                    └──────┬──────┘
                           │
                           ▼
                    ┌─────────────┐
    .docx output ◀──│ Rebuild DOCX │──▶ Same template, updated content
                    └─────────────┘
```

**Key constraint:** The user MUST provide the Word source file. We preserve the Word template (styles, headers, page breaks) and only modify the text content. This is achievable with `python-docx`.

**This means the workflow is:**
1. User uploads `2024_Annual_Report.docx` (the Word source)
2. AI identifies sections, proposes edits (e.g., "Update Q3 revenue from $12M to $14M")
3. User approves edits
4. System writes changes back to `.docx` preserving all formatting
5. User downloads the updated `.docx`

This is **dramatically** more reliable than PDF-to-Word conversion.

### 3b. XBRL/JSON Extraction

**Feasibility: High, but requires a two-stage pipeline.**

**Stage 1: Table Detection (Vision Model)**
- Use `qwen-vl-max` to identify tables in page images
- Output: Bounding boxes + table structure (rows/cols)

**Stage 2: Structured Extraction (Text Model)**
- Feed detected table text to `qwen-max` with a Pydantic schema
- Output: Validated JSON/Python objects

**Example Pydantic schema for financial line items:**
```python
class FinancialLineItem(BaseModel):
    label: str           # e.g., "Total Revenue"
    current_value: float # e.g., 14200000
    prior_value: float   # e.g., 12800000
    unit: str            # e.g., "USD thousands"
    page: int

class FinancialTable(BaseModel):
    title: str
    period: str          # e.g., "FY2024"
    items: list[FinancialLineItem]
```

**XBRL mapping** is a separate concern — it requires mapping each `FinancialLineItem.label` to an XBRL taxonomy tag (e.g., `us-gaap:Revenues`). This is a lookup/classification problem that LLMs can assist with, but needs a reference taxonomy database.

**Recommendation:** Defer XBRL to V9. Focus V8 Step 2 on the Word-In/Word-Out pipeline, which has immediate customer value.

---

## 4. Implementation Roadmap

| Phase | Scope | Estimated Effort | Dependencies |
|-------|-------|-----------------|--------------|
| **V8.0** | Document Library (schema + migration + UI) | 2 sessions | None |
| **V8.1** | Cost Ledger (SQLite + dashboard) | 1 session | V8.0 (needs `documents` table) |
| **V8.2** | Word-In/Word-Out editing | 2-3 sessions | V8.0 (needs library for file management) |
| **V8.3** | XBRL extraction (future) | TBD | V8.2 (needs structured table output) |

### V8.0 Detailed Steps
1. Add `documents` + `comparisons` tables to `database.py`
2. Create `core/library_manager.py` (replaces `project_manager.py` role)
3. Write migration script: `scripts/migrate_v7_to_v8.py`
4. Create "Library" tab (or integrate into Tab 1)
5. Update Tabs 2, 3, 5 to select docs from library dropdowns
6. Deprecate (but don't delete) `project_manager.py`

### V8.1 Detailed Steps
1. Add `usage_log` table to `database.py`
2. Add `TOKEN_PRICING` dict to `config.py`
3. Create `core/usage_ledger.py` with `log()` and `query()` methods
4. Replace `_track_tokens()` across all tabs with `usage_ledger.log()`
5. Add "Cost Dashboard" section (collapsible) at top of Tab 1

---

## 5. Open Questions for PM

1. **Client ID source:** Is `client_id` always `"dev_admin"` for now, or do we need multi-tenant support in V8? This affects the vault directory structure.

2. **Library dedup scope:** If two clients upload the same PDF, should it be stored once (global dedup) or once per client (client-isolated)? Recommendation: client-isolated for simplicity and data separation.

3. **Word source requirement:** For Step 2, do your financial printer clients always have the `.docx` source? Or do they sometimes only have the PDF? This is the single most important constraint for the editing pipeline.

4. **Cost dashboard audience:** Is the cost dashboard for internal use (dev team monitoring spend) or client-facing (billing)? This affects precision requirements and UI polish level.

---

*End of Report. Awaiting PM review and decisions on open questions before proceeding to implementation.*
