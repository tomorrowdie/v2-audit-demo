# Phase 9 — Human-in-the-Loop (HITL) Editor: Build Spec
**Status:** Design approved. Ready to implement.
**Target file:** `tabs/data_extraction_tab.py`

---

## What Phase 9 Adds

After the AI extracts financial line items from a PDF page, the auditor can:
- **Correct** individual label/value cells inline
- **Add** missed rows / **delete** spurious extractions
- **Write** free-form auditor notes per page
- **Save** edits to the database (survives browser refresh)
- **Export** to `.txt` (Phase 9) or `.docx` (Phase 9.5)

---

## UI Layout (inside existing Phase D card)

```
┌──────────────────────┬──────────────────────────────────────────┐
│  col_img (40%)       │  col_editor (60%)                        │
│                      │  ┌─ AI Output (read-only) ─────────────┐ │
│  [Page thumbnail]    │  │  st.json(result, expanded=False)    │ │
│                      │  └─────────────────────────────────────┘ │
│                      │  ┌─ Human Editor ──────────────────────┐ │
│                      │  │  st.data_editor(df_line_items)      │ │
│                      │  │  [label | value | unit | period]    │ │
│                      │  └─────────────────────────────────────┘ │
│                      │  ┌─ Auditor Notes ─────────────────────┐ │
│                      │  │  st.text_area("Notes", key=...)     │ │
│                      │  └─────────────────────────────────────┘ │
│                      │  [💾 Save Version]  [📄 Export .txt]    │
└──────────────────────┴──────────────────────────────────────────┘
```

Column split change: `st.columns([1, 1])` → `st.columns([2, 3])`

---

## Session State Keys (dex_* namespace)

| Key | Type | Purpose |
|-----|------|---------|
| `dex_edit_{page_num}` | `list[dict]` | Per-page human-edited line items |
| `dex_notes_{page_num}` | `str` | Free-form auditor notes |
| `dex_edit_dirty` | `set[int]` | Pages with unsaved edits (shows ✏️ badge) |
| `dex_edit_saved` | `set[int]` | Pages confirmed saved to DB |

**Auto-Pour rule:** Only populate `dex_edit_{pn}` from AI output if the key does NOT already exist in session_state. Never overwrite a human edit.

**Clear handler** — when the existing `dex_clear_btn` fires, also clear:
```python
keys_to_clear = [k for k in st.session_state if k.startswith(("dex_edit_", "dex_notes_"))]
keys_to_clear += ["dex_edit_dirty", "dex_edit_saved"]
for k in keys_to_clear:
    st.session_state.pop(k, None)
```

---

## Database: New `extracted_drafts` Table

Add to `VaultDatabase._init_db()` in `core/auth/database.py`:

```sql
CREATE TABLE IF NOT EXISTS extracted_drafts (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id     TEXT    NOT NULL,
    page_number     INTEGER NOT NULL,
    version_type    TEXT    NOT NULL CHECK(version_type IN ('ai_raw', 'human_edited')),
    content_json    TEXT    NOT NULL,
    notes           TEXT    DEFAULT '',
    saved_at        TEXT    DEFAULT (datetime('now')),
    saved_by        TEXT    DEFAULT 'dev_admin',
    UNIQUE(document_id, page_number, version_type)
);
CREATE INDEX IF NOT EXISTS idx_drafts_doc ON extracted_drafts(document_id, page_number);
```

Add three methods to `VaultDatabase`:
- `save_draft(document_id, page_number, version_type, content_json, notes)`
- `get_draft(document_id, page_number, version_type="human_edited") → dict | None`
- `list_drafts(document_id) → list[dict]`

**Save flow:**
1. Extraction completes → auto-save `ai_raw` for each page (silent, no toast)
2. Auditor edits → session state updated, page added to `dex_edit_dirty`
3. Auditor clicks "💾 Save Version" → DB UPSERT `human_edited`, toast confirmation
4. On next session load → check DB for `human_edited` before falling back to `ai_raw`

---

## st.data_editor Column Config

| Column | Type | Editable |
|--------|------|---------|
| `label` | TextColumn | Yes |
| `value` | TextColumn | Yes |
| `unit` | SelectboxColumn(["HKD","USD","GBP","%"]) | Yes |
| `period` | TextColumn | Yes |
| `xbrl_concept` | TextColumn | **Read-only** (auto-tagged) |

Flag: `num_rows="dynamic"` — allows adding and deleting rows.

---

## Export

**Phase 9 — `.txt` (zero new dependencies):**
Utility function `format_page_as_text(result, edited_items, notes)` in the tab.
Delivered via existing `st.download_button` pattern.

**Phase 9.5 — `.docx` (one new dependency: `python-docx`):**
New `core/export_engine.py` → `generate_docx(results, edited_drafts)`.
Add `python-docx` to `requirements.txt`.

---

## Implementation Checklist

**Phase 9 (zero new dependencies):**
- [ ] Add `extracted_drafts` table to `VaultDatabase._init_db()`
- [ ] Add `save_draft()`, `get_draft()`, `list_drafts()` to `VaultDatabase`
- [ ] Auto-Pour guard in Phase D card loop
- [ ] Column split `[1,1]` → `[2,3]`
- [ ] `st.data_editor` for line items
- [ ] `st.text_area` for notes
- [ ] "💾 Save Version" button → DB UPSERT
- [ ] "📋 Copy-Ready Text" pre-populated text area
- [ ] `.txt` download button
- [ ] Auto-save `ai_raw` on extraction complete
- [ ] Session restore: load `human_edited` draft on tab open
- [ ] Update clear handler

**Phase 9.5 (one new dependency):**
- [ ] Add `python-docx` to `requirements.txt`
- [ ] Create `core/export_engine.py` with `generate_docx()`
- [ ] Add `.docx` download button to Phase D summary section

---

## Open Questions

1. **Versioning depth:** Single `ON CONFLICT REPLACE` draft, or full audit trail with version history?
2. **Multi-page export scope:** Per-page download, or "Download All Edited Pages" bulk button?
3. **Auto-save trigger:** Inside extraction loop, or after loop completes before `st.rerun()`?
4. **XBRL metric recalculation:** On every `data_editor` change, or only on "Save Version"?
