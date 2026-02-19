"""
Centralized Configuration for RAG Semantic Audit
Single source of truth for all magic numbers, model settings, and paths.

V8 additions:
  - SHOW_DEBUG_TABS: toggle Developer Mode (shows all tabs vs. production subset)
  - VAULT_LIBRARY_PATH: per-client document library root
  - TOKEN_PRICING: cost estimation per provider/model
"""
import os
from dotenv import load_dotenv

load_dotenv()

# --- Embedding Model (MUST match everywhere or FAISS breaks) ---
EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
EMBEDDING_DEVICE = "cpu"
NORMALIZE_EMBEDDINGS = True

# --- Chunking ---
CHUNK_SIZE = 2000
CHUNK_OVERLAP = 200

# --- Text Limits ---
SUMMARY_MAX_CHARS = 50000
CHUNK_CONTEXT_MAX_CHARS = 5000
ENTITY_ANALYSIS_MAX_CHARS = 100000
SECTION_COMPARISON_MAX_CHARS = 4000

# --- RAG Retrieval ---
RETRIEVER_K = 3
BM25_WEIGHT = 0.7
FAISS_WEIGHT = 0.3

# --- Batch Processing (fixes N+1 API problem) ---
CHUNK_BATCH_SIZE = 10

# --- V7: Page-Aware Visual Audit ---
PAGE_IMAGE_DPI = 150            # Default render resolution (150=fast, 200=sharp, 300=print)
PAGE_IMAGE_FORMAT = "png"       # Output format for page thumbnails
PAGE_RENDER_BATCH_SIZE = 50     # Max pages per render pass (memory safety for large PDFs)

# --- Storage ---
VECTOR_STORE_DIR = "."  # current working directory
DOC1_STORE_NAME = "comparison_doc1"
DOC2_STORE_NAME = "comparison_doc2"

_BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# V6/V7 pair-based projects (legacy — kept for migration compatibility)
VAULT_PROJECTS_DIR = os.path.join(_BASE_DIR, "vault", "projects")

# V8: Client-isolated document library
# Each client gets: vault/clients/{client_id}/library/{doc_id}/
VAULT_CLIENTS_DIR = os.path.join(_BASE_DIR, "vault", "clients")
DEFAULT_CLIENT_ID = "default"
VAULT_LIBRARY_PATH = os.path.join(VAULT_CLIENTS_DIR, DEFAULT_CLIENT_ID, "library")

def get_store_path(store_name: str) -> str:
    return os.path.join(VECTOR_STORE_DIR, f"comparison_{store_name}")

def get_text_path(store_name: str) -> str:
    return os.path.join(VECTOR_STORE_DIR, f"comparison_{store_name}_text.txt")

def get_summary_path(store_name: str) -> str:
    return os.path.join(VECTOR_STORE_DIR, f"comparison_{store_name}_summary.txt")

# --- LLM Defaults ---
DEFAULT_LOCAL_MODEL = "llama3"
DEFAULT_CLOUD_MODEL = "qwen-max"  # Default to their flagship
LLM_TEMPERATURE = 0

# --- DashScope OpenAI-Compatible Endpoint ---
DASHSCOPE_BASE_URL = "https://dashscope-intl.aliyuncs.com/compatible-mode/v1"

# --- Qwen 3 Thinking Mode ---
QWEN_THINKING_TEMPERATURE = 0.6  # Required for thinking mode (never 0.0)
QWEN_DEFAULT_TEMPERATURE = 0.7   # Non-thinking mode default

# --- Agent Settings ---
AGENT_MAX_RETRIES = 2
AGENT_RETRIEVER_K = 3

# --- V8: Developer / Production Mode Toggle ---
# True  → show ALL tabs (0–7): legacy, library, XBRL lab, cost center
# False → production subset: Tab 0 (Library) + Tab 5 (Visual Lab) only
SHOW_DEBUG_TABS = True

# --- V8: Token Pricing Table (USD per 1k tokens, input / output) ---
# Used by UsageLedger to estimate costs per API call.
TOKEN_PRICING: dict[tuple[str, str], tuple[float, float]] = {
    # (provider_id, model_name): (input_price_per_1k, output_price_per_1k)
    ("alibaba_qwen", "qwen-max"):           (0.0160, 0.0640),
    ("alibaba_qwen", "qwen3-max"):          (0.0160, 0.0640),
    ("alibaba_qwen", "qwen-plus"):          (0.0040, 0.0120),
    ("alibaba_qwen", "qwen2.5-72b-instruct"): (0.0060, 0.0180),
    ("alibaba_qwen", "qwen-vl-max"):        (0.0210, 0.0840),  # vision surcharge
    ("alibaba_qwen", "qwen-vl-plus"):       (0.0080, 0.0240),
    ("openai", "gpt-4o"):                   (0.0025, 0.0100),
    ("openai", "gpt-4"):                    (0.0300, 0.0600),
    ("openai", "gpt-3.5-turbo"):            (0.0005, 0.0015),
    ("anthropic", "claude-3-5-sonnet-20240620"): (0.0030, 0.0150),
    ("anthropic", "claude-3-opus-20240229"):     (0.0150, 0.0750),
    ("google", "gemini-2.0-flash"):         (0.0000, 0.0000),  # free tier
    ("google", "gemini-1.5-pro"):           (0.0035, 0.0105),
    # Fallback for unknown models
    ("_default", "_default"):              (0.0100, 0.0300),
}

def estimate_cost(provider: str, model: str, input_tokens: int, output_tokens: int) -> float:
    """Return estimated USD cost for a single API call."""
    key = (provider, model)
    prices = TOKEN_PRICING.get(key) or TOKEN_PRICING.get(("_default", "_default"))
    input_cost  = (input_tokens  / 1000) * prices[0]
    output_cost = (output_tokens / 1000) * prices[1]
    return round(input_cost + output_cost, 6)

# --- Model Options (for UI dropdowns) ---
MODEL_OPTIONS = {
    # Alibaba Qwen 3 Series (confirmed access 2026-02-16)
    "Alibaba Qwen (Reasoning)": [
        "qwen-max",              # Primary - aliases to flagship (Recommended)
        "qwen3-max",             # Specific Qwen 3 flagship from Dashboard
        "qwen2.5-72b-instruct",  # Open Source fallback
    ],
    "Alibaba Qwen (Vision)": [
        "qwen-vl-max",           # Primary - For Table Stitching / Financial Layout
        "qwen-vl-plus",          # Backup
    ],
    "Gemini": ["gemini-2.0-flash", "gemini-1.5-pro"],
    "Claude": ["claude-3-5-sonnet-20240620", "claude-3-opus-20240229"],
    "Local/Ollama": ["llama3", "mistral", "gemma2"],
}