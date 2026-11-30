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

import activity
import cloud_guard

from .base import Provider, ProviderError

# Shown in the model menu even before we can ask Anthropic for its list.
DEFAULT_MODELS = ["claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5"]


class AnthropicProvider(Provider):
    name = "anthropic"
    # Claude models can read far more at once than small local models.
    context_chars = 400_000

    def __init__(self, api_key: str | None):
        self.api_key = api_key
        self.notices: list[str] = []  # messages for the user after a reply (redactions, spending warnings)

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

        # Guard rail 1: today's spending cap (cloud_guard.py).
        try:
            cloud_guard.check_before_request()
        except cloud_guard.CapReached as e:
            raise ProviderError(str(e))

        # Guard rail 2: hide emails, phone numbers, keys, passwords... before they leave your Mac.
        red = cloud_guard.Redactor() if cloud_guard.redaction_on() else None
        if red:
            messages = [{**m, "content": red.redact(m["content"]) if isinstance(m["content"], str) else m["content"]} for m in messages]
            system = red.redact(system) if system else system
            if red.counts:
                self.notices.append(f"Lemur hid {red.summary()} before sending to Claude. Claude saw placeholders; you see the real text.")
                activity.log("safety", "Redacted before sending to cloud", red.summary())

        kwargs = {"model": model, "max_tokens": getattr(self, "max_reply_tokens", None) or 8192, "messages": messages}
        if system:
            kwargs["system"] = system
        final, sent_chars, got_chars = None, sum(len(str(m["content"])) for m in messages) + len(system or ""), 0
        try:
            async with client.messages.stream(**kwargs) as stream:
                async for text in stream.text_stream:
                    got_chars += len(text)
                    out = red.restore_stream(text) if red else text  # put real values back, on your Mac
                    if out:
                        yield out
                if red:
                    tail = red.restore_stream("", final=True)
                    if tail:
                        yield tail
                final = await stream.get_final_message()
        except anthropic.AuthenticationError:
            raise ProviderError("Claude rejected the API key. Check it in Settings.")
        except anthropic.APIError as e:
            raise ProviderError(f"Claude error: {e}")
        finally:
            # Count the cost. If the reply was cut short (you pressed Stop), estimate it
            # from the text length (about 4 characters per token), since it's still billed.
            if final is not None:
                warning = cloud_guard.record(model, final.usage.input_tokens, final.usage.output_tokens)
            else:
                warning = cloud_guard.record(model, sent_chars // 4, got_chars // 4) if got_chars else None
            if warning:
                self.notices.append(warning)
