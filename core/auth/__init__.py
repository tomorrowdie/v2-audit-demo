"""
core.auth — Unified BYOK Authentication Module.

Usage:
    from core.auth import auth_manager
    auth_manager.render_sidebar_key_manager(user_id="dev_admin")
    llm = auth_manager.get_llm("dev_admin", provider="alibaba", model="qwen-max")
"""
from .auth_manager import AuthManager
from .registry import PROVIDER_SPECS, build_llm

auth_manager = AuthManager()

__all__ = ["auth_manager", "AuthManager", "PROVIDER_SPECS", "build_llm"]
