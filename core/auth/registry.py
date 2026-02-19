"""
Provider Registry — Model definitions and LLM factory.

Maps each provider to its LangChain class, default model, and config.
The `build_llm()` function is the ONLY place LLM objects are instantiated.
"""
import os

# ---------------------------------------------------------------------------
# Provider Specifications (from BYOK-02172026.md)
# ---------------------------------------------------------------------------
PROVIDER_SPECS = {
    "openai": {
        "label": "OpenAI",
        "langchain_class": "langchain_openai.ChatOpenAI",
        "env_var": "OPENAI_API_KEY",
        "default_model": "gpt-5.2",
        "models": [
            "gpt-5.2", "gpt-5.2-pro", "gpt-5-mini", "gpt-5-nano",
            "gpt-5.2-codex", "gpt-5.1-codex-max",
        ],
        "openai_compatible": False,
    },
    "anthropic": {
        "label": "Anthropic (Claude)",
        "langchain_class": "langchain_anthropic.ChatAnthropic",
        "env_var": "ANTHROPIC_API_KEY",
        "default_model": "claude-sonnet-4.5",
        "models": ["claude-opus-4.6", "claude-opus-4.5", "claude-sonnet-4.5"],
        "openai_compatible": False,
    },
    "google": {
        "label": "Google (Gemini)",
        "langchain_class": "langchain_google_genai.ChatGoogleGenerativeAI",
        "env_var": "GOOGLE_API_KEY",
        "default_model": "gemini-2.5-flash",
        "models": ["gemini-2.5-pro", "gemini-ultra-2.5", "gemini-2.5-flash"],
        "openai_compatible": False,
    },
    "deepseek": {
        "label": "DeepSeek",
        "langchain_class": "langchain_openai.ChatOpenAI",
        "env_var": "DEEPSEEK_API_KEY",
        "default_model": "deepseek-chat",
        "models": ["deepseek-reasoner", "deepseek-chat"],
        "openai_compatible": True,
        "base_url": "https://api.deepseek.com/v1",
    },
    "alibaba": {
        "label": "Alibaba (Qwen)",
        "langchain_class": "langchain_openai.ChatOpenAI",
        "env_var": "DASHSCOPE_API_KEY",
        "default_model": "qwen-max",
        "models": [
            "qwen-max", "qwen-plus", "qwen3-max",
            "qwen-vl-max", "qwen-vl-plus", "qwen2.5-72b-instruct",
        ],
        "openai_compatible": True,
        "base_url": "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
    },
    "local_ollama": {
        "label": "Local / Ollama",
        "langchain_class": "langchain_community.chat_models.ChatOllama",
        "env_var": None,
        "default_model": "llama3",
        "models": ["llama3", "mistral", "gemma2"],
        "openai_compatible": False,
    },
}


def get_all_models_flat(providers: set[str] | None = None) -> list[dict]:
    """Return a flat list of {provider, model, label} for UI dropdowns.

    Args:
        providers: If given, only include models from these provider keys.
    """
    out = []
    for provider_key, spec in PROVIDER_SPECS.items():
        if providers is not None and provider_key not in providers:
            continue
        for model in spec["models"]:
            out.append({
                "provider": provider_key,
                "model": model,
                "label": f"{spec['label']} — {model}",
            })
    return out


def get_model_spec(provider_key: str, model_id: str) -> dict:
    """Resolve endpoint settings for a specific provider + model combo."""
    spec = PROVIDER_SPECS.get(provider_key)
    if not spec:
        raise ValueError(f"Unknown provider: {provider_key!r}")
    return {
        "provider": provider_key,
        "model": model_id,
        "label": f"{spec['label']} — {model_id}",
        "base_url": spec.get("base_url"),
        "openai_compatible": spec.get("openai_compatible", False),
    }


# ---------------------------------------------------------------------------
# LLM Factory
# ---------------------------------------------------------------------------
def build_llm(provider: str, api_key: str | None = None,
              model: str | None = None, temperature: float = 0.0, **kwargs):
    """
    Instantiate and return a LangChain ChatModel for the given provider.

    This function does NOT touch the database — it just builds the object
    from the supplied key + provider spec.
    """
    spec = PROVIDER_SPECS.get(provider)
    if not spec:
        raise ValueError(f"Unknown provider: {provider!r}. "
                         f"Valid: {list(PROVIDER_SPECS.keys())}")

    model_name = model or spec["default_model"]

    # --- Local / Ollama (no API key needed) --------------------------------
    if provider == "local_ollama":
        from langchain_community.chat_models import ChatOllama
        return ChatOllama(model=model_name, temperature=temperature,
                          format="json", **kwargs)

    # Resolve API key: explicit arg → env var
    key = api_key or os.environ.get(spec["env_var"] or "", "")
    if not key:
        raise ValueError(
            f"No API key for {provider}. Pass api_key= or set "
            f"env var {spec['env_var']}."
        )

    # --- OpenAI-compatible providers (Alibaba, DeepSeek) -------------------
    if spec.get("openai_compatible"):
        from langchain_openai import ChatOpenAI
        # Qwen thinking mode needs temperature >= 0.6
        if provider == "alibaba" and temperature < 0.6:
            temperature = 0.6
        return ChatOpenAI(
            model=model_name,
            api_key=key,
            base_url=spec["base_url"],
            temperature=temperature,
            **kwargs,
        )

    # --- Native OpenAI -----------------------------------------------------
    if provider == "openai":
        from langchain_openai import ChatOpenAI
        return ChatOpenAI(model=model_name, api_key=key,
                          temperature=temperature, **kwargs)

    # --- Anthropic ---------------------------------------------------------
    if provider == "anthropic":
        from langchain_anthropic import ChatAnthropic
        return ChatAnthropic(model=model_name, anthropic_api_key=key,
                             temperature=temperature, **kwargs)

    # --- Google Gemini -----------------------------------------------------
    if provider == "google":
        from langchain_google_genai import ChatGoogleGenerativeAI
        return ChatGoogleGenerativeAI(model=model_name, google_api_key=key,
                                      temperature=temperature, **kwargs)

    raise ValueError(f"No LLM builder for provider: {provider!r}")

