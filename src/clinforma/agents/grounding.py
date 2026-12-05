"""Grounding checks for the multi-agent systems (r3): a claim that the request or a user's answer says something
must carry a quote, and code checks that the quote is really there.

A quote is compared after lower-casing and splitting into word tokens. It is found when some run of the source's
tokens, as long as the quote, agrees with it on at least ``MIN_RATIO`` of the positions (so a dropped article or a
different hyphenation passes, a paraphrase does not). Quotes shorter than ``MIN_TOKENS`` tokens must match exactly.
"""

from __future__ import annotations

import re

MIN_RATIO = 0.9
MIN_TOKENS = 3
_TOKEN = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")


def tokens(text: str) -> list[str]:
    return _TOKEN.findall((text or "").lower())


def quote_found(quote: str, sources: list[str]) -> bool:
    """True when ``quote`` appears in one of ``sources`` (the request, the user's answers), allowing small
    differences in case, punctuation, spacing and one word in ten."""
    q = tokens(quote)
    if not q:
        return False
    for src in sources:
        s = tokens(src)
        if len(s) < len(q):
            continue
        need = len(q) if len(q) < MIN_TOKENS else MIN_RATIO * len(q)
        for i in range(len(s) - len(q) + 1):
            hits = sum(a == b for a, b in zip(q, s[i:i + len(q)]))
            if hits >= need:
                return True
    return False
