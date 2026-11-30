"""
WHAT THIS FILE DOES:
Checks an AI answer against the document passages it was given, so Lemur can
show WHERE an answer came from even if the AI forgot to cite it.

How: split the answer into sentences. For each sentence, find the passage that
shares the most of its meaningful words (ignoring little words like "the", "and").
If most of the sentence's words appear in one passage, that passage (its file and
page) is listed as a source.

This is a word-overlap check, not mind reading: an answer that paraphrases
heavily may show fewer sources, and an answer that copies words may show a source
for a sentence that still twists them. It's a quick way to know where to look.
"""

import re

STOPWORDS = set(
    "a an and are as at be been but by can could did do does for from had has have he her his how i if in into is it "
    "its just may me more most my no not of on or our out over she so some such than that the their them then there "
    "these they this those to too under up very was we were what when where which while who why will with would you "
    "your yes also about after before between both each few other only own same any all one two three".split()
)
_WORD = re.compile(r"[a-z0-9]+(?:[.'][a-z0-9]+)*")


def content_words(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if w not in STOPWORDS and len(w) > 1}


def sentences(text: str) -> list[str]:
    text = re.sub(r"```.*?```", " ", text, flags=re.S)       # code blocks aren't claims about the document
    text = re.sub(r"\[source:[^\]]*\]", " ", text, flags=re.I)  # nor are citations
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if len(s.strip()) > 12]


def find_sources(answer: str, excerpts: list[dict], min_overlap: float = 0.6) -> list[dict]:
    """Which given passages back up the answer. excerpts: [{file_id, name, page, text}].
    Returns [{file_id, name, page}] in the order they're first used."""
    if not excerpts:
        return []
    excerpt_words = [content_words(e["text"]) for e in excerpts]
    found, seen = [], set()
    for sentence in sentences(answer):
        words = content_words(sentence)
        if len(words) < 3:
            continue
        best, best_score = None, 0.0
        for i, ew in enumerate(excerpt_words):
            score = len(words & ew) / len(words)
            if score > best_score:
                best, best_score = i, score
        if best is not None and best_score >= min_overlap:
            e = excerpts[best]
            key = (e["file_id"], e.get("page"))
            if key not in seen:
                seen.add(key)
                found.append({"file_id": e["file_id"], "name": e["name"], "page": e.get("page")})
    return found
