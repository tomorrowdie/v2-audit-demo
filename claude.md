# Project: Financial Audit AI (Hybrid Architecture Refactor)
# PM: Gemini
# Lead Developer: Claude
# Current Date: 2026-02-13

## 🎯 Mission Objective: "Project Clean Slate" & "Brain Transplant"
We are refactoring `v2_enterprise_audit-demo` to build a Hybrid Architecture:
* **Ingestion:** Local Python (`pdf2docx` + `google/langextract`) for high-precision table grounding.
* **Reasoning:** Alibaba Qwen-Max (via API).
* **Workflow:** LangGraph Agent (inspired by `gemini_suggest.md`).

## 📂 Phase 1: Knowledge Transfer (Immediate Action)
**Task 0:** Restore the "Brain Blueprint".
* Create a file named `docs/gemini_suggest_original.md` and paste the content of the original `gemini_suggest.md` provided by the user.
* We will use this as the logic reference for our Agent.

## 🛠️ Phase 2: De-Spaghetti & Optimization (The "Cleanup")
**Task 1: Modularize the Monolith**
* **Target:** `document_comparison_rag.py` (661 lines).
* **Action:** Split it into:
    * `core/pdf_processor.py`: PDF loading & chunking logic.
    * `core/audit_engine.py`: The comparison logic & prompt handling.
    * `app.py`: Keep ONLY Streamlit UI code here.

**Task 2: Fix the "N+1" API Leak (Critical)**
* **Target:** `document_upload_rag.py`.
* **Current Logic:** Loops 100 times for 100 chunks -> 100 API calls.
* **New Logic (Batching):**
    * Group chunks into large batches (e.g., 30k tokens per batch).
    * Send ONE API call per batch.
    * *Note:* Ensure meaningful overlap (e.g., 500 tokens) is preserved at batch boundaries to maintain context continuity.

**Task 3: Central Configuration**
* Create `config.py`.
* Move ALL hardcoded values (chunk_size, model_names, prompts) here.
* Add `ALIBABA_API_KEY` handling.

## 🧠 Phase 3: The "Brain Transplant" (Integrating Qwen)
**Task 4: Update LLM Factory**
* **Target:** `model_config.py`.
* **Action:** Add support for Alibaba Qwen.
    ```python
    # Pseudo-code for model_config.py
    if provider == "qwen":
        from langchain_community.chat_models import ChatTongyi
        return ChatTongyi(model="qwen-max", dashscope_api_key=api_key)
    ```

**Task 5: Implement the Agent (Refining `gemini_suggest.md`)**
* **Target:** `core/agent_brain.py`.
* **Action:** Adapt the LangGraph logic from `gemini_suggest.md` to work with the new Qwen factory.
    * Ensure `grade_documents` and `transform_query` use the Qwen model.

---

## 📝 Reporting Protocol
After completing the setup (Task 0-3), please report status in `report_to_gemini.md`.

## Update V1: Alibaba Model Specification (2026-02-16)
**Context:** We have confirmed access to Alibaba's latest "Qwen 3" series.
**Objective:** Update the configuration to support the specific models required for our Financial Audit pipeline.

### Task 6: Configure Alibaba Models (Config Layer)
* **Target:** `config.py`
* **Action:** Update `MODEL_OPTIONS` to strictly follow this hierarchy:
    1.  **Reasoning (Phase 2 & 3):**
        * `qwen-max` (Primary - Aliases to flagship)
        * `qwen3-max` (Specific - From Dashboard)
        * `qwen2.5-72b-instruct` (Open Source fallback)
    2.  **Vision (Phase 1 - Financial Hierarchy):**
        * `qwen-vl-max` (Primary - For Table Stitching)
        * `qwen-vl-plus` (Backup)
* **Constraint:** Ensure `DEFAULT_CLOUD_MODEL` is set to `"qwen-max"`.

### Task 7: Update LLM Factory (Logic Layer)
* **Target:** `model_config.py`
* **Action:** Ensure the `get_llm` function can handle these specific model names.
    * If the model name contains `"vl"`, it should (eventually) route to image processing logic (mark as TODO).
    * For now, ensure standard text queries work for all `qwen` variants using `ChatTongyi`.


## Update V1: Alibaba Model Specification (2026-02-16)
**Context:** We have confirmed access to Alibaba's latest "Qwen 3" series via the dashboard.
**Objective:** Update the configuration to support the specific models required for our Financial Audit pipeline.

### Task 6: Configure Alibaba Models (Config Layer)
* **Target:** `config.py`
* **Action:** Update `MODEL_OPTIONS` to strictly follow this hierarchy based on the user's dashboard:
    1.  **Reasoning (Phase 2 & 3):**
        * `qwen-max` (Primary - Aliases to flagship Qwen 3)
        * `qwen3-max` (Specific - As seen in dashboard)
        * `qwen2.5-72b-instruct` (Open Source fallback)
    2.  **Vision (Phase 1 - Financial Hierarchy):**
        * `qwen-vl-max` (Primary - For Table Stitching per Architecture Diagram)
        * `qwen-vl-plus` (Backup)
* **Constraint:** Ensure `DEFAULT_CLOUD_MODEL` is set to `"qwen-max"`.

### Task 7: Update LLM Factory (Logic Layer)
* **Target:** `model_config.py`
* **Action:** Ensure the `get_llm` function can handle these specific model names.
    * If the model name contains `"vl"`, it should route to vision logic (mark as TODO for now).
    * Ensure standard text queries work for `qwen3` variants using `ChatTongyi`.

## Update V2: The "Pro" Upgrade (Architecture Implementation)
**Context:** Based on the Architect's Review, we are switching strategies to build a robust "Auditor Brain".
**Objective:** Implement the Router, Memory, and OpenAI-Compatible connection for Qwen 3.

### Task 8: Upgrade the Brain (`core/agent_brain.py`)
* **Strategy:** Switch from `ChatTongyi` to `ChatOpenAI` (via DashScope compatible endpoint) for better JSON reliability.
* **Logic:**
    1.  **Router:** Use `model.with_structured_output(RouterSchema)` to classify intent:
        * `"audit"` -> Call RAG (Document Analysis).
        * `"general"` -> Call Chat (Conversational).
    2.  **Memory:** Add `chat_history` to the state to support follow-up questions.
    3.  **Thinking Mode:** Ensure `temperature` is set to `0.6` when calling Qwen 3 to activate its reasoning capabilities.

### Task 9: Update Configs (`config.py` & `model_config.py`)
* **Config:** Add `DASHSCOPE_BASE_URL = "https://dashscope-intl.aliyuncs.com/compatible-mode/v1"` (or appropriate endpoint).
* **Model Factory:** Update `get_llm()` to support the `use_openai_compatible=True` flag for Qwen models.

### Task 10: Wire UI (`app.py`)
* **Action:** Connect the "Ask" button to `agent_brain.process_query()`.
* **Display:** Show the "Thinking Process" (if available) or at least the final routed answer.

## Update V3: Critical Dependency Fix (2026-02-16)
**Context:** The application is crashing on startup with `ModuleNotFoundError: No module named 'langchain.text_splitter'`.
**Root Cause:** We are using a newer version of `langchain` where `text_splitter` has been moved to `langchain_text_splitters`, but our code still uses the old import path.
**Objective:** Fix the import paths and freeze a working `requirements.txt`.

### Task 11: Fix Deprecated Imports
* **Target:** All files using `RecursiveCharacterTextSplitter` (likely `core/pdf_processor.py` or `document_upload_rag.py`).
* **Action:** Change `from langchain.text_splitter import ...` to `from langchain_text_splitters import ...`.

### Task 12: Freeze Dependencies
* **Target:** `requirements.txt`
* **Action:** Scan the codebase and generate a complete, version-locked `requirements.txt` that includes:
    * `langchain`
    * `langchain-community`
    * `langchain-openai`
    * `langchain-text-splitters`
    * `chromadb`
    * `dashscope`
    * `pdf2docx`
    * `streamlit`
    * `faiss-cpu` (or `chromadb` if we switched)

### Task 13: Safety Check (API Key)
* **Target:** `app.py`
* **Action:** Ensure the app does NOT crash if the API key is missing. It should show a friendly "Please enter API Key" warning in the UI, not a Python error trace.

## Update V4: The "Unified BYOK" Implementation
**Context:** The user has consolidated all Authentication & Model logic designs into the `000-BYOK-Model/` directory.
**Objective:** Implement the "Universal Keyring" system for Project RIO.

### Task 14: Read the Blueprints
* **Source:** Read `000-BYOK-Model/BYOK-Unified-Design.md` as the master spec.
* **Reference:** Read `000-BYOK-Model/BYOK-02172026.md` for the Provider/Model registry.

### Task 15: Build the Engine (`core/auth/`)
* **Constraint:** Do NOT create folders starting with numbers (Python limitation). Use standard `core/auth/` structure.
* **Action:**
    1.  `core/auth/database.py`: Implementation of the `unified_credentials` SQLite table.
    2.  `core/auth/registry.py`: The model definitions from the 2026 list.
    3.  `core/auth/auth_manager.py`: The logic to save/load keys.
    4.  `core/auth/__init__.py`: Expose the `auth_manager` instance.

### Task 16: Wiring RIO (`app.py`)
* **Target:** `app.py`
* **Action:** Remove the old hardcoded sidebar. Import `from core.auth import auth_manager` and call `render_sidebar_key_manager()`.

## Update V5: [2026-02-17] UX & Security Upgrade (Auth Module)
**Goal:** Improve user experience in key management and enhance security for cloud/shared environments.

### Requirements
1.  **UI Renaming:** Change sidebar header from "API Keys" to "🧠 Supported Models" to emphasize capability over configuration.
2.  **Key Validation:** Implement a "Verify & Save" mechanism. When a user saves a key, the system must attempt to instantiate the LLM and ping it (lightweight call) to ensure the key works. Invalid keys should be rejected.
3.  **Session Security:** - Add a "🗑️ Reset / Clear All Keys" button in the sidebar to allow users to instantly wipe `vault.db` for security.
    - (Future) Support `EPHEMERAL_MODE` in `config.py` to skip disk writes entirely for cloud demos.

### Implementation Details
- **Target:** `core/auth/auth_manager.py`
- **Validation Logic:** Use `registry.build_llm` to attempt a test connection. Catch `AuthenticationError` or similar exceptions.
- **Feedback:** Use `st.toast` or `st.success` for valid keys; `st.error` with specific messages for invalid ones.

## [2026-02-17] V6: Local Document Persistence (The "Vault")
**Goal:** Eliminate redundant processing costs and enable "Instant Resume" for users by persisting processed document artifacts to disk.

### The Problem
- **Cost:** Re-embedding the same 50-page PDF costs money every session.
- **Friction:** Users must re-upload files if the browser tab closes.

### Requirements
1.  **Persistence Layer:** Save OCR text, generated summaries, and Vector Store indices locally.
2.  **Library UI:** A "Load Previous Session" or "Recent Documents" interface in Tab 1.
3.  **Architecture:** Must compare 3 approaches (File-based vs. SQLite vs. VectorDB Native) before implementation.

### Implementation Status
- [ ] Architecture Design Phase (Current)
- [ ] Implementation Phase

## [2026-02-17] V6: Local Document Vault (Persistence Layer)
**Goal:** Eliminate redundant processing costs ($) and enable instant session restoration.
**Architecture:** **Option B (SQLite Catalog + Filesystem Blobs)**

### Architecture Design
1.  **Metadata Store (`vault.db`):**
    - New Table: `projects`
    - Columns: `id` (UUID), `doc1_hash`, `doc2_hash`, `status` (processing/complete), `created_at`.
    - Purpose: Quick lookup to see if a file pair has already been processed.

2.  **Artifact Storage (`vault/projects/{uuid}/`):**
    - **Raw Text:** Saved as `.txt` files.
    - **Vector Store:** The existing FAISS folders moved here.
    - **Summaries:** Saved as `.json` or `.txt`.
    - **Audit Results:** `audit_report.json` saved here.

3.  **Workflow:**
    - **Upload:** Calculate SHA256 -> Check DB -> If exists, Load from Disk (Free). If new, Process -> Save to Disk.
    - **UI:** Tab 1 shows "📚 Recent Projects" dropdown.

### Implementation Checklist
- [ ] Update `database.py` with `projects` schema.
- [ ] Create `core/project_manager.py` (The logic for Save/Load).
- [ ] Integrate into `app.py` (The "Recent Projects" UI).

## [2026-02-18] V6.5: The "Deep Clean" Refactor (Planned)
**Goal:** Clean up root directory clutter. Currently, `comparison_doc1/` and `comparison_doc2/` exist in the root. We want ALL data to live exclusively inside `vault/projects/`.

**The Problem:**
- The V6 "Activate Project" logic copies files back to the root (`comparison_doc1/`) to support legacy code.
- This creates duplicates and messiness.

**Request for Claude (Next Session):**
1.  **Analyze:** How to refactor `document_comparison_rag.py` and `agent_brain.py` to read directly from `vault/projects/{id}/`.
2.  **Strategy:** Propose a "Path Mapping" solution in `st.session_state` so we don't need hardcoded paths.
3.  **Cleanup:** Write a utility to delete the old `comparison_doc1/` folders upon successful migration.


## [2026-02-18] V7: Page-Aware Visual Audit (Planning Phase)
**Goal:** Upgrade the UI to a "Side-by-Side Visual Comparison" with PDF thumbnails, as requested by user design.

**The Problem:**
- Current V6.5 is text-only. The system knows the text changed, but doesn't know *which page* it is on.
- The user wants to see the original PDF page (thumbnail) next to the text evidence.

**Proposed Scope (The "Big Surgery"):**
1.  **Backend (Visual Engine):** Integrate `pymupdf` (fitz) to render PDF pages as images.
2.  **Vault Upgrade:** Store page images in `vault/projects/{uuid}/images/`.
3.  **Metadata Upgrade:** RAG chunks must include `{page_number: X}` so we can retrieve the correct image.
4.  **Frontend (Tab 2):** A new "Card View" UI showing [Text + Thumbnail] vs [Text + Thumbnail].

**Next Step:** Ask Claude for an architectural proposal and feasibility report.

## [2026-02-18] V7 Refined Scope: The "Safe Sandbox" Approach
**Goal:** Implement Page-Aware Visual Audit without breaking existing V6.5 features.

**Adjusted Requirements:**
1.  **Configurable DPI:** Use a config variable (default 150, allow 200).
2.  **Batch Processing:** Support `start_page` and `end_page` arguments to handle large PDFs in chunks (e.g., 1-100).
3.  **Sandbox UI:** Develop the new Visual UI in a separate **Tab 5 (Visual Lab)**. Tabs 1-4 remain untouched as "Production".
4.  **Backend:** Create a new `core/pdf_visual_processor.py` (instead of rewriting the old one immediately) to ensure backward compatibility during dev.

**Role:** Senior Streamlit Developer
**Task:** Execute **Phase 7B** - Create "Tab 5: Visual Lab" with **Incremental Processing**.

**Context:**
We have the backend engine (`core/pdf_visual_processor.py`) ready.
We want to build a "Lab" environment to test Visual RAG.
**Crucial Requirement:** The user wants to process PDFs in **Chunks** (e.g., Pages 1-20 only) to handle large files safely ("BitTorrent style").

**Requirements:**

1.  **Create `tabs/visual_audit_v7.py`** (New Module):
    * Function `render_visual_lab(project_manager)`:
    * **Section A: Visual Upload & Configuration**:
        * File Uploader for "Doc A" and "Doc B".
        * **UI Additions for Range Control:**
            * Number Input: `Start Page` (default 1).
            * Number Input: `End Page` (default 10, allow None for "All").
            * *Note:* Pass these values to `VisualPDFProcessor.render_pages(start, end)`.
        * **Button:** "Process Range 🚀".
        * **Logic:**
            * Save uploaded PDFs to `vault/projects/{id}/originals/` (so we can process other ranges later).
            * Run `VisualPDFProcessor` ONLY for the selected range.
            * Save generated images and `page_map.json` to Vault.
    * **Section B: Card View Prototype**:
        * Display the "Side-by-Side" view for the processed pages.
        * Left: Doc A Text + **Page Thumbnail**.
        * Right: Doc B Text + **Page Thumbnail**.

2.  **Update `app.py`**:
    * Import `render_visual_lab`.
    * Add **Tab 5** named "🧪 Visual Lab (Beta)".
    * Call the function inside Tab 5.

**Goal:**
I want to upload a large PDF but only process pages 1-5 in the Lab to verify the "BitTorrent-style" ingestion works.

**Deliverable:**
Code for `tabs/visual_audit_v7.py` and the update snippet for `app.py`.

## [2026-02-18] V7 Architecture Refinement: The "Streaming" Strategy
**Review Outcome:** Adopted all 3 key recommendations from the Architectural Review.

**Final Implementation Logic:**
1.  **Decoupled Pipeline:**
    * **Text/Chunking:** ALWAYS process the *full* document (it's fast & ensures context continuity).
    * **Image Rendering:** Process incrementally (e.g., Pages 1-20) to save time/memory.
2.  **Memory Safety:** Implement `render_pages_to_disk` (streaming) instead of returning large byte lists.
3.  **Sandbox Isolation:** Tab 5 MUST use `st.session_state.v7_*` keys to avoid corrupting the main app.
4.  **UX:** Use `st.slider` for page range selection.

**Next Step:** Execute Phase 7B with these stricter requirements.

## [2026-02-18] V7.5 Scope: The "Mini Auditor" & UX Polish
**Goal:** Upgrade Visual Lab (Tab 5) based on user UAT feedback.

**New Requirements:**
1.  **Better Zoom:** Use `st.dialog` (modal) for high-res image viewing with 'X' close button.
2.  **Load Project:** Enable loading existing V7 projects from the vault.
3.  **Mini Auditor:** Add a "Compare Page" button to each card.
    * Action: Send Page A Text vs Page B Text to LLM.
    * Output: Bullet points of "Missing Content" and "YoY Number Changes".

## [2026-02-18] V7.6 Scope: Interactive Page Chat, Token Tracking & UI Fixes
**Goal:** Enhance usability and cost visibility based on Visual Lab UAT.

**Requirements:**
1.  **Fix Zoom (Critical):** The image inside `@st.dialog` is currently tiny.
    * *Fix:* Ensure `st.image(path, use_container_width=True)` is used inside the dialog.
    * *Fix:* Ensure we are loading the full-res PNG from disk, not a thumbnail buffer.
2.  **UI Polish:** Change "Zoom" buttons to `type="primary"` (Red) and `use_container_width=True` (Wide).
3.  **Page-Level Chat:**
    * Add `st.text_input` below the Mini Audit result for follow-up questions.
4.  **Token/Cost Counter:**
    * Implement a session-based counter: `st.session_state.v7_token_usage`.
    * Logic: Estimate tokens (Chars / 4) for every Audit/Chat call.
    * Display: Show a running total badge at the top of Tab 5 (e.g., "📊 Session Usage: ~12,500 Tokens").

## [2026-02-18] V7.7 Scope: Zoom Fix & Tab 5 Header Upgrade
**Goal:** Fix the "Tiny Zoom" bug and add Model Selector to Tab 5 Header.

**Requirements:**
1.  **Critical UI Fix (Zoom):**
    * In `tabs/visual_audit_v7.py`: Change `@st.dialog("Page Viewer")` to `@st.dialog("Page Viewer", width="large")`.
    * Ensure `st.image` uses `use_container_width=True`.
2.  **Tab 5 Header Layout:**
    * Insert `auth_manager.render_tab_model_selector(key_prefix="v7_header")` **BETWEEN** the "Visual Audit Lab" title and the Token Counter.
    * Make the Token Counter label **BOLD**: `**Session Token Usage (est.)**`.
3.  **Logic Update:** Ensure the Page Chat and Mini Audit use the model selected in this new header selector (instead of a fixed default).

## [2026-02-18] V8 Roadmap: The "Financial Printer" Transformation
**Goal:** Transform the system from a "Pair-Based Comparison Tool" into a "Document Library Platform" with Enterprise Cost Tracking.

### 📍 Step 1: The Document Library (File System Decoupling)
**Problem:** Currently, a Project is strictly defined as a "Pair" (Doc A + Doc B). Users cannot manage individual files or swap documents easily.
**Solution:**
1.  **Refactor Vault Structure:**
    * From: `vault/projects/{uuid_pair}/...`
    * To: `vault/clients/{client_id}/library/` (Store ALL PDFs here).
2.  **New "Library" Tab:**
    * View all uploaded files for a client.
    * Rename files (e.g., "2024_Q4_Draft_v1.pdf").
    * Delete obsolete files.
3.  **Dynamic Comparison:**
    * In Tab 2 (Vector) & Tab 5 (Visual), remove the "Upload" buttons.
    * Replace with **Dropdown Menus**: "Select Doc A (from Library)" and "Select Doc B (from Library)".

### 📍 Step 1.5: Enterprise Cost Ledger (The "Meter")
**Problem:** The current token counter is "Session-Based" (resets on refresh). We need persistent logs for billing and cost analysis.
**Solution:**
1.  **Persistent Database:** Create `vault/usage_logs.json` (or SQLite).
2.  **Granular Tracking:** Record EVERY API call with:
    * `Timestamp`
    * `Project/Client ID`
    * `File Name`
    * `Operation Type` (e.g., "OCR", "Mini Audit", "Page Chat")
    * `Model Used` (e.g., GPT-4, Qwen-Max)
    * `Input Tokens` / `Output Tokens`
    * `Estimated Cost` (USD)
3.  **Cost Dashboard:** A simple UI (maybe in Tab 1) to show "Daily Cost", "Cost by Model", or "Cost by Project".

### 📍 Step 2: Generative Editing & XBRL (Future Evaluation)
**Goal:** Enable "AI-Assisted Editing" and "Structured Data Extraction".
**Requirement:** Ask Claude for a technical feasibility report on:
1.  **Word/Docx Reconstruction:** How to export AI-edited text back to Word format for printers?
2.  **XBRL/JSON Extraction:** How to extract financial tables into structured Python Classes/JSON?

## [2026-02-18] V8 Master Plan: The "Financial Data Platform"
**Vision:** Transform from a "File Comparison Tool" into an "Enterprise Financial Data Platform" (SaaS).
**Core Value:** Unlike aggregators (e.g., Webb-site) that rely on reported summaries, we generate **Structured Data (XBRL-lite)** directly from raw PDF sources using AI.

### 🏗️ Phase 8A: The Foundation (Library & Architecture)
**Goal:** Decouple "Files" from "Projects". Enable single-file management.
1.  **Client-Isolated Library:**
    * Structure: `vault/clients/{client_id}/library/`
    * Database: Refactor `projects` table into `documents` (single entities).
    * Logic: Files are uploaded once, stored forever, and can be selected for any operation (Audit, Extraction, Comparison).
2.  **Migration:**
    * Script to unpack existing V6/V7 pairs into individual Library entries without data loss.

### 💸 Phase 8B: The Meter (Cost Ledger)
**Goal:** Enterprise-grade cost tracking for billing and margin analysis.
1.  **SQLite Ledger:**
    * Table: `usage_logs` (Timestamp, Client, FileID, Model, Tokens In/Out, Cost, Operation Type).
2.  **Dashboard:**
    * UI to view "Cost per Project", "Daily Burn Rate", and "Model Usage".

<!-- ### 🧠 Phase 8C: The "Alpha" Engine (Structured Data & XBRL)
**Goal:** The "David Webb Killer" — Turn PDF pixels into Live Data.
**Target User:** Financial Printers (Tick & Tie) & Analysts.
1.  **Visual Table Extraction:**
    * Use Vision Models (Qwen-VL/Gemini-Vision) to detect financial tables (P&L, Balance Sheet) on a page.
2.  **JSON/XBRL Conversion:**
    * Extract row hierarchy and values into strict JSON (e.g., `{"label": "Revenue", "value": 1200000, "currency": "HKD"}`).
    * **Auto-Tagging:** Map extracted lines to standard tags (e.g., `ifrs-full:Revenue`).
3.  **Export:**
    * One-click download to **Excel** (with formulas restored) or **JSON/XML**. -->

## [2026-02-19] V8 Technical Execution Roadmap (Production vs. Debug)
**Strategy:** Implement a "Developer Mode" flag to separate Client Views from Technical Views.

### 🏗️ Phase 8A: The Foundation (Library & Backend)
**Goal:** Unified backend logic.
* **Database:** `documents` (with `capabilities` JSON), `usage_log`, `comparisons`.
* **Logic:** `core/library_manager.py` replaces ProjectManager.
* **Migration:** Script to move V6/V7 files into `vault/clients/{id}/library/`.

### 💸 Phase 8B: Cost Center (Backstage Tab)
**Goal:** Internal cost tracking.
* **Tab 7 (Cost Center):** Shows raw logs and daily burn rates. (Hidden in Production).

### 🧬 Phase 8C: The "Alpha" Engine (XBRL Backstage Tab)
**Goal:** Develop "See-Read-Tag" pipeline.
* **Tab 6 (Data Extraction Lab):** Debug Vision Models & Raw JSON output. (Hidden in Production).

### 🔒 Production Configuration (The Switch)
* **Config:** Add `SHOW_DEBUG_TABS = True` (Boolean) in `config.py`.
* **Logic:**
    * **If `True` (Dev Mode):** Show ALL Tabs (0-7).
    * **If `False` (Production Mode):**
        * **SHOW:** Tab 0 (Library), Tab 5 (Visual Lab).
        * **HIDE:** Tab 1 (Legacy), Tab 2 (Vector), Tab 3 (Semantic), Tab 4 (Chat), Tab 6 (XBRL), Tab 7 (Cost).

**Role:** Senior Streamlit Developer
**Task:** Execute **Phase 8A (Part 2)** - Build the Library UI & Connect Tabs.

**Context:**
The backend migration is complete. The `documents` table is populated.
Now we need to update the Frontend to use the new "Document Library".

**Requirements:**

1.  **Create `tabs/library_tab.py`:**
    * This will be the new **Tab 0**.
    * **Features:**
        * **Table View:** Show existing documents (ID, Name, Date, Page Count).
        * **Upload:** Allow uploading single PDFs (uses `LibraryManager.upload_document`).
        * **Actions:** "Delete" button for documents.
    * *Note:* Display the "Capabilities" badges (e.g., "OCR Ready", "Embeddings Ready") in the table.

2.  **Update `app.py`:**
    * Import `tabs.library_tab`.
    * Add "📚 Library" as the **first tab** in the navigation.
    * **Logic:**
        * If `config.SHOW_DEBUG_TABS` is True, show all tabs.
        * If False, show only Library & Visual Lab.

3.  **Update Tabs 2 (Vector), 3 (Semantic), 5 (Visual):**
    * **Remove** the old file uploader widgets.
    * **Add** `st.selectbox` to select "Document A" and "Document B" from the Library.
    * **Data Source:** Use `library_manager.list_documents()` to populate the dropdowns.
    * **State Management:** When a doc is selected, use `library_manager.get_document(doc_id)` to get the paths (text, index, images) instead of relying on the old session state.

**Deliverable:**
Code for `tabs/library_tab.py`, updated `app.py`, and the updated code blocks for Tabs 2, 3, and 5 to use the Library Selector.


### 🧬 Phase 8C: The "Alpha" Engine (XBRL Data Extraction Lab)
**Goal:** Extract structured JSON (XBRL-lite) from document pages.
**Proposed Architecture & UI (Awaiting CTO Review):**
1.  **UI Upgrade (Tab 5 Style):** * Replace single-page selection with a Range Slider (e.g., Pages 1-30).
    * Show a scrolling vertical list of selected pages.
2.  **Cost-Optimized Model Routing:** * We need a way to apply different models based on page content to save cost. 
    * *Idea:* Can the user choose a cheap text LLM for text-heavy pages, and a Vision LLM (Qwen-VL) for pages with complex tables? Or can the system auto-detect this?
3.  **The XBRL Taxonomy Engine (Long-term):**
    * We want to feed standard international XBRL schemas (IFRS/GAAP) to the LLM so it learns to tag extracted data into standardized data frames automatically.


# Phase 9 Strategy: Human-in-the-Loop Data Editor

## 🎯 Objective
We are adding a "Data Editor" panel to the 'Data Extraction' tab. This will allow auditors (Alan & Rio) to manually verify and refine AI-extracted data before exporting it to Word/InDesign.

## ⛔ STOP: DO NOT WRITE ANY CODE YET
Before implementing, you must provide a comprehensive strategy report titled `gemini_report.md`. This report is for Gemini's review and must cover:

### 1. Technical Architecture
- **Component Selection:** Suggest a lightweight Rich Text Editor for Streamlit (e.g., streamlit-quill, st-ace, or a custom text_area wrapper). 
- **Requirement:** It must support basic formatting (Bold, Italic, Headers) but produce clean output for Word/InDesign.

### 2. Logic & State Management
- **The "Auto-Pour" Logic:** How will you trigger the automatic transfer of raw extraction results into the Editor state?
- **Persistence Strategy:** Propose a method using `st.session_state` to ensure user edits are not lost if the browser refreshes.
- **Database Integration:** How will you save "Version 1 (AI)" vs "Version 2 (Human Edited)" in the `vault.db`?

### 3. UX & Workflow Optimization
- **Split-View Design:** How will you implement the right-side panel without breaking the responsiveness of the current PDF viewer?
- **Export Functionality:** Propose a "Copy to Clipboard" or "Clean Text Export" button that avoids formatting bloat.

### 4. Zeabur Compatibility
- Verify that your chosen technical stack is compatible with a Dockerized environment on Zeabur (Linux-based).

---
**Wait for approval of `gemini_report.md` before proceeding to code generation.**

# Phase 9.1: UX Correction & Content-Type Flexibility

## 🎯 Objective
Fix "Prose-vs-Table" logic, resolve image rendering bugs, and upgrade export functionality for Word-readiness.

## 🚨 Strategic Pivot: "Human-Managed Content Type"
The current logic forces all data into a table. We must move to a hybrid editor.

### 1. Hybrid Editor Logic
- **Automatic Detection:** If the AI extraction result contains a long `text_block` or `prose` instead of a list of `line_items`, default the UI to a `st.text_area`.
- **Human Override:** Add a `st.radio` toggle inside each card: "Mode: [📊 Table | 📝 Prose]".
- **Prose Mode:** Show a large, height-adjustable `st.text_area`.
- **Table Mode:** Show the existing `st.data_editor`.

### 2. Image Path & UI Fixes
- **Relative Pathing:** Fix the Page Image rendering by ensuring the path passed to `st.image` is relative to the Streamlit root or uses the raw bytes from the vault.
- **Copy Button:** Replace the current toggle logic with a persistent "Copy-Ready" code block or a more robust clipboard trigger.

### 3. Word-Ready Export (.docx)
- **Dependency:** Add `python-docx` to `requirements.txt`.
- **Logic:** Implement Phase 9.5 now. If "Prose Mode" is selected, export to Word as standard paragraphs. If "Table Mode" is selected, export as a native Word table.

## ⛔ STOP: DO NOT CODE YET
Update `gemini_report.md` with a "UX Flexibility Plan" detailing how you will implement the Toggle Logic and the new .docx export engine.


# Phase 10: Final Pre-Flight Audit & GitHub Preparation

## 🎯 Objective
Perform a 360-degree check of the project directory to ensure absolute security and clean structure before the first Git commit to the new private repository.

## ⛔ STOP: DO NOT PUSH YET
You must perform the following "Body Check" and provide a confirmation report:

### 1. Final Secret Sweep (The "No Leak" Rule)
- Scan every `.py` file, especially `config.py`, `app.py`, and `core/auth/registry.py`.
- **Requirement:** Ensure NO hardcoded sk-keys, Gemini keys, or passwords exist. Everything must be pulled from `os.environ` or `st.secrets`.

### 2. .gitignore Integrity Check
- Verify the updated `.gitignore` covers: `.env`, `vault.db`, `vault/`, `__pycache__/`, and `test_report/`.
- **Requirement:** Confirm that `test_report/` (which contains client PDFs) is fully untracked to avoid privacy leaks.

### 3. File System Sanitization
- Identify and recommend deletion of any temporary or garbage files (e.g., `=0.3.0`, `pip-log.txt`, or local `faiss_index` leftovers).
- **Requirement:** We want a "Lean" repository for Zeabur deployment.

### 4. Dependency Validation
- Check `requirements.txt` one last time.
- **Requirement:** Confirm `python-docx` and `PyMuPDF` are present for the new Word export and rendering features.

## 📄 Deliverable
Produce a `final_audit_report.md`. Once approved, we will proceed with the Git initialization commands.