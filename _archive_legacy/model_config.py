"""
Model Configuration Factory
Phase 1: Cloud APIs (Claude/Gemini)
Phase 2: Local Ollama models
Phase 3: Alibaba Cloud (Qwen) via OpenAI-Compatible Endpoint

V2 Change: Qwen models now use ChatOpenAI pointed at DashScope's
OpenAI-compatible endpoint. This fixes with_structured_output() which
is broken in ChatTongyi (LangChain issue #30838).
"""
import os
from langchain_community.chat_models import ChatOllama

# --- Provider Imports ---
# 1. Google
try:
    from langchain_google_genai import ChatGoogleGenerativeAI
    GOOGLE_AVAILABLE = True
except ImportError:
    GOOGLE_AVAILABLE = False

# 2. OpenAI-Compatible (for DashScope endpoint)
try:
    from langchain_openai import ChatOpenAI
    OPENAI_AVAILABLE = True
except ImportError:
    OPENAI_AVAILABLE = False

# 3. Alibaba (legacy ChatTongyi - kept as fallback)
try:
    from langchain_community.chat_models.tongyi import ChatTongyi
    ALIBABA_AVAILABLE = True
except ImportError:
    try:
        from langchain_community.chat_models import ChatTongyi
        ALIBABA_AVAILABLE = True
    except ImportError:
        ALIBABA_AVAILABLE = False

from config import DASHSCOPE_BASE_URL, QWEN_THINKING_TEMPERATURE


def get_llm(
    use_local=True,
    local_model="llama3",
    api_key=None,
    cloud_model_name="qwen-max",
    temperature=None,
    use_openai_compatible=None,
):
    """
    Factory function with Dynamic Model Selection.

    PRIORITY:
    1. Local Ollama (if use_local=True)
    2. Alibaba Qwen via OpenAI-Compatible endpoint (if 'qwen' in model name)
    3. Google Gemini (if 'gemini' in model name)

    Args:
        temperature: Override temperature. None = model-appropriate default.
            Qwen 3 default: 0.6 (thinking-safe). Gemini/others: 0.
        use_openai_compatible: Force OpenAI-compatible mode for Qwen.
            None = auto (True if langchain-openai installed, else ChatTongyi fallback).
    """

    # 1. Local Mode
    if use_local:
        print(f"[LOCAL] Using Local Ollama Model: {local_model}")
        return ChatOllama(model=local_model, temperature=0, format="json")

    # 2. Alibaba Cloud (Qwen) - prefer OpenAI-compatible endpoint
    if "qwen" in cloud_model_name.lower():
        das_key = api_key or os.getenv("DASHSCOPE_API_KEY")

        if not das_key:
            print("[ERROR] Missing Alibaba API Key. Please enter it in the sidebar.")
            return None

        # Vision model note
        if "vl" in cloud_model_name.lower():
            print(f"[CLOUD] Using Alibaba Qwen VISION Model: {cloud_model_name}")
            print("[NOTE] Vision/image input routing not yet implemented - text mode only.")
        else:
            print(f"[CLOUD] Using Alibaba Qwen Model: {cloud_model_name}")

        # Default temperature for Qwen 3: 0.6 (safe for thinking mode)
        final_temp = temperature if temperature is not None else QWEN_THINKING_TEMPERATURE

        # Prefer OpenAI-compatible endpoint (fixes with_structured_output)
        should_use_openai = use_openai_compatible if use_openai_compatible is not None else OPENAI_AVAILABLE

        if should_use_openai and OPENAI_AVAILABLE:
            print(f"[CLOUD] Using OpenAI-compatible endpoint: {DASHSCOPE_BASE_URL}")
            return ChatOpenAI(
                model=cloud_model_name,
                api_key=das_key,
                base_url=DASHSCOPE_BASE_URL,
                temperature=final_temp,
            )

        # Fallback to ChatTongyi
        if ALIBABA_AVAILABLE:
            print("[CLOUD] Falling back to ChatTongyi (structured output may be limited)")
            return ChatTongyi(
                model=cloud_model_name,
                dashscope_api_key=das_key,
                temperature=final_temp,
            )

        print("[ERROR] Neither langchain-openai nor dashscope installed for Qwen support.")
        return None

    # 3. Google Cloud (Gemini)
    if GOOGLE_AVAILABLE and "gemini" in cloud_model_name.lower():
        final_key = api_key or os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")

        if final_key:
            final_temp = temperature if temperature is not None else 0
            print(f"[CLOUD] Using Google Cloud Model: {cloud_model_name}")
            return ChatGoogleGenerativeAI(
                model=cloud_model_name,
                google_api_key=final_key,
                temperature=final_temp,
            )

    print(f"[WARNING] No suitable cloud provider found for {cloud_model_name}. Falling back to Ollama.")
    return ChatOllama(model=local_model, temperature=0, format="json")
