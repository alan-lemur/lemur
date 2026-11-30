"""
WHAT THIS FILE DOES:
Gives longer AI answers a CONFIDENCE score from 0 to 100%, shown under the answer.

It blends two measurements:

  1. CERTAINTY: how sure the model was of each word it wrote. While writing,
     the model picks every word from a list of possibilities, each with a
     probability. Ollama reports the probability of the word it picked. When the
     model knows something, it picks words with high probability. When it's
     unsure or making things up, more words are coin-flips. We use:
       - the average certainty over all words,
       - how often it hesitated (its top choice had under 50%),
       - extra weight for hesitating on names, numbers and dates, where made-up
         facts usually show.
     Tested on a 7B model: well-known topics mostly scored ~80-96%, invented
     facts ~35-60%. Answers worded very freely can score low even when right.

  2. SUPPORT (only when your documents were used): how much of the answer can be
     matched to the passages the AI was given (grounding.py). This is the
     strongest signal: an answer that matches your documents is checkable.

  score = certainty alone, or the average of certainty and support.

It's an estimate, not a guarantee: a model can be confidently wrong. Claude
doesn't report word probabilities, so Claude answers only get a score when
documents were used (support alone).
"""

import math
import re

import grounding

MIN_CHARS = 300  # answers shorter than this don't get a score ("large responses" only)


def _words(tokens: list[tuple[str, float]]) -> list[tuple[str, float]]:
    """Join the model's word-pieces ("tok", "ens") into words, each with its lowest probability."""
    words, word, low = [], "", 1.0
    for tok, lp in tokens:
        p = math.exp(lp)
        if tok[:1].isspace() or not word or re.match(r"[^\w]", tok[:1]):
            if word.strip():
                words.append((word.strip(), low))
            word, low = tok, p
        else:
            word, low = word + tok, min(low, p)
    if word.strip():
        words.append((word.strip(), low))
    return words


def certainty(tokens: list[tuple[str, float]]) -> dict | None:
    """Score 0-100 from the model's word probabilities, plus the words it was least sure of."""
    if len(tokens) < 20:
        return None
    probs = [math.exp(lp) for _, lp in tokens]
    mean = sum(probs) / len(probs)
    hesitant = sum(p < 0.5 for p in probs) / len(probs)
    # Calibrated on qwen2.5-coder 7B: well-known topics average ~0.78-0.91 with ~4-20% hesitant
    # words; invented facts ~0.71-0.83 with ~13-28% hesitant.
    from_mean = 40 + (mean - 0.70) / 0.20 * 55
    from_hesitant = 100 - (hesitant - 0.04) * 300
    score = (min(98, max(20, from_mean)) + min(98, max(20, from_hesitant))) / 2

    # Names, numbers and dates: hesitating on those is the classic sign of a made-up fact.
    words = _words(tokens)
    facts = [(w, p) for i, (w, p) in enumerate(words)
             if re.search(r"\d", w) or (w[:1].isupper() and i > 0 and not re.search(r"[.!?:]$", words[i - 1][0]))]
    unsure_facts = [(w, p) for w, p in facts if p < 0.5]
    if facts:
        score -= 40 * len(unsure_facts) / len(facts)
    least = sorted({re.sub(r"[^\w.,'-]+$", "", w): p for w, p in unsure_facts}.items(), key=lambda x: x[1])[:4]
    return {"score": round(max(5, min(98, score))), "least_sure": [w for w, _ in least if w]}


def support(answer: str, excerpts: list[dict]) -> int | None:
    """Percent of the answer's sentences that match a passage from your documents."""
    if not excerpts:
        return None
    # Sentences saying the documents DON'T cover something are honest, not unsupported claims.
    not_there = re.compile(r"\b(no (other|more|further|specific)|not (mention|cover|include|contain|say|provide)|"
                           r"doesn'?t (mention|cover|include|contain|say|provide)|does not|isn'?t (mentioned|covered)|"
                           r"(can'?t|cannot|couldn'?t) find|no information|not (enough|specified))\b", re.I)
    claims = [s for s in grounding.sentences(answer) if len(grounding.content_words(s)) >= 3 and not not_there.search(s)]
    if not claims:
        return None
    backed = sum(1 for s in claims if grounding.find_sources(s, excerpts, min_overlap=0.5))
    return round(100 * backed / len(claims))


def score(answer: str, tokens: list[tuple[str, float]] | None, excerpts: list[dict]) -> dict | None:
    """The confidence shown under an answer, or None for short answers / nothing to go on."""
    if len(answer) < MIN_CHARS and not excerpts:
        return None
    cert = certainty(tokens or [])
    sup = support(answer, excerpts)
    parts = [x for x in ((cert or {}).get("score"), sup) if x is not None]
    if not parts:
        return None
    return {
        "score": round(sum(parts) / len(parts)),
        "certainty": (cert or {}).get("score"),
        "support": sup,
        "least_sure": (cert or {}).get("least_sure", []),
    }
