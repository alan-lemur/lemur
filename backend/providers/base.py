"""
WHAT THIS FILE DOES:
Defines what every "model provider" must be able to do.

A "provider" is a place an AI model comes from: Ollama (runs on your Mac) or
Anthropic (Claude, in the cloud). By making every provider follow the same
shape, the rest of the app never has to care which one is active. It just says
"stream me a reply" and the provider handles the details.

If you know a bit of Java: this is like an interface or abstract class.
"""

from typing import AsyncIterator


class ProviderError(Exception):
    """Raised when a provider can't do its job, with a friendly message for the user."""


class Provider:
    # Short id used in settings, e.g. "ollama" or "anthropic".
    name: str = "base"

    # Roughly how many characters of attached files this provider's models can read
    # at once (about 4 characters = 1 "token", the unit models read text in).
    context_chars: int = 40_000

    async def list_models(self) -> list[str]:
        """Return the names of models this provider can use right now."""
        raise NotImplementedError

    async def stream_chat(self, model: str, messages: list[dict], system: str | None = None) -> AsyncIterator[str]:
        """Send the conversation to the model and yield the reply piece by piece.

        `messages` looks like: [{"role": "user", "content": "hi"}, {"role": "assistant", ...}]
        "yield" means: hand back one small chunk of text at a time, as soon as it
        arrives, which is what makes the reply appear to "type itself" on screen.
        """
        raise NotImplementedError
        yield  # (never runs; just tells Python this is a generator)
