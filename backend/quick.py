"""
WHAT THIS FILE DOES:
Spots SIMPLE questions ("what's the capital of Peru?", "is 17 prime?", "thanks!")
so the AI answers them in a sentence or two, without code, headings or bullet
lists. The local model is a coding model, so without this it tends to write an
essay with a code example for everything.

It's a quick rule check (no AI call, so it costs no time). A message is simple when:
  - it's short (under ~25 words, one or two sentences), and
  - it doesn't ask for code or anything code-like (write, build, fix, debug,
    script, function, error, "example"...), and
  - it doesn't ask for depth ("explain in detail", "step by step", "why does",
    "compare", "summarize"...), and
  - it isn't pasting code or an error message.

Simple answers get a "Quick answer" tag with a "More detail" button, in case the
check got it wrong. Turn it off in Settings → Answers.
"""

import re

MAX_WORDS = 25

# Asking for code or technical work.
_CODE = re.compile(
    r"\b(code|coding|program|programming|script|function|method|class|variable|loop|regex|regexp|sql|query|api|"
    r"html|css|terminal|command|"
    r"write|build|create|make|implement|generate|refactor|fix|debug|bug|error|exception|traceback|crash|compile|"
    r"install|deploy|example|snippet|syntax|algorithm|library|framework|package|module|file|files)\b",
    re.I,
)
# Asking for depth.
_DEPTH = re.compile(
    r"\b(explain|in detail|detailed|step by step|steps|walk me through|elaborate|why does|why do|how does|how do|"
    r"compare|comparison|difference between|vs|versus|pros and cons|summari[sz]e|summary|overview|essay|plan|guide|tutorial|"
    r"list|outline|analy[sz]e|analysis|review|teach|more detail|tell me more|go deeper)\b",
    re.I,
)


def is_simple(text: str) -> bool:
    t = (text or "").strip()
    if not t or "```" in t or "\n" in t.strip():
        return False  # pasted code / several lines: not a quick one
    words = re.findall(r"\S+", t)
    if len(words) > MAX_WORDS or len(re.findall(r"[.!?](\s|$)", t)) > 2:
        return False
    if re.search(r"[{}();=<>]|\w+\.\w+\(|\w+_\w+", t):
        return False  # looks like code
    return not (_CODE.search(t) or _DEPTH.search(t))


INSTRUCTION = (
    "\n\nQUICK ANSWER MODE: the user asked a simple question. Answer it directly in 1 to 3 short sentences. "
    "No code, no code blocks, no headings, no bullet lists, no step-by-step instructions, no follow-up offers. "
    "If the honest answer is \"I don't know\", say that in one sentence."
)
