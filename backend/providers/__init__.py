"""
WHAT THIS FILE DOES:
The "model switchboard." Every part of the app (Chat, Code Builder, Assembly
Line) calls `get_active()` to find out which model to use, so switching models
in Settings changes the "brain" everywhere at once.
"""

import database
import secrets_store

from .anthropic_provider import AnthropicProvider
from .base import Provider, ProviderError
from .ollama import OllamaProvider

# What the app uses before you change anything in Settings.
DEFAULT_PROVIDER = "ollama"
DEFAULT_MODEL = "qwen2.5-coder:7b"


class _BlockedCloud(Provider):
    """Stands in for Claude while Safe mode is on: refuses politely instead of going online."""
    name = "anthropic"
    blocked = True  # the Activity log uses this to say "blocked" instead of "sent"
    context_chars = 400_000
    MESSAGE = "Safe mode is on, so cloud models (Claude) are turned off. Pick a local model, or turn Safe mode off in Settings."

    async def list_models(self):
        raise ProviderError(self.MESSAGE)

    async def stream_chat(self, model, messages, system=None):
        raise ProviderError(self.MESSAGE)
        yield  # (makes this an async generator, like the real providers)


def get_provider(name: str, model: str | None = None) -> Provider:
    """Build the provider object for a name like 'ollama' or 'anthropic'.
    (Knowing the model lets Ollama use the right context window size.)"""
    if name == "anthropic" and database.get_setting("safe_mode") == "on":
        return _BlockedCloud()
    if name == "anthropic":
        return AnthropicProvider(secrets_store.get_api_key())  # from the macOS Keychain
    return OllamaProvider(model)


def get_active() -> tuple[Provider, str]:
    """Return (provider, model name) for whatever is selected in Settings."""
    name = database.get_setting("active_provider", DEFAULT_PROVIDER)
    model = database.get_setting("active_model", DEFAULT_MODEL)
    return get_provider(name, model), model


__all__ = ["get_provider", "get_active", "ProviderError", "DEFAULT_MODEL", "DEFAULT_PROVIDER"]
