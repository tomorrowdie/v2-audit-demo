"""
AuthManager — High-level facade for credential management and LLM creation.

Delegates:
  - Key storage/retrieval → VaultDatabase (database.py)
  - LLM instantiation     → build_llm()   (registry.py)
"""
import logging
import streamlit as st

from .database import VaultDatabase
from .registry import PROVIDER_SPECS, build_llm, get_all_models_flat, get_model_spec

logger = logging.getLogger(__name__)


class AuthManager:
    """Single entry point for BYOK credential management."""

    def __init__(self, db_path: str = "vault.db"):
        self.db = VaultDatabase(db_path)

    # -- Credential CRUD (thin wrappers) ------------------------------------

    def save_api_key(self, user_id: str, provider: str, key: str,
                     metadata: dict | None = None) -> None:
        """Store a simple API key (encrypted) for a provider."""
        self.db.save_credential(
            user_id=user_id,
            provider=provider,
            credential_type="api_key",
            payload={"key": key},
            metadata=metadata,
        )

    def get_api_key(self, user_id: str, provider: str) -> str | None:
        """Retrieve a decrypted API key. Returns None if not stored."""
        cred = self.db.get_credential(user_id, provider, "api_key")
        return cred["key"] if cred else None

    def save_oauth_app(self, user_id: str, provider: str,
                       client_id: str, client_secret: str) -> None:
        """Store OAuth client credentials (encrypted)."""
        self.db.save_credential(
            user_id=user_id,
            provider=provider,
            credential_type="oauth_app",
            payload={"client_id": client_id, "client_secret": client_secret},
        )

    def get_oauth_app(self, user_id: str, provider: str) -> dict | None:
        """Retrieve OAuth client credentials."""
        return self.db.get_credential(user_id, provider, "oauth_app")

    def delete_credential(self, user_id: str, provider: str,
                          credential_type: str = "api_key") -> None:
        """Soft-delete a credential."""
        self.db.delete_credential(user_id, provider, credential_type)

    def list_credentials(self, user_id: str) -> list[dict]:
        """List all active credentials (no secrets exposed)."""
        return self.db.list_credentials(user_id)

    def wipe_all(self, user_id: str) -> None:
        """Hard-delete ALL credentials for a user."""
        self.db.wipe_all(user_id)

    # -- Validation ---------------------------------------------------------

    def _validate_key(self, provider: str, api_key: str) -> tuple[bool, str]:
        """Test an API key by making a lightweight LLM call.

        Returns (success: bool, detail: str).
        """
        try:
            llm = build_llm(provider=provider, api_key=api_key)
            llm.invoke("Hi")
            return True, "OK"
        except Exception as e:
            logger.warning(f"Key validation failed for {provider}: {e}")
            return False, str(e)

    # -- LLM Factory (delegates to registry) --------------------------------

    def get_llm(self, user_id: str, provider: str,
                model: str | None = None, temperature: float = 0.0, **kwargs):
        """
        Build a ready-to-use LangChain ChatModel.

        Key resolution order:
          1. kwargs["api_key"] (explicit override)
          2. Database lookup for user_id + provider
          3. Environment variable fallback (handled inside build_llm)
        """
        api_key = kwargs.pop("api_key", None)
        if not api_key:
            api_key = self.get_api_key(user_id, provider)
        return build_llm(provider=provider, api_key=api_key,
                         model=model, temperature=temperature, **kwargs)

    # -- Streamlit UI -------------------------------------------------------

    def render_sidebar_key_manager(self, user_id: str) -> None:
        """Render a compact API key manager in the sidebar."""
        stored = {c["provider"] for c in self.list_credentials(user_id)}
        cloud_providers = {
            k: v for k, v in PROVIDER_SPECS.items() if k != "local_ollama"
        }

        # --- Status summary ---
        st.sidebar.subheader("🧠 Supported Models")
        badges = "  ".join(
            f"{'🟢' if k in stored else '⚪'} {v['label']}"
            for k, v in cloud_providers.items()
        )
        st.sidebar.markdown(f"**Connected Brains:** {badges}")

        # --- Compact action area ---
        provider_keys = list(cloud_providers.keys())
        selected = st.sidebar.selectbox(
            "Add / Edit Key for:",
            provider_keys,
            format_func=lambda k: cloud_providers[k]["label"],
            key="byok_provider_select",
        )

        existing = self.get_api_key(user_id, selected)
        if existing:
            masked = existing[:4] + "..." + existing[-4:]
            st.sidebar.success(f"Key stored: {masked}")

        new_key = st.sidebar.text_input(
            "API Key",
            type="password",
            key=f"byok_input_{selected}",
        )
        col_save, col_del = st.sidebar.columns(2)
        with col_save:
            if st.button("Save", key=f"byok_save_{selected}"):
                if not new_key.strip():
                    st.sidebar.warning("Key is empty.")
                else:
                    with st.spinner("Validating key..."):
                        ok, detail = self._validate_key(selected, new_key.strip())
                    if ok:
                        self.save_api_key(user_id, selected, new_key.strip())
                        st.toast("✅ Key verified & saved!")
                        st.rerun()
                    else:
                        st.sidebar.error(f"❌ Connection failed: {detail}")
        with col_del:
            if st.button("Delete", key=f"byok_del_{selected}"):
                self.delete_credential(user_id, selected)
                st.rerun()

        st.sidebar.caption("Keys are stored locally in `vault.db`.")

        # --- Panic button ---
        st.sidebar.divider()
        if st.sidebar.button("🗑️ Reset / Clear All Keys", key="byok_wipe_all"):
            self.wipe_all(user_id)
            st.session_state.clear()
            st.sidebar.warning("⚠️ Vault wiped. Restarting...")
            st.rerun()

    def render_tab_model_selector(self, user_id: str, tab_key: str) -> tuple[str, str]:
        """
        Render a model dropdown inside a tab. Returns (provider, model_name).

        Each tab gets its own independent selection via a unique tab_key.
        Only shows providers with a stored key (+ local_ollama always).
        """
        stored = {c["provider"] for c in self.list_credentials(user_id)}
        allowed = stored | {"local_ollama"}
        available = get_all_models_flat(providers=allowed)

        if not available:
            st.warning("No API keys configured. Add one in the sidebar.")
            return "local_ollama", "llama3"

        labels = [a["label"] for a in available]
        idx = st.selectbox(
            "Model",
            range(len(labels)),
            format_func=lambda i: labels[i],
            key=f"model_select_{tab_key}",
        )
        chosen = available[idx]
        return chosen["provider"], chosen["model"]
