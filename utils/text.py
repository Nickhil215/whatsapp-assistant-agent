"""Text utilities: token estimation, truncation, language detection."""

from __future__ import annotations

import unicodedata


# Rough approximation: 4 characters ≈ 1 token (GPT/Llama average)
_CHARS_PER_TOKEN = 4


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // _CHARS_PER_TOKEN)


def truncate_to_token_budget(parts: list[str], budget: int) -> list[str]:
    """Drop items from the FRONT of *parts* until total tokens fit in *budget*.

    The first item (system prompt) is always kept.
    """
    if not parts:
        return parts

    while len(parts) > 1:
        total = sum(estimate_tokens(p) for p in parts)
        if total <= budget:
            break
        parts.pop(1)  # remove the oldest history entry (index 1, after system prompt)
    return parts


def detect_script(text: str) -> str:
    """Return a rough script identifier for *text*: latin, cyrillic, arabic, cjk, other."""
    if not text:
        return "latin"

    counts: dict[str, int] = {}
    for ch in text:
        if ch.isspace() or not ch.isalpha():
            continue
        cat = unicodedata.category(ch)
        name = unicodedata.name(ch, "").split()[0] if cat.startswith("L") else "OTHER"
        counts[name] = counts.get(name, 0) + 1

    if not counts:
        return "latin"

    dominant = max(counts, key=lambda k: counts[k])
    mapping = {
        "LATIN": "latin",
        "CYRILLIC": "cyrillic",
        "ARABIC": "arabic",
        "CJK": "cjk",
        "HANGUL": "cjk",
        "HIRAGANA": "cjk",
        "KATAKANA": "cjk",
        "HEBREW": "hebrew",
        "DEVANAGARI": "devanagari",
    }
    for key, script in mapping.items():
        if dominant.startswith(key):
            return script
    return "other"


def clean_text(text: str) -> str:
    """Strip leading/trailing whitespace and collapse internal runs of whitespace."""
    import re
    return re.sub(r"\s+", " ", text).strip()
