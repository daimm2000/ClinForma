"""Which hidden-spec keys carry a must-ask decision's answer.

The simulated user answers a question with the ``note`` of the hidden-spec key it matches (brief §5.5).
Some decisions can be filed under more than one decision-point key: leaving out stays that end before the
outcome window starts is a ``cohort.exclusion.<name>`` to one reader and part of ``timing.gap`` to another.
A task author makes the answer independent of that choice by writing the decision's note sentence, word
for word, under every such key. A must-ask decision then counts as asked when the system received its
sentence, whichever key carried it: this module finds those keys.

Evaluation code only; the systems never see a hidden spec.
"""

from __future__ import annotations

import re

from clinforma.spec import HiddenSpec


def _norm(text: str) -> str:
    return " ".join(text.casefold().split())


def carries(note: str, sentence: str) -> bool:
    """True when ``note`` contains ``sentence``, ignoring case, spacing and the sentence's final full stop."""
    needle = _norm(sentence).rstrip(".!? ")
    if not needle:
        return False
    return re.search(r"(?<!\w)" + re.escape(needle) + r"(?!\w)", _norm(note)) is not None


def carriers(hidden: HiddenSpec, key: str) -> list[str]:
    """Hidden-spec keys whose note contains the note of ``key``: ``key`` itself first, then the others in file order."""
    if key not in hidden.fields:
        return []
    sentence = hidden.fields[key].note
    return [key] + [k for k, f in hidden.fields.items() if k != key and carries(f.note, sentence)]


def received_must_ask(hidden: HiddenSpec, must_ask: list[str], matched: list[str | None]) -> list[str]:
    """The must-ask keys whose answer the system received, given the hidden-spec keys its questions matched."""
    got = {m for m in matched if m}
    return [k for k in must_ask if got.intersection(carriers(hidden, k))]


def answers_must_ask(hidden: HiddenSpec, must_ask: list[str], matched_key: str | None) -> bool:
    """True when the answer under ``matched_key`` carries at least one must-ask decision."""
    return matched_key is not None and any(matched_key in carriers(hidden, k) for k in must_ask)
