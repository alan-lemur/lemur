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
# You choose the size in Settings → AI memory ("context_window" setting):
#   "8192"  - Standard: fastest, least memory
#   "16384" - Large (default): ~1 GB extra memory with a 7B model
#   "max"   - Maximum: as much as the model supports (32,768 for qwen2.5-coder), ~2 GB extra
# Bigger = the AI can read more of your files and chat at once, but answers start slower.
NUM_CTX = 16384
CONTEXT_CHOICES = ("8192", "16384", "max")
_model_max: dict[str, int] = {}


def model_max_context(model: str) -> int:
    """The largest context window a model supports (from Ollama), remembered after asking once."""
    if model not in _model_max:
        try:
            r = httpx.post(f"{OLLAMA_URL}/api/show", json={"model": model}, timeout=3)
            info = r.json().get("model_info", {}) if r.status_code == 200 else {}
            sizes = [v for k, v in info.items() if k.endswith(".context_length") and isinstance(v, int)]
            _model_max[model] = sizes[0] if sizes else 8192
        except (httpx.HTTPError, ValueError):
            return NUM_CTX  # Ollama not reachable right now: don't remember a guess
    return _model_max[model]


def chosen_context(model: str | None) -> int:
    """The context window to use: your Settings choice, capped at what the model supports."""
    import database  # (here to avoid a circular import)

    choice = database.get_setting("context_window", "16384")
    if not model:
        return NUM_CTX
    limit = model_max_context(model)
    wanted = limit if choice == "max" else int(choice) if choice in CONTEXT_CHOICES else NUM_CTX
    return max(2048, min(wanted, limit))


class OllamaProvider(Provider):
    name = "ollama"

    def __init__(self, model: str | None = None):
        self.num_ctx = chosen_context(model)
        # Files get about 65% of the window; the rest is for instructions, the chat so far,
        # and the reply. ~4 characters per token. (16k window -> ~42,000 characters of files.)
        self.context_chars = int(self.num_ctx * 0.65 * 4)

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
        # Leave out "embedding" models (like nomic-embed-text, used to search big documents):
        # they turn text into numbers and can't chat.
        return [m["name"] for m in r.json().get("models", []) if "embed" not in m["name"].lower()]

    async def stream_chat(self, model, messages, system=None):
        # Ollama accepts the system prompt as just another message at the start.
        full = ([{"role": "system", "content": system}] if system else []) + messages
        # logprobs: Ollama also reports how sure the model was of each word (confidence.py).
        options = {"num_ctx": self.num_ctx}
        if getattr(self, "max_reply_tokens", None):
            options["num_predict"] = self.max_reply_tokens  # quick answers (quick.py) are kept short
        body = {"model": model, "messages": full, "stream": True, "logprobs": True, "top_logprobs": 1, "options": options}
        # [(word piece, log probability of the model's TOP choice at that point)] for this reply.
        # The top choice says how sure the model was, whatever word the random sampling then picked.
        self.token_logprobs = []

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
                        for x in data.get("logprobs") or []:
                            top = (x.get("top_logprobs") or [x])[0]
                            if "logprob" in top:
                                self.token_logprobs.append((x.get("token", ""), top["logprob"]))
                        piece = data.get("message", {}).get("content", "")
                        if piece:
                            yield piece
                        if data.get("done"):
                            break
        except httpx.ConnectError:
            raise ProviderError(
                "Can't reach Ollama. Is the Ollama app running? (Look for the llama icon in your menu bar.)"
            )
