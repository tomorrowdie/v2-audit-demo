# Enterprise Audit Platform — Partner Handoff Document
## Version 8 (v2_enterprise-audit-demo) · March 2026

---

## MASTER PROMPT — Read This First

> Copy the prompt below and paste it into your AI of choice (Claude, NotebookLM, ChatGPT, Gemini, etc.) **together with this document**. It will tell the AI exactly how to help you onboard fast.

Best AI to use with this:

Claude (Projects or claude.ai) — upload the .md file as an attachment, paste the prompt. Best for Q&A and code-level questions.
NotebookLM — paste the .md as a source. Better for "summarize and explore" style reading.
Gemini 25 Pro / 2.5 Flash — good if he wants a free option with a large context window.

---

```
You are a senior software architect helping me onboard to a Python codebase.
I am a developer with 30+ years of C# and .NET experience.
I have zero Python or AI/ML background.

I am attaching a technical handoff document for an AI-powered enterprise document
audit platform built in Python. The system uses:
  - Streamlit (UI framework — think Blazor but reruns the whole page on every click)
  - LangChain + LangGraph (AI orchestration — think a typed state machine calling LLM APIs)
  - FAISS (vector similarity search — think a specialized in-memory index for ML embeddings)
  - SQLite (database — standard, same as anywhere)
  - Alibaba Qwen via DashScope API (the primary LLM — OpenAI-compatible endpoint)

Please help me by doing the following in order:

STEP 1 — ORIENT ME (do this first, before I ask anything):
  Read the entire document and give me a 10-bullet executive summary of:
  - What this product does and who uses it
  - The 3 most important files I must understand first
  - The single biggest Python/Streamlit concept I need to grasp to avoid bugs
  - The data lifecycle: how a PDF goes from upload to being queryable
  - The AI pipeline: what happens step by step when a user asks a question

STEP 2 — BE MY TUTOR:
  After the summary, wait for my questions.
  When I ask about any file, class, or function:
  - Explain it using C# analogies (e.g., "This is like IServiceCollection", "This is like an ASP.NET middleware pipeline")
  - Show me the Python pattern once, then explain the C# equivalent
  - Never assume I know Python syntax — explain it if it looks unusual

STEP 3 — HELP ME FIND MY ENTRY POINTS:
  When I am ready to write code, help me identify:
  - Where to add a new feature (which file, which function)
  - What NOT to touch (legacy code, fragile areas)
  - The correct pattern used in this codebase (so I stay consistent)

STEP 4 — ANSWER MY QUESTIONS:
  I will ask you questions as I read the document.
  Keep your answers concise and always anchor them to the C# mental model.
  If I ask "where does X happen?" — give me the filename and line number range.
  If I ask "how does X work?" — give me the flow in numbered steps.

Start now with STEP 1.
```

---

> **Written for:** Senior developer (C# background), new to this codebase.
> **Goal:** Everything you need to understand, run, and extend this system.

---

## Table of Contents

1. [What This Product Does](#1-what-this-product-does)
2. [Tech Stack — C# Bridge Guide](#2-tech-stack--c-bridge-guide)
3. [Project Structure — Every File Explained](#3-project-structure--every-file-explained)
4. [System Architecture](#4-system-architecture)
5. [Data Flow — End to End](#5-data-flow--end-to-end)
6. [Core Module Deep Dives](#6-core-module-deep-dives)
7. [Database Schema (vault.db)](#7-database-schema-vaultdb)
8. [Configuration Reference (config.py)](#8-configuration-reference-configpy)
9. [Environment Setup — Get It Running](#9-environment-setup--get-it-running)
10. [Key Concepts Glossary](#10-key-concepts-glossary)
11. [Known Gotchas & Watch-Outs](#11-known-gotchas--watch-outs)
12. [Suggested Next Steps](#12-suggested-next-steps)

---

## 1. What This Product Does

This is an **AI-powered enterprise document audit platform** designed for financial document review. It solves the problem of comparing two versions of a financial document (annual reports, audit letters, regulatory filings) and finding discrepancies, errors, and year-over-year variances.

**The six core capabilities:**

| # | Feature | What it does |
|---|---------|-------------|
| 1 | **Document Library** | Upload PDFs once. Store them permanently in a vault. Never re-process. |
| 2 | **Vector Compare** | Semantic similarity search across two documents using FAISS embeddings. |
| 3 | **Semantic Audit** | LLM-powered section-by-section comparison. Flags CRITICAL/WARNING/INFO findings. |
| 4 | **Ask Auditor** | Chat interface backed by a LangGraph agentic pipeline with document retrieval (RAG). |
| 5 | **Visual Lab** | Page-by-page visual diff for financial tables and layouts. |
| 6 | **Data Extraction** | Structured extraction of financial line items with optional XBRL tagging. |

**Target users:** Audit firms, financial reporting teams, compliance reviewers.
**Primary AI provider:** Alibaba Qwen (DashScope) — OpenAI-compatible API endpoint.

---

## 2. Tech Stack — C# Bridge Guide

Coming from C#/.NET, here is the mental model mapping:

| C# Concept | Python Equivalent Used Here | Notes |
|-----------|----------------------------|-------|
| ASP.NET MVC / Blazor | **Streamlit** (`streamlit`) | Entire UI + backend in one Python file. Reruns top-to-bottom on every user interaction. No HTML/JS written. |
| IHttpClientFactory / HttpClient | **LangChain** (`langchain`, `langchain_openai`) | Abstraction layer that calls any LLM API. One interface, many providers. |
| State Machine / Workflow | **LangGraph** (`langgraph`) | Directed graph execution engine. Each "node" is a Python function. Edges are conditionals. Think: C# `StateMachine<TState>`. |
| Vector DB / ML embedding | **FAISS** (`faiss-cpu`) | Facebook's in-memory similarity search. Stores float32 vectors. Lives on disk as index files. |
| Entity Framework | **SQLite via `sqlite3`** | Direct SQL. `vault.db` is the SQLite file. No ORM used. |
| appsettings.json | `.env` file + `config.py` | `.env` holds secrets. `config.py` holds typed constants. |
| IServiceCollection / DI | Manual `__init__` injection | `LibraryManager(db=auth_manager.db)` — explicit constructor injection. |
| NuGet packages | `pip` + `requirements.txt` | `pip install -r requirements.txt` installs all dependencies. |
| Assembly / DLL | Python module (`.py` file) | `import core.agent_brain` = include the module. |
| `namespace Foo.Bar` | `from core.auth import something` | Package = directory with `__init__.py`. |
| `async/await` | Streamlit runs synchronously. LangGraph `.stream()` is a Python generator. | No true async here — each request blocks until done. |
| Encryption (AES) | **Fernet** (`cryptography` library) | AES-128-CBC + HMAC-SHA256. Auto key management. |
| `record` / DTO | **Pydantic `BaseModel`** or Python `dataclass` | `RiskItem` is a `@dataclass`. `RouterSchema` is `Pydantic BaseModel`. |
| PDF processing | **PyMuPDF (`fitz`)** + **PyPDF2** | Two libraries: PyPDF2 for text extraction, PyMuPDF for image/table detection. |
| HuggingFace Transformers | **`langchain_huggingface.HuggingFaceEmbeddings`** | Downloads `all-MiniLM-L6-v2` model locally. Converts text → 384-dim float32 vector. |

### The Streamlit Mental Model (CRITICAL to understand first)

Streamlit is **not** a request/response framework. Every time a user clicks a button or changes a dropdown, **the entire Python file reruns from the top**. State persists only through `st.session_state` (a dictionary).

```python
# C# equivalent thinking:
# This is NOT:    Button.Click += (s,e) => { DoSomething(); };
# This IS:        if (Request["button_clicked"] == "true") { DoSomething(); }
# But run from the top of the file every time.

if st.button("Run Audit"):       # Renders a button. Returns True only on the rerun that fires it.
    run_semantic_audit(...)       # Executes only when button was just clicked.
```

`st.session_state` is a dict-like object that **persists across reruns** within the same browser session. It is the only way to keep data alive between interactions.

---

## 3. Project Structure — Every File Explained

```
v2_enterprise-audit-demo/
│
├── app.py                          ← ENTRY POINT. Streamlit app shell + tab router.
├── config.py                       ← ALL constants, magic numbers, token pricing.
├── document_comparison_rag.py      ← Legacy monolith (still used for run_semantic_audit + render_comparison_tab).
├── requirements.txt                ← pip dependencies.
├── .env                            ← API keys (git-ignored). TOKEN_ENC_KEY lives here.
├── vault.db                        ← SQLite database. The single source of truth for docs/credentials/usage.
│
├── claude.md                       ← AI assistant instructions + project phase roadmap. Read this to see
│                                     the full development history and what each phase built.
│                                     NOT application code — it is a living project log for the AI pair programmer.
├── PARTNER_HANDOFF_V8.md           ← THIS FILE. Full technical handoff guide.
├── gemini_report.md                ← Phase 9 build spec: Human-in-the-Loop (HITL) editor for the
│                                     Data Extraction tab. The next feature to implement. Read this
│                                     when you are ready to build Phase 9.
├── final_audit_report.md           ← Security posture summary + Zeabur deployment env vars.
│                                     Read this before deploying to production.
│
├── core/                           ← Business logic. No Streamlit imports here.
│   ├── __init__.py                 ← Empty. Makes `core` a package.
│   ├── agent_brain.py              ← LangGraph state machine. The "Ask Auditor" AI brain.
│   ├── audit_engine.py             ← Entity extraction + section comparison. Pure logic.
│   ├── export_engine.py            ← Export audit results to Excel/PDF.
│   ├── library_manager.py          ← Document library CRUD (upload, deduplicate, resolve paths).
│   ├── pdf_processor.py            ← PDF text extraction + intelligent chunking + page classifier.
│   ├── pdf_visual_processor.py     ← Page rendering to PNG. PyMuPDF-based.
│   ├── project_manager.py          ← Legacy V6/V7 pair-based project manager (kept for migration).
│   ├── xbrl_engine.py              ← XBRL concept tagging via rapidfuzz fuzzy matching.
│   └── auth/
│       ├── __init__.py             ← Exports `auth_manager` singleton.
│       ├── auth_manager.py         ← Sidebar key UI, model selector UI, credential read/write.
│       ├── database.py             ← VaultDatabase class. All SQLite operations + Fernet encryption.
│       └── registry.py             ← PROVIDER_SPECS dict + build_llm() factory function.
│
├── tabs/                           ← Each tab is a self-contained render function.
│   ├── __init__.py
│   ├── welcome_tab.py              ← Static welcome/onboarding screen.
│   ├── library_tab.py              ← Upload, manage, browse the document library.
│   ├── visual_audit_v7.py          ← Visual page-by-page comparison lab.
│   ├── data_extraction_tab.py      ← Phase 8C: Table + financial line item extraction.
│   └── cost_center_tab.py          ← Debug tab: token usage ledger and cost breakdown.
│
├── data/
│   └── xbrl_core_demo.json         ← XBRL concept dictionary (20 core IFRS concepts).
│
├── vault/
│   └── clients/
│       └── default/
│           └── library/
│               └── {doc_id_16hex}/  ← One folder per uploaded document.
│                   ├── original.pdf
│                   ├── raw_text.txt
│                   ├── summary.txt
│                   ├── page_texts.json
│                   ├── chunks.json
│                   ├── faiss_index/  ← FAISS vector index (index.faiss + index.pkl)
│                   ├── pages/        ← PNG renders of each page
│                   ├── tables/       ← Phase 8C extracted table JSON
│                   └── xbrl/         ← Phase 8C XBRL-tagged output
│
├── scripts/
│   ├── migrate_v7_to_library.py    ← One-time migration: old project pairs → new library format.
│   └── _test_phase8a.py            ← Dev test script for the upload pipeline.
│
└── _archive_legacy/                ← Old code kept for reference. Not used by app.
```

---

## 4. System Architecture

### High-Level Architecture

```
┌─────────────────────────────────────────────────────┐
│                    app.py (Streamlit)                │
│  ┌──────┐ ┌───────┐ ┌──────────┐ ┌───────────────┐ │
│  │ Tab: │ │ Tab:  │ │  Tab:    │ │    Tab:       │ │
│  │Welcome│ │Library│ │ Semantic │ │ Ask Auditor  │ │
│  └──────┘ └───────┘ │  Audit   │ │  (LangGraph) │ │
│                     └──────────┘ └───────────────┘ │
└──────────────────┬──────────────────────────────────┘
                   │ calls
    ┌──────────────▼─────────────────────────────────┐
    │               core/ (Business Logic)            │
    │  agent_brain  │  audit_engine  │ library_manager │
    │  pdf_processor│  xbrl_engine   │ auth/registry   │
    └──────┬────────┴────────┬───────┴────────┬───────┘
           │                 │                 │
    ┌──────▼──────┐   ┌──────▼──────┐  ┌──────▼──────┐
    │  LangGraph  │   │   LLM API   │  │  vault.db   │
    │  State Graph│   │  (DashScope │  │  (SQLite)   │
    │             │   │  /OpenAI/   │  │             │
    │  route      │   │  Anthropic/ │  │  documents  │
    │  retrieve   │   │  Google)    │  │  credentials│
    │  grade      │   └─────────────┘  │  usage_log  │
    │  generate   │                    └─────────────┘
    └──────┬──────┘
           │ reads
    ┌──────▼──────┐
    │    FAISS    │
    │  Vector     │
    │  Index      │
    │ (on disk)   │
    └─────────────┘
```

### Key Design Decisions

1. **Single `vault.db` SQLite file** — all state persists here. No external DB needed.
2. **Content-addressed storage** — documents are hashed (SHA-256). Same file uploaded twice → same folder, no duplicate storage.
3. **Provider-agnostic LLM factory** — `build_llm(provider, api_key, model)` returns any LangChain ChatModel. The rest of the code never touches raw API calls.
4. **FAISS on disk, not in memory** — `.save_local()` and `.load_local()` called per-request. Not optimal for high concurrency but correct for single-user audit tool.
5. **Streamlit session state as in-memory cache** — `st.session_state` replaces application-level caching within a session.

---

## 5. Data Flow — End to End

### Flow A: Upload a Document (Library Tab)

```
User uploads PDF (browser)
    │
    ▼
tabs/library_tab.py → render_library_tab()
    │  st.file_uploader() captures file bytes
    │
    ▼
core/library_manager.py → LibraryManager.upload_document()
    │  1. SHA-256 hash the bytes                    ← Deduplication key
    │  2. Check vault.db: document already exists?  ← Skip if yes
    │  3. Create vault/clients/default/library/{16hex}/ directory
    │  4. Write original.pdf to disk
    │  5. Create subdirs: pages/, tables/, xbrl/
    │  6. INSERT row into documents table (status='uploaded')
    │
    ▼
core/pdf_processor.py → extract_pdf_text()
    │  PyPDF2 reads each page → concatenates with [Page N] markers
    │  Result: raw_text.txt (full document text)
    │
    ▼
core/pdf_processor.py → intelligent_chunking()
    │  Pass 1: MarkdownHeaderTextSplitter (split at ##, ###, "Balance Sheet", etc.)
    │  Pass 2: RecursiveCharacterTextSplitter (enforce 2000 char / 200 overlap)
    │  Result: list of text strings
    │
    ▼
langchain_huggingface.HuggingFaceEmbeddings (all-MiniLM-L6-v2)
    │  Each chunk → 384-dimensional float32 vector
    │  CRITICAL: This model runs LOCALLY. No API call. No cost.
    │
    ▼
FAISS.from_texts() → FAISS index
    │  Stores (vector, text) pairs in memory, then:
    │  vectorstore.save_local("vault/.../faiss_index")
    │  Writes: faiss_index/index.faiss (binary), faiss_index/index.pkl (metadata)
    │
    ▼
library_manager.mark_embeddings_ready(doc_id)
    │  UPDATE documents SET status='ready', capabilities={embeddings:true}
    │
    ▼
UI shows document as "✅ Ready" in dropdown
```

### Flow B: Run Semantic Audit (Semantic Audit Tab)

```
User selects Doc A + Doc B, clicks "Run Audit"
    │
    ▼
app.py → tab3 block
    │  Calls: run_semantic_audit(txt1, txt2, provider, api_key, model, progress_cb)
    │  (txt1, txt2 = paths to raw_text.txt files for each document)
    │
    ▼
document_comparison_rag.py → run_semantic_audit()
    │  1. Read both raw_text.txt files
    │  2. Call core/audit_engine.py → extract_key_entities() for BOTH docs
    │     → LLM prompt: "Extract stock codes, amounts, dates, rules → return JSON"
    │     → Returns: {"stock_codes": [...], "dates": [...], ...}
    │  3. Call core/audit_engine.py → compare_entities() (no LLM, pure set math)
    │     → Flags: stock code mismatches, date mismatches, rule mismatches
    │  4. Split both docs into page sections (re.split on [Page N] markers)
    │  5. For each section pair (batched, CHUNK_BATCH_SIZE=10):
    │     → Call audit_engine.semantic_section_comparison()
    │        → LLM prompt (Error Detection or Variance YoY)
    │        → Returns JSON array of findings
    │        → Each finding → RiskItem dataclass
    │  6. Aggregate all RiskItems, sort by risk_level (CRITICAL first)
    │  7. Return results dict: {success, risk_items, token_counts, ...}
    │
    ▼
app.py → display_audit_results(results)
    │  Renders: summary table, expandable risk items, export button
    │
    ▼
app.py → auth_manager.db.log_usage(...)
    INSERT into usage_log (tokens, cost, model, operation, timestamp)
```

### Flow C: Ask Auditor (LangGraph Pipeline)

```
User types question → clicks send
    │
    ▼
app.py → tab4 block → core/agent_brain.py → process_query()
    │
    ▼
LangGraph agent_app.stream(inputs)  ← Runs the state machine
    │
    ├─── Node: route()
    │    │  LLM call: "Is this question about documents or general chat?"
    │    │  Uses with_structured_output(RouterSchema) → guaranteed JSON
    │    │  Result: intent = "audit" OR "general"
    │    │
    │    ├─── intent == "general" ──→ Node: generate_chat()
    │    │                                 LLM: conversational response
    │    │                                 → END
    │    │
    │    └─── intent == "audit" ──→ Node: retrieve()
    │                                    Load FAISS index from doc1_index path
    │                                    vectorstore.as_retriever(k=3)
    │                                    retriever.invoke(question) → top 3 chunks
    │                                    │
    │                                    ▼
    │                               Node: grade_documents()
    │                                    LLM: "Does this context answer the question? YES/NO"
    │                                    │
    │                          relevant ─┤─ irrelevant (and revision_count < 2)
    │                                    │         │
    │                                    │         ▼
    │                                    │    Node: transform_query()
    │                                    │         LLM: "Rewrite the query better"
    │                                    │         revision_count += 1
    │                                    │         → loops back to retrieve()
    │                                    ▼
    │                               Node: generate()
    │                                    LLM: "Answer using ONLY this context"
    │                                    → END
    │
    ▼
process_query() returns: {generation, intent, thinking, chat_history, tokens}
    │
    ▼
app.py renders: chat bubble + "Thinking Process" expander + "Route: audit" caption
```

---

## 6. Core Module Deep Dives

### 6.1 `app.py` — The Entry Point

**What it is:** Streamlit application shell. Think of it as `Program.cs` + a single controller with tab-based routing.

**Key lines explained:**
```python
# Line 15: MUST be the very first Streamlit call. Sets browser tab title + wide layout.
st.set_page_config(page_title="Enterprise Audit Platform", page_icon="🔬", layout="wide")

# Line 34: Hardcoded user ID. Multi-user support not yet implemented.
USER_ID = "dev_admin"

# Lines 37-46: _lib_doc_paths() converts new library format to old legacy format.
# The older tabs (Vector Compare, Semantic Audit) expect keys like "doc1_text"
# but LibraryManager.resolve_paths() returns keys like "text".
# This function is a translation layer between the two conventions.

# Lines 80-81: Managers are created on EVERY rerun. This is fine because they
# hold no in-memory state — they just wrap vault.db.
project_mgr = ProjectManager(db=auth_manager.db)
library_mgr = LibraryManager(db=auth_manager.db)

# Lines 84-94: Session state initialization. "if key not in" pattern is critical —
# if you just wrote `st.session_state.doc_paths = {...}` it would reset on every rerun.

# Lines 99-119: Tab creation. `SHOW_DEBUG_TABS=True` in config.py adds the Cost Center tab.
# st.tabs() returns tab context managers. You use `with tab_X:` to render into each tab.
```

**The `_resolve_key()` helper (line 123):**
Reads the API key from the encrypted vault for a given provider. Returns `"local"` for Ollama (no key needed).

### 6.2 `config.py` — Constants File

**Every constant and what it controls:**

```python
EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
# The HuggingFace model used to create vectors. MUST be the same at upload time and query time.
# Changing this invalidates ALL existing FAISS indexes. Rebuild required.

CHUNK_SIZE = 2000           # Max characters per chunk fed to the LLM context
CHUNK_OVERLAP = 200         # Characters of overlap between adjacent chunks (prevents cut-off context)

SUMMARY_MAX_CHARS = 50000   # Max chars used when generating document summaries
ENTITY_ANALYSIS_MAX_CHARS = 100000  # Max chars fed to entity extraction
SECTION_COMPARISON_MAX_CHARS = 4000 # Max chars per section in audit comparison

RETRIEVER_K = 3             # Number of chunks returned by FAISS similarity search
BM25_WEIGHT = 0.7           # Weight for BM25 (keyword) search (not yet live — planned)
FAISS_WEIGHT = 0.3          # Weight for FAISS (semantic) search (not yet live)

SHOW_DEBUG_TABS = True      # Set False for production deployment to hide Cost Center tab
DEFAULT_CLIENT_ID = "default"  # All docs stored under this client. Multi-tenancy: change this.

TOKEN_PRICING = {...}       # Cost table: (provider, model) → (input_$/1k, output_$/1k)
# Used by estimate_cost() to log approximate spend per API call.
```

### 6.3 `core/auth/database.py` — The Vault

**What it is:** All SQLite CRUD plus Fernet encryption for API keys. The `VaultDatabase` class is the single database access object. Think of it as a Repository pattern.

**Key design:**
```python
# Fernet encryption: API keys are NEVER stored in plaintext.
# The encryption key (TOKEN_ENC_KEY) is stored in .env
# and auto-generated on first run if missing.

# db._encrypt(text) → base64(AES-CBC(text))
# db._decrypt(token) → original text

# All credential reads/writes go through:
#   db.store_credential(user_id, provider, api_key)  → encrypts and upserts
#   db.get_credential(user_id, provider)             → decrypts and returns
```

**Tables managed:** `unified_credentials`, `projects`, `documents`, `comparisons`, `usage_log`

### 6.4 `core/auth/registry.py` — LLM Factory

**What it is:** Provider configuration + the `build_llm()` factory. This is where every LLM object is created.

```python
# PROVIDER_SPECS is a dict of provider configurations:
#   "alibaba": {
#       "langchain_class": "langchain_openai.ChatOpenAI",  ← uses OpenAI SDK (compatible endpoint)
#       "env_var": "DASHSCOPE_API_KEY",
#       "base_url": "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
#   }

# build_llm(provider, api_key, model) is the factory:
#   - Never called with raw HTTP. Always returns a LangChain ChatModel.
#   - Alibaba Qwen forces temperature >= 0.6 (required for Qwen 3 thinking mode)
#   - All providers EXCEPT Ollama require an API key.
```

**Why Alibaba uses the OpenAI SDK:** DashScope exposes an OpenAI-compatible REST endpoint. Same HTTP contract, different base URL and API key. No separate SDK needed.

### 6.5 `core/agent_brain.py` — The AI State Machine

**Architecture:** LangGraph StateGraph. Think of it as a C# `WorkflowFoundation` or a simple state machine with typed state.

**State object (AgentState TypedDict):**
```python
class AgentState(TypedDict):
    question: str           # The user's current question
    chat_history: List      # Previous HumanMessage/AIMessage objects (multi-turn memory)
    documents: List[str]    # Retrieved document chunks (set by retrieve node)
    generation: str         # The final answer (set by generate node)
    revision_count: int     # How many query rewrites have been tried
    grade: str              # 'relevant' or 'irrelevant' (set by grade node)
    intent: str             # 'audit' or 'general' (set by route node)
    thinking: str           # Router's reasoning (shown in UI expander)
```

**Node execution order (the state machine):**
```
route → route_by_intent decision:
    → "audit"   → retrieve → grade_documents → decide_after_grade decision:
                                  → "relevant"     → generate → END
                                  → "irrelevant"   → transform_query → retrieve (loop, max 2x)
    → "general" → generate_chat → END
```

**How `with_structured_output` works (RouterSchema):**
```python
# RouterSchema is a Pydantic model that defines the expected JSON shape.
# llm.with_structured_output(RouterSchema) tells LangChain to:
#   1. Add JSON schema to the system prompt
#   2. Parse the response into a RouterSchema object automatically
# This guarantees the router always returns {intent: "audit"|"general", reasoning: "..."}
# rather than a free-form string that might need regex parsing.
```

**The `/chat` override (line 112):**
If user types `/chat What is RAG?`, the router is bypassed and intent is forced to "general". Useful for testing or asking meta questions.

### 6.6 `core/audit_engine.py` — The Comparison Engine

**Three responsibilities:**

1. **`extract_key_entities(text)`** — sends doc text to LLM, gets back structured JSON of stock codes, financial amounts, dates, rules. Uses `_parse_json_object()` to extract JSON even if the LLM adds markdown fences.

2. **`compare_entities(source_entities, target_entities)`** — pure Python set math. No LLM call. Finds missing stock codes, dates, regulation numbers between two entity dicts.

3. **`semantic_section_comparison(source, target, ...)`** — the main comparison call. Sends one section pair to the LLM with either:
   - `_ERROR_DETECTION_PROMPT` — find logical errors and mistranslations
   - `_VARIANCE_PROMPT` — find year-over-year material changes
   Returns `List[RiskItem]`.

**`RiskItem` dataclass fields:**
```
risk_level:        CRITICAL / WARNING / INFO
category:          Financial / Entity / Translation / Logic / System Error
source_section:    Which section/page this was found in
source_text:       The original text (from Doc A)
target_text:       The mismatched text (from Doc B)
error_description: Human-readable description of the finding
correction_needed: What the auditor should do
confidence:        HIGH / MEDIUM / LOW
```

### 6.7 `core/library_manager.py` — Document Storage

**Content-addressed storage pattern:**
```python
def upload_document(file_bytes, filename, ...):
    file_hash = SHA256(file_bytes)      # e.g. "a3f4b2...c9d1e0"
    doc_id = file_hash[:16]             # First 16 hex chars = folder name

    # Deduplication: if hash already in DB and folder exists → return existing record
    if self.db.get_document_by_hash(client_id, file_hash):
        return existing_doc

    # New document: create folder, write PDF, create subdirs, INSERT to DB
    # Status starts at "uploaded". Pipeline changes it to "text_ready" then "ready".
```

**`resolve_paths(doc_id)` — the central path resolver:**
Given a 16-char doc_id, returns a dict of ALL expected artifact paths.
Any code that needs to find a file for a document calls this one function.
**Never construct vault paths by hand** — always call `resolve_paths()`.

**Document lifecycle states:**
```
"uploaded"   → PDF saved to disk, no text extracted yet
"text_ready" → raw_text.txt, chunks.json exist. No FAISS index yet.
"ready"      → FAISS index exists. Document is fully usable by all tabs.
"error"      → Something failed during processing. Check status message.
```

### 6.8 `core/pdf_processor.py` — PDF to Text

**Three extraction functions:**

```python
extract_pdf_text(pdf_file)
# Simple: PyPDF2 reads each page → joins with [Page N] markers
# Returns one big string. Used for audit/comparison text.

extract_pdf_text_with_sections(pdf_file)
# Same as above but ALSO returns a list of {page: N, content: "..."} dicts.
# Used when per-page granularity matters.

sections_from_text(text)
# Inverse: takes the [Page N] marked string → splits back into section list.
# Fallback to RecursiveCharacterTextSplitter if no markers found.
```

**`classify_page(pdf_path, page_num)` — Phase 8C auto-router:**
Uses PyMuPDF to inspect each page and decide whether to use a text model or vision model.
Rules: 2+ images → vision. Detected table structure → vision. Otherwise → text.
This saves ~5x cost on text-only pages.

**`intelligent_chunking(text)` — two-pass splitter:**
Pass 1: Split on markdown-style headers (`##`, `Balance Sheet`, `Board of Directors`).
Pass 2: Enforce 2000 char / 200 overlap max size.
Result: semantically coherent chunks that don't cut in the middle of a financial table.

### 6.9 `core/xbrl_engine.py` — XBRL Tagging

**The problem it solves:** Different companies label the same financial concept differently ("Revenue", "Turnover", "Net Sales" all mean the same XBRL concept `ifrs-full:Revenue`).

**The three-tier approach:**
```
Tier 1: Inject 20 core IFRS concepts into the LLM extraction prompt (~500 tokens, cheap)
        → Guides the LLM to use standard terminology when possible

Tier 2: (Future) Domain-specific overlay JSON (e.g., banking vs. insurance)

Tier 3: After LLM extraction, run rapidfuzz.process.extractOne() on all labels
        → Maps "Net Sales" → "ifrs-full:Revenue" (similarity threshold: 75)
        → ZERO API cost. Runs locally in milliseconds.
```

**`tag_line_items(items)`** — the main function:
Takes a list of `{label, value, unit, ...}` dicts extracted by the LLM.
Returns the same list with `xbrl_concept` field added to each item.

---

## 7. Database Schema (vault.db)

The file `vault.db` is a SQLite database in the project root. All tables auto-create on first run.

```sql
-- Encrypted API key storage
CREATE TABLE unified_credentials (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id          TEXT NOT NULL,       -- "dev_admin" (hardcoded for now)
    provider         TEXT NOT NULL,       -- "alibaba", "openai", "anthropic", etc.
    credential_type  TEXT NOT NULL,       -- "api_key"
    encrypted_payload TEXT NOT NULL,      -- Fernet-encrypted API key
    metadata         TEXT,               -- JSON blob (unused currently)
    is_active        BOOLEAN DEFAULT 1,
    updated_at       TEXT,
    UNIQUE(user_id, provider, credential_type)
);

-- Document library (V8 — one row per uploaded file)
CREATE TABLE documents (
    id              TEXT PRIMARY KEY,    -- First 16 hex of SHA-256 hash
    client_id       TEXT NOT NULL,       -- "default" (multi-tenancy ready)
    file_hash       TEXT NOT NULL,       -- Full SHA-256 hash (for deduplication)
    display_name    TEXT NOT NULL,       -- User-visible name (filename without ext)
    original_name   TEXT,               -- Original upload filename
    file_size       INTEGER,
    page_count      INTEGER DEFAULT 0,   -- Updated after text extraction
    doc_type        TEXT DEFAULT 'unknown',
    capabilities    TEXT,               -- JSON: {text:true, embeddings:true, pages_rendered:42, ...}
    disk_path       TEXT NOT NULL,       -- Absolute path to vault/{doc_id}/ folder
    status          TEXT DEFAULT 'uploaded',  -- uploaded|text_ready|ready|error
    created_at      TEXT,
    updated_at      TEXT
);

-- Legacy V6/V7 project pairs (kept for backward compatibility)
CREATE TABLE projects (
    id              TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    user_id         TEXT NOT NULL,
    doc1_filename   TEXT, doc1_hash TEXT,
    doc2_filename   TEXT, doc2_hash TEXT,
    created_at      TEXT,
    status          TEXT DEFAULT 'processing',
    disk_path       TEXT NOT NULL
);

-- Comparison records (lightweight A-vs-B tracking)
CREATE TABLE comparisons (
    id              TEXT PRIMARY KEY,    -- 12 hex chars
    client_id       TEXT NOT NULL,
    doc_a_id        TEXT NOT NULL,
    doc_b_id        TEXT NOT NULL,
    comparison_type TEXT DEFAULT 'visual',
    status          TEXT DEFAULT 'pending',  -- pending|complete
    results_path    TEXT,               -- Path to output file
    created_at      TEXT
);

-- Token usage ledger (every LLM API call)
CREATE TABLE usage_log (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id      TEXT,               -- UUID per browser session
    client_id       TEXT,
    document_id     TEXT,
    operation       TEXT,               -- "semantic_audit", "ask_auditor", "extract_tables"
    model_provider  TEXT,
    model_name      TEXT,
    input_tokens    INTEGER DEFAULT 0,
    output_tokens   INTEGER DEFAULT 0,
    estimated_cost  REAL DEFAULT 0.0,   -- USD
    created_at      TEXT
);
```

---

## 8. Configuration Reference (config.py)

### Parameters to tune for production

| Parameter | Current | Recommendation |
|-----------|---------|----------------|
| `SHOW_DEBUG_TABS` | `True` | Set `False` for production |
| `CHUNK_SIZE` | `2000` | Increase to `4000` for larger context windows |
| `PAGE_IMAGE_DPI` | `150` | Increase to `200` for sharper Visual Lab renders |
| `RETRIEVER_K` | `3` | Increase to `5` for more context, costs more tokens |
| `DEFAULT_CLIENT_ID` | `"default"` | Change per deployment for multi-client setup |

### Adding a new LLM provider

1. Add a new entry to `PROVIDER_SPECS` in `core/auth/registry.py`
2. Add a `build_llm()` case for it
3. Add pricing to `TOKEN_PRICING` in `config.py`
4. Add models to `MODEL_OPTIONS` in `config.py`
5. That's it — the rest of the app picks it up automatically via `auth_manager.render_tab_model_selector()`

---

## 9. Environment Setup — Get It Running

### Prerequisites
- Python 3.11+ (type hints used throughout: `dict | None`, `list[str]`)
- No Docker needed. Pure Python + SQLite.

### Step 1: Create virtual environment
```bash
cd v2_enterprise-audit-demo
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # Mac/Linux
```

### Step 2: Install dependencies
```bash
pip install -r requirements.txt
```

Missing from requirements.txt (install manually):
```bash
pip install langchain-huggingface sentence-transformers
pip install cryptography python-dotenv
pip install langchain-anthropic langchain-google-genai   # if using those providers
pip install rapidfuzz pymupdf                            # for XBRL + visual processing
```

### Step 3: Create .env file
Copy `.env.example` to `.env` and fill in:
```
DASHSCOPE_API_KEY=sk-xxxx    # Alibaba Qwen (primary provider)
OPENAI_API_KEY=sk-xxxx       # Optional
ANTHROPIC_API_KEY=sk-ant-xxx # Optional
GOOGLE_API_KEY=AIzaxxxx      # Optional
# TOKEN_ENC_KEY is auto-generated on first run — do NOT set this manually
```

### Step 4: Run the app
```bash
streamlit run app.py
```
App opens at `http://localhost:8501`

### Step 5: First-time workflow
1. Go to **Library tab** → Upload a PDF → wait for "✅ Ready"
2. Upload a second PDF
3. Go to **Semantic Audit** → select both docs → click "Run Audit"
4. Go to **Ask Auditor** → type "What is the total revenue?"

---

## 10. Key Concepts Glossary

### RAG (Retrieval-Augmented Generation)
Instead of asking the LLM "What is the revenue?" (it doesn't know your document), you:
1. Pre-process the document into searchable chunks
2. At query time, find the most relevant chunks (retrieval)
3. Feed ONLY those chunks to the LLM as context (augmentation)
4. LLM answers from the context, not from its training data (generation)

This ensures answers are grounded in your actual documents, not hallucinated.

### FAISS (Facebook AI Similarity Search)
A library for finding the most similar vectors in a large collection, extremely fast.

**In this system:**
- Each text chunk is converted to a 384-dimension float32 vector by `all-MiniLM-L6-v2`
- FAISS stores all vectors and does approximate nearest-neighbor search
- `retriever.invoke("total revenue")` converts the query to a vector, finds the 3 most similar chunk vectors, returns those chunks' text

**The `index.faiss` + `index.pkl` files:**
- `index.faiss` — the actual binary vector data (FAISS proprietary format)
- `index.pkl` — Python pickle of the LangChain metadata (maps vectors back to text chunks)
- `allow_dangerous_deserialization=True` is required because pickle can execute arbitrary Python. This is safe here since WE wrote the pkl file.

### LangGraph
A graph-based orchestration library for multi-step LLM workflows. Key concepts:
- **StateGraph** — the graph definition
- **Node** — a Python function that takes state dict, returns partial state update
- **Edge** — connection between nodes
- **Conditional Edge** — a function that decides which node to go to next
- **`.compile()`** — builds the runnable from the graph definition
- **`.stream(inputs)`** — runs the graph, yielding intermediate node outputs

### Fernet Encryption
Symmetric authenticated encryption. `Fernet(key).encrypt(data)` → token. `Fernet(key).decrypt(token)` → original data. The key is a URL-safe base64-encoded 32-byte random value. Stored in `.env` as `TOKEN_ENC_KEY`.

### HuggingFace Sentence Transformers
A pre-trained ML model (`all-MiniLM-L6-v2`) that converts text to a 384-dimensional semantic vector. "Similar meaning" text → vectors that are close together in vector space. Downloads ~80MB model to `~/.cache/huggingface/` on first run.

### Streamlit Session State
`st.session_state` is a dict-like object that persists across reruns for a single browser session. Think of it as `HttpSessionState` in ASP.NET. Keys initialized with `if "key" not in st.session_state:` to avoid resetting on every rerun.

---

## 11. Known Gotchas & Watch-Outs

### Critical
1. **FAISS index deserialization** — `allow_dangerous_deserialization=True` is intentional. The pkl file is written by our own code, so it's safe. Do NOT remove this flag without understanding why it exists.

2. **Embedding model consistency** — `EMBEDDING_MODEL` in config.py MUST match the model used when building the index. If you change it, you MUST delete all existing FAISS indexes and re-process all documents. The `faiss_index/` folder in each doc directory must be deleted.

3. **Qwen 3 temperature** — Alibaba's Qwen 3 thinking mode REQUIRES temperature >= 0.6. Temperature 0.0 will cause the API to error or produce garbled output. This is enforced in `registry.py:build_llm()`.

4. **Streamlit rerun model** — Every button click, selectbox change, or chat input causes a full Python rerun. Any variable set outside `st.session_state` is LOST on rerun. This is the #1 source of bugs for developers new to Streamlit.

5. **vault.db is the source of truth** — The `documents` table records which artifacts exist. If you manually delete files from `vault/`, the DB will still think they exist and the UI will show them as ready. Either delete via `library_manager.delete_document()` or do a DB+disk delete together.

### Non-Critical
6. **`document_comparison_rag.py`** — This is a legacy 660+ line monolith from V1. It's still imported in `app.py` for `run_semantic_audit()` and `render_comparison_tab()`. Refactoring it into `core/` is planned but not done.

7. **HuggingFace model download** — First run downloads `all-MiniLM-L6-v2` (~80MB) to `~/.cache/huggingface/`. On a cold machine with no internet, this will fail. For air-gapped deployment, pre-cache the model.

8. **SHOW_DEBUG_TABS = True in production** — Currently left on. The Cost Center tab exposes internal usage/token data. Turn off before any client demo.

9. **Token counting is approximate** — `estimate_cost()` uses `chars / 4` as a heuristic because DashScope does not return token counts in all response modes. Actual costs may differ by ±20%.

10. **`vault.db` WAL mode** — SQLite is configured with WAL (Write-Ahead Logging) for better concurrent read performance. Backup using SQLite dump, not file copy, while the app is running.

---

## 12. Suggested Next Steps

Based on reviewing the full codebase, here are the highest-impact improvements in priority order:

### Immediate (before any production deploy)
- [ ] Set `SHOW_DEBUG_TABS = False` in `config.py`
- [ ] Move `USER_ID = "dev_admin"` to `.env` or add proper auth
- [ ] Complete `requirements.txt` — add all missing packages (sentence-transformers, cryptography, rapidfuzz, pymupdf, langchain-huggingface)

### Short-term (1-2 weeks)
- [ ] **Refactor `document_comparison_rag.py`** — extract `run_semantic_audit()` and `render_comparison_tab()` into `core/audit_engine.py` and `tabs/` respectively. The monolith has duplicate logic that now lives properly in core modules.
- [ ] **Hybrid retrieval** — `BM25_WEIGHT` and `FAISS_WEIGHT` are configured but BM25 is not implemented. Add BM25Retriever from langchain-community and combine with `EnsembleRetriever`.
- [ ] **Real token counting** — Replace the `chars / 4` heuristic. DashScope returns usage in some modes; switch to streaming with `stream_usage=True`.

### Medium-term
- [ ] **Multi-client isolation** — `DEFAULT_CLIENT_ID = "default"` means everything shares one namespace. Parameterize `client_id` from session/auth.
- [ ] **Background processing** — Document upload currently blocks the UI during embedding generation. Use a background thread or Celery task queue.
- [ ] **Replace ProjectManager** — The V6/V7 pair-based `project_manager.py` is dead code for new users. Remove its DB table after migration is confirmed.

### Architecture note for the C# developer
The natural next evolution for this system is a **FastAPI backend + Streamlit or React frontend**. The `core/` modules are already UI-free (no Streamlit imports) precisely to make this split easy. `agent_brain.py`, `audit_engine.py`, and `library_manager.py` can be exposed as REST endpoints with minimal changes.

---

## Appendix: File Change Frequency Guide

| File | Change frequency | Why you'd change it |
|------|-----------------|---------------------|
| `config.py` | Often | Tuning parameters, adding providers/models |
| `core/auth/registry.py` | Often | Adding new LLM providers |
| `tabs/data_extraction_tab.py` | Often | Phase 8C is actively developed |
| `tabs/visual_audit_v7.py` | Often | Visual lab features in progress |
| `core/xbrl_engine.py` | Occasionally | Expanding XBRL concept dictionary |
| `core/agent_brain.py` | Rarely | Core pipeline is stable |
| `core/audit_engine.py` | Rarely | Prompts may need tuning |
| `core/auth/database.py` | Rarely | Schema migrations only |
| `app.py` | Rarely | Adding new tabs only |
| `document_comparison_rag.py` | Avoid | Legacy code — refactor instead |

---

*Document prepared March 2026. Codebase version: V8 / Phase 8C.*
