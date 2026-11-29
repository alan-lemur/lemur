"""
WHAT THIS FILE DOES:
The "model switchboard." Every part of the app (Chat, Code Builder, Assembly
Line) calls `get_active()` to find out which model to use, so switching models
in Settings changes the "brain" everywhere at once.
"""

import database

from .anthropic_provider import AnthropicProvider
from .base import Provider, ProviderError
from .ollama import OllamaProvider

# What the app uses before you change anything in Settings.
DEFAULT_PROVIDER = "ollama"
DEFAULT_MODEL = "qwen2.5-coder:7b"


def get_provider(name: str) -> Provider:
    """Build the provider object for a name like 'ollama' or 'anthropic'."""
    if name == "anthropic":
        return AnthropicProvider(database.get_setting("anthropic_api_key"))
    return OllamaProvider()


def get_active() -> tuple[Provider, str]:
    """Return (provider, model name) for whatever is selected in Settings."""
    name = database.get_setting("active_provider", DEFAULT_PROVIDER)
    model = database.get_setting("active_model", DEFAULT_MODEL)
    return get_provider(name), model


__all__ = ["get_provider", "get_active", "ProviderError", "DEFAULT_MODEL", "DEFAULT_PROVIDER"]
