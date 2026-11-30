"""
WHAT THIS FILE DOES:
The Settings API: lets the browser see and change which AI model is active,
and save an optional Claude API key.

  GET /api/settings  -> current provider, model, and whether a Claude key is saved
  PUT /api/settings  -> change any of those
  GET /api/models    -> every model you can pick, grouped by provider
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import activity
import chain
import cloud_guard
import database
import secrets_store
import providers

router = APIRouter(prefix="/api", tags=["settings"])


class SettingsUpdate(BaseModel):
    # Every field is optional, so the browser can change just one thing at a time.
    active_provider: str | None = None
    active_model: str | None = None
    anthropic_api_key: str | None = None  # send "" to remove the key
    chain_max_steps: int | None = None     # Assembly Line limits (see chain.py)
    chain_max_minutes: int | None = None
    cloud_daily_cap: float | None = None   # dollars per day for Claude (cloud_guard.py)
    cloud_redaction: bool | None = None    # hide emails/keys/... before sending to Claude
    menu_bar_mode: bool | None = None      # closing the window keeps Lemur running in the menu bar
    context_window: str | None = None      # "8192", "16384" or "max" (providers/ollama.py)
    quick_answers: bool | None = None      # short, code-free answers to simple questions (quick.py)
    lock_on_close: bool | None = None      # ...and asks for the password when you open it again


def current_settings():
    return {
        "active_provider": database.get_setting("active_provider", providers.DEFAULT_PROVIDER),
        "active_model": database.get_setting("active_model", providers.DEFAULT_MODEL),
        # We never send the key itself back to the browser, only whether one exists.
        "has_anthropic_key": bool(secrets_store.get_api_key()),
        "key_storage": secrets_store.where_stored(),  # "keychain" (or "file" as a fallback)
        **chain.limits(),
        "cloud": cloud_guard.status(),  # today's estimated Claude spending, cap, redaction on/off
        # The Lemur app (desktop/launcher.py) reads these when you close its window.
        "menu_bar_mode": database.get_setting("menu_bar_mode", "on") != "off",
        "lock_on_close": database.get_setting("lock_on_close", "on") != "off",
        "context_window": _context_info(),
        "quick_answers": database.get_setting("quick_answers", "on") != "off",
    }


def _context_info() -> dict:
    """Your AI-memory choice, and what it means for the model in use right now."""
    from providers.ollama import OllamaProvider, model_max_context

    model = database.get_setting("active_model", providers.DEFAULT_MODEL)
    local = database.get_setting("active_provider", providers.DEFAULT_PROVIDER) == "ollama"
    info = {"choice": database.get_setting("context_window", "16384"), "local": local, "model": model}
    if local:
        p = OllamaProvider(model)
        info.update(tokens=p.num_ctx, model_max=model_max_context(model), file_chars=p.context_chars)
    return info


@router.get("/settings")
def get_settings():
    return current_settings()


@router.put("/settings")
def update_settings(body: SettingsUpdate):
    if body.active_provider is not None or body.active_model is not None:
        activity.log("data", "Active model changed", f"{body.active_provider or ''} {body.active_model or ''}".strip())
    if body.anthropic_api_key is not None:
        activity.log("security", "Claude API key " + ("saved" if body.anthropic_api_key.strip() else "removed"))
    for key, value, top in (("chain_max_steps", body.chain_max_steps, 500), ("chain_max_minutes", body.chain_max_minutes, 240)):
        if value is not None:
            database.set_setting(key, str(max(1, min(value, top))))
            activity.log("canvas", "Assembly Line limit changed", f"{key} = {max(1, min(value, top))}")
    if body.cloud_daily_cap is not None:
        cap = max(0.01, min(body.cloud_daily_cap, 1000))
        database.set_setting("cloud_daily_cap", f"{cap:.2f}")
        activity.log("safety", "Daily cloud limit changed", f"${cap:.2f} per day")
    if body.cloud_redaction is not None:
        database.set_setting("cloud_redaction", "on" if body.cloud_redaction else "off")
        activity.log("safety", "Redaction before cloud turned " + ("ON" if body.cloud_redaction else "OFF"))
    if body.context_window is not None:
        from providers.ollama import CONTEXT_CHOICES

        if body.context_window not in CONTEXT_CHOICES:
            raise HTTPException(400, "Choose 8192, 16384 or max.")
        database.set_setting("context_window", body.context_window)
        activity.log("data", "AI memory (context window) changed", body.context_window)
    if body.quick_answers is not None:
        database.set_setting("quick_answers", "on" if body.quick_answers else "off")
        activity.log("data", "Quick answers for simple questions turned " + ("ON" if body.quick_answers else "OFF"))
    if body.menu_bar_mode is not None:
        database.set_setting("menu_bar_mode", "on" if body.menu_bar_mode else "off")
        activity.log("data", "Keep running in the menu bar turned " + ("ON" if body.menu_bar_mode else "OFF"))
    if body.lock_on_close is not None:
        database.set_setting("lock_on_close", "on" if body.lock_on_close else "off")
        activity.log("security", "Password when reopening from the menu bar turned " + ("ON" if body.lock_on_close else "OFF"),
                     status="" if body.lock_on_close else "weaker")
    if body.active_provider is not None:
        database.set_setting("active_provider", body.active_provider)
    if body.active_model is not None:
        database.set_setting("active_model", body.active_model)
    if body.anthropic_api_key is not None:
        try:
            secrets_store.set_api_key(body.anthropic_api_key)  # macOS Keychain, never the database
        except secrets_store.SecretError as e:
            raise HTTPException(400, str(e))
    return current_settings()


@router.get("/models")
async def list_models():
    """Ask every provider what it has. If one is unavailable, include the reason."""
    result = {}
    for name in ["ollama", "anthropic"]:
        try:
            result[name] = {"models": await providers.get_provider(name).list_models(), "error": None}
        except providers.ProviderError as e:
            result[name] = {"models": [], "error": str(e)}
    return result
