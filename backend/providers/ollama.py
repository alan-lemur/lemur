"""
WHAT THIS FILE DOES:
Talks to Ollama, the free app that runs AI models locally on your Mac.

Ollama runs its own little server at http://localhost:11434. "localhost" means
"this same computer", so nothing leaves your Mac. We send it the conversation,
and it streams back the reply one small piece at a time.
"""

import json

import httpx

from .base import Provider, ProviderError

OLLAMA_URL = "http://localhost:11434"

# The model's "context window": how many tokens (about 4 characters each) it can
# read at once, counting instructions, files, the chat so far, and its reply.
# Ollama's default is small and it silently drops anything past it, so we raise it.
# 16,384 tokens uses roughly 1 GB of extra memory with the 7B model, which is fine on 16 GB.
NUM_CTX = 16384


class OllamaProvider(Provider):
    name = "ollama"
    # Leave room in the 16k window for the chat itself and the reply: files get ~10k tokens.
    context_chars = 40_000

    async def list_models(self) -> list[str]:
        """Ask Ollama which models you've downloaded (same as `ollama list`)."""
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                r = await client.get(f"{OLLAMA_URL}/api/tags")
                r.raise_for_status()
        except httpx.HTTPError:
            raise ProviderError(
                "Can't reach Ollama. Is the Ollama app running? (Look for the llama icon in your menu bar.)"
            )
        return [m["name"] for m in r.json().get("models", [])]

    async def stream_chat(self, model, messages, system=None):
        # Ollama accepts the system prompt as just another message at the start.
        full = ([{"role": "system", "content": system}] if system else []) + messages
        body = {"model": model, "messages": full, "stream": True, "options": {"num_ctx": NUM_CTX}}

        try:
            # timeout=None: big models can take a while to start answering.
            async with httpx.AsyncClient(timeout=None) as client:
                async with client.stream("POST", f"{OLLAMA_URL}/api/chat", json=body) as r:
                    if r.status_code == 404:
                        raise ProviderError(
                            f"Ollama doesn't have the model '{model}'. Download it with:  ollama pull {model}"
                        )
                    if r.status_code != 200:
                        text = (await r.aread()).decode(errors="ignore")
                        raise ProviderError(f"Ollama error ({r.status_code}): {text}")

                    # Ollama sends one JSON object per line, e.g.
                    # {"message": {"content": "Hel"}, "done": false}
                    async for line in r.aiter_lines():
                        if not line.strip():
                            continue
                        data = json.loads(line)
                        if "error" in data:
                            raise ProviderError(f"Ollama error: {data['error']}")
                        piece = data.get("message", {}).get("content", "")
                        if piece:
                            yield piece
                        if data.get("done"):
                            break
        except httpx.ConnectError:
            raise ProviderError(
                "Can't reach Ollama. Is the Ollama app running? (Look for the llama icon in your menu bar.)"
            )
