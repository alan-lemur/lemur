"""
WHAT THIS FILE DOES:
Talks to Claude (Anthropic's cloud models). This is OPTIONAL: it only works
after you paste an API key in Settings.

An "API key" is like a password that lets a program use a paid online service
on your account. It's stored only on your Mac, in data/workspace.db.

(The file is named anthropic_provider.py, not anthropic.py, so it doesn't clash
with the official `anthropic` library we import below.)
"""

import anthropic

from .base import Provider, ProviderError

# Shown in the model menu even before we can ask Anthropic for its list.
DEFAULT_MODELS = ["claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5"]


class AnthropicProvider(Provider):
    name = "anthropic"
    # Claude models can read far more at once than small local models.
    context_chars = 400_000

    def __init__(self, api_key: str | None):
        self.api_key = api_key

    def _client(self):
        if not self.api_key:
            raise ProviderError("No Claude API key yet. Add one in Settings to use Claude.")
        return anthropic.AsyncAnthropic(api_key=self.api_key)

    async def list_models(self) -> list[str]:
        if not self.api_key:
            return []
        try:
            page = await self._client().models.list(limit=50)
            names = [m.id for m in page.data]
            return names or DEFAULT_MODELS
        except Exception:
            # If the list call fails for any reason, still offer the usual models.
            return DEFAULT_MODELS

    async def stream_chat(self, model, messages, system=None):
        client = self._client()
        kwargs = {"model": model, "max_tokens": 8192, "messages": messages}
        if system:
            kwargs["system"] = system
        try:
            async with client.messages.stream(**kwargs) as stream:
                async for text in stream.text_stream:
                    yield text
        except anthropic.AuthenticationError:
            raise ProviderError("Claude rejected the API key. Check it in Settings.")
        except anthropic.APIError as e:
            raise ProviderError(f"Claude error: {e}")
