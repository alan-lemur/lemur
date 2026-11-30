"""
WHAT THIS FILE DOES:
Guard rails for CLOUD models (Claude), which cost money and send text off your Mac.

1. DAILY SPENDING CAP
   Every Claude reply reports how many "tokens" (word pieces) it read and wrote.
   We multiply those by the price list below to estimate the cost and add it to
   today's total. You set a daily cap in Settings (default $2.00):
     - at 80% of the cap, Lemur warns you,
     - at 100%, Claude requests are refused until tomorrow (local models still work).
   It's an ESTIMATE from Anthropic's published prices; your real bill is on
   console.anthropic.com. One reply can overshoot a little, since we can only
   check BEFORE each request.

2. REDACTION (on by default; Settings can turn it off)
   Before anything goes to Claude, emails, phone numbers, API keys/tokens,
   passwords, private keys, and card numbers are swapped for placeholders like
   [[EMAIL_1]]. Claude never sees the real values. When its reply comes back
   using a placeholder, Lemur swaps the real value back in ON YOUR MAC, so what
   you see (and files Code Builder writes) contain the real text.
"""

import re
import time

import activity
import database

# Price per 1 million tokens, in US dollars: (input, output). From Anthropic's price list.
PRICES = {
    "claude-fable-5-2": (8.00, 40.00),
    "claude-fable-5-1": (10.00, 50.00),
    "claude-fable-5": (10.00, 50.00),
    "claude-opus-5-5": (4.00, 20.00),
    "claude-opus-5": (5.00, 25.00),
    "claude-opus-4-8": (5.00, 25.00),
    "claude-opus-4-7": (5.00, 25.00),
    "claude-opus-4-6": (5.00, 25.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-sonnet-5": (2.00, 10.00),
    "claude-sonnet-4-6": (3.00, 15.00),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-haiku-4-5": (1.00, 5.00),
}
UNKNOWN_PRICE = (10.00, 50.00)  # a model we don't know: assume the most expensive, to be safe
DEFAULT_CAP = 2.00
WARN_AT = 0.8


def _ensure_table():
    with database.get_connection() as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS cloud_usage (
                   day TEXT NOT NULL, ts REAL NOT NULL, model TEXT NOT NULL,
                   input_tokens INTEGER NOT NULL, output_tokens INTEGER NOT NULL, cost REAL NOT NULL)"""
        )


def _today() -> str:
    return time.strftime("%Y-%m-%d")  # your Mac's local date, so the cap resets at your midnight


def cap() -> float:
    try:
        return max(0.01, float(database.get_setting("cloud_daily_cap") or DEFAULT_CAP))
    except ValueError:
        return DEFAULT_CAP


def spent_today() -> float:
    _ensure_table()
    with database.get_connection() as conn:
        return conn.execute("SELECT COALESCE(SUM(cost), 0) FROM cloud_usage WHERE day = ?", (_today(),)).fetchone()[0]


def status() -> dict:
    spent, limit = spent_today(), cap()
    with database.get_connection() as conn:
        row = conn.execute(
            "SELECT COALESCE(SUM(input_tokens),0), COALESCE(SUM(output_tokens),0) FROM cloud_usage WHERE day = ?", (_today(),)
        ).fetchone()
    return {"spent": round(spent, 4), "cap": limit, "fraction": spent / limit,
            "input_tokens": row[0], "output_tokens": row[1], "redaction": redaction_on()}


class CapReached(Exception):
    pass


def check_before_request():
    s = status()
    if s["fraction"] >= 1:
        raise CapReached(
            f"Today's Claude spending limit is reached (about ${s['spent']:.2f} of ${s['cap']:.2f}). "
            "Claude is paused until tomorrow. Use a local model, or raise the limit in Settings."
        )


def record(model: str, input_tokens: int, output_tokens: int) -> str | None:
    """Add one reply's usage. Returns a warning to show the user, if a threshold was crossed."""
    _ensure_table()
    pin, pout = PRICES.get(model, UNKNOWN_PRICE)
    cost = input_tokens / 1e6 * pin + output_tokens / 1e6 * pout
    before = spent_today()
    with database.get_connection() as conn:
        conn.execute(
            "INSERT INTO cloud_usage (day, ts, model, input_tokens, output_tokens, cost) VALUES (?, ?, ?, ?, ?, ?)",
            (_today(), time.time(), model, input_tokens, output_tokens, cost),
        )
    after, limit = before + cost, cap()
    activity.log("chat", "Cloud usage", f"{model}: {input_tokens} in / {output_tokens} out tokens ≈ ${cost:.4f} (today ≈ ${after:.2f} of ${limit:.2f})")
    if before < limit <= after:
        activity.log("safety", "Daily cloud limit reached", f"≈ ${after:.2f} of ${limit:.2f}", "blocked")
        return f"You've reached today's Claude limit (about ${after:.2f} of ${limit:.2f}). Claude will be paused until tomorrow."
    if before < WARN_AT * limit <= after:
        activity.log("safety", "Cloud spending at 80%", f"≈ ${after:.2f} of ${limit:.2f}")
        return f"Heads up: you've used about {after / limit:.0%} of today's Claude limit (${after:.2f} of ${limit:.2f})."
    return None


# ---------------------------------------------------------------------------
# Redaction
# ---------------------------------------------------------------------------

def redaction_on() -> bool:
    return database.get_setting("cloud_redaction", "on") != "off"


def _luhn_ok(digits: str) -> bool:
    """Real card numbers pass the 'Luhn' checksum; random long numbers usually don't."""
    total, double = 0, False
    for d in reversed(digits):
        n = int(d) * (2 if double else 1)
        total += n - 9 if n > 9 else n
        double = not double
    return total % 10 == 0


# (label, pattern, which part to hide). Order matters: most specific first.
PATTERNS = [
    ("PRIVATE_KEY", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.DOTALL), 0),
    ("API_KEY", re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{10,}"), 0),
    ("API_KEY", re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}"), 0),
    ("API_KEY", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|xox[abpr]-[A-Za-z0-9\-]{10,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_\-]{30,})"), 0),
    ("PASSWORD", re.compile(r"(?i)\b(?:password|passwd|pwd|passcode|secret|api[_-]?key|access[_-]?token|auth[_-]?token)\b[\"']?\s*[:=]\s*[\"']?([^\s\"',;\[]{4,})"), 1),  # [ excluded: skip values already hidden
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"), 0),
    ("CARD", re.compile(r"(?<![\d-])(?:\d[ -]?){12,18}\d(?![\d-])"), 0),
    # A phone number: not glued to other digits on either side (so IP addresses,
    # versions, and long ID numbers aren't mistaken for one).
    ("PHONE", re.compile(r"(?<![\w.+])(?<!\d[\s.-])(?:\+\d{1,3}[\s.-]?)?(?:\(\d{2,4}\)\s?|\d{2,4}[\s.-])\d{3,4}[\s.-]\d{3,4}(?!\w|[\s.-]\d)"), 0),
]


class Redactor:
    """Swaps sensitive values for placeholders, and back. One per request."""

    def __init__(self):
        self.to_placeholder: dict[str, str] = {}
        self.to_real: dict[str, str] = {}
        self.counts: dict[str, int] = {}
        self._buffer = ""

    def _placeholder(self, label: str, real: str) -> str:
        if real not in self.to_placeholder:
            self.counts[label] = self.counts.get(label, 0) + 1
            ph = f"[[{label}_{self.counts[label]}]]"
            self.to_placeholder[real], self.to_real[ph] = ph, real
        return self.to_placeholder[real]

    def redact(self, text: str) -> str:
        if not text:
            return text
        for label, pattern, group in PATTERNS:
            def swap(m, label=label, group=group):
                if label == "CARD" and not _luhn_ok(re.sub(r"\D", "", m.group(0))):
                    return m.group(0)
                if group:
                    whole, secret = m.group(0), m.group(group)
                    return whole.replace(secret, self._placeholder(label, secret))
                return self._placeholder(label, m.group(0))
            text = pattern.sub(swap, text)
        return text

    def restore(self, text: str) -> str:
        for ph, real in self.to_real.items():
            text = text.replace(ph, real)
        return text

    def restore_stream(self, piece: str, final: bool = False) -> str:
        """Like restore(), for text arriving in pieces: a placeholder might be split across
        pieces ("[[EMA" + "IL_1]]"), so we hold back any unfinished "[[..." until it completes."""
        self._buffer += piece
        if final:
            out, self._buffer = self._buffer, ""
            return self.restore(out)
        cut = self._buffer.rfind("[[")
        if cut != -1 and "]]" not in self._buffer[cut:] and len(self._buffer) - cut < 40:
            out, self._buffer = self._buffer[:cut], self._buffer[cut:]
        elif self._buffer.endswith("["):
            out, self._buffer = self._buffer[:-1], "["
        else:
            out, self._buffer = self._buffer, ""
        return self.restore(out)

    def summary(self) -> str:
        names = {"EMAIL": "email", "PHONE": "phone number", "API_KEY": "key/token", "PASSWORD": "password",
                 "PRIVATE_KEY": "private key", "CARD": "card number"}
        parts = [f"{n} {names[k]}{'' if n == 1 else 's'}" for k, n in self.counts.items()]
        return ", ".join(parts)
