"""r5 (adaptive graph only): the auditor reviews the spec against the request's own words.

The auditor wrote its test patients from the spec, and where the request and the answers left a decision open it
followed the spec, so a spec that had drifted from the request's words passed its own audit (dev-r3c: in 7 adaptive
runs wrong on the demo or the hidden patients, every audit passed in its first round; in 4 of them the spec had
dropped a qualifier, taken a pointing phrase to mean the wrong period, or narrowed a criterion the request states).
r5 adds, before the config and the test patients are written, with a filtered context at each step:

1. Reading (``CriteriaOut``): from the request and the answers alone, without the spec, the auditor lists their
   criteria as exact quotes, each with the parts that limit it (its qualifiers). Code checks every quote.
2. Checking (``CritiqueOut``): with each field's value only (no source, owner, rationale or evidence, so that the
   team's reasons do not anchor it) and the team's usual definitions, the auditor tests each qualifier with one
   patient just past its limit: the row the words give that patient, the row it gets if the qualifier is left
   out, and the row the spec's fields, read literally, give it. Code requires the first two to differ (else the
   patient does not test the qualifier) and keeps the qualifier only if the spec's row is the words' row. (In the
   first live runs a yes/no answer per qualifier read the request into a field that lacked its words, and a test
   patient without that requirement sat on the side of the limit where every reading agrees.) Code also checks
   the quotes, refuses a finding on a field that holds the user's answer, and asks for a finding wherever a
   qualifier is not kept.
3. Code routes each finding to the field's owner, who revises the field or keeps it with the words that support it
   (``RevisionOut``); only the reviewed fields can change, a field that holds the user's answer never does, and an
   owner may draft a question that code asks only if a slot is left.
4. The test patients cover every criterion, placed just outside a qualifier's limit (``coverage_problems``).

This module holds the parts without a model call; the nodes are in ``agents/workflow.py``.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable

from clinforma import prompts
from clinforma.agents.questions import NO_PREFERENCE
from clinforma.agents.schemas import (
    CriteriaOut,
    CriterionCheck,
    CriterionWords,
    CritiqueFinding,
    CritiqueOut,
    RevisionOut,
)
from clinforma.spec import FieldSource, TaskSpec, parse_key

MIN_QUOTE_WORDS = 2
QUOTE_FROM_FIELD = "unsupported_addition"   # the one kind whose quote is the field's own words
COVERAGE_NOTE = (
    "Test each criterion with at least one patient, placed where a config most easily goes wrong: just outside the "
    "limit of one of its qualifiers, on the side the words treat differently (for \"an event after the prediction "
    "leaves the stay out\", the same event just before the prediction, kept; for \"within 24 hours\", 24 h 01 min; "
    "for \"any admission\", an admission of a kind a narrower reading would miss). Its expected rows follow these "
    "words. In each patient's `criteria`, list the numbers of the criteria it tests (6-14 patients in all).")

_ELLIPSIS = re.compile(r"\.\.\.|…")
_FOLD = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-",
                       "−": "-", " ": " ", "≤": "<=", "≥": ">="})
_WORD = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?|<=|>=|[<>=%+]")
_QUOTE_MARKS = "\"'\u201c\u201d\u2018\u2019"


# ---------------------------------------------------------------------------
# Quotes
# ---------------------------------------------------------------------------

def words(text: str) -> list[str]:
    """The words of a text for matching a quote: lower case, punctuation and quote marks left out."""
    return _WORD.findall(text.translate(_FOLD).lower())


def _find(seq: list[str], sub: list[str], start: int) -> int:
    n = len(sub)
    for i in range(start, len(seq) - n + 1):
        if seq[i:i + n] == sub:
            return i
    return -1


def quote_in(quote: str, texts: Iterable[str], min_words: int = MIN_QUOTE_WORDS) -> bool:
    """True when the quote's words occur in one of the texts as a run (each part between '...' in order), with at
    least ``min_words`` words in all. Case, punctuation, quote marks and line breaks do not matter."""
    parts = [w for w in (words(p) for p in _ELLIPSIS.split(quote)) if w]
    if not parts or sum(len(p) for p in parts) < min_words:
        return False
    for text in texts:
        tw, at = words(text), 0
        for p in parts:
            i = _find(tw, p, at)
            if i < 0:
                break
            at = i + len(p)
        else:
            return True
    return False


def user_texts(request: str, asked: Iterable) -> list[str]:
    """The words a criterion may quote: the request and every answer other than 'no preference'."""
    return [request] + [q.answer for q in asked if q.answer.strip() != NO_PREFERENCE]


# ---------------------------------------------------------------------------
# What each step sees
# ---------------------------------------------------------------------------

NO_PREFERENCE_SHOWN = "no preference (the usual definition holds)"  # how the reading sees a 'no preference' answer


def answers_text(asked: Iterable) -> str:
    out = []
    for q in asked:
        a = q.answer.strip()
        a = NO_PREFERENCE_SHOWN if a == NO_PREFERENCE else a
        out.append(f"- [{q.draft.key}] {q.draft.question}\n  user: {a}")
    return "\n".join(out) or "(no question was asked)"


def reading_prompt(request: str, asked: list) -> str:
    """The reading step's message: the request and the answers, no spec."""
    return f"# Request\n{request.strip()}\n\n# Questions asked and the user's answers\n{answers_text(asked)}"


def spec_values_text(spec: TaskSpec, resolved: dict[str, list[str]], order: Callable[[str], tuple]) -> str:
    """Each field's key and value; for an answered code set, the codes that implement the answer. No source, owner,
    status, rationale or evidence (the filtered context of the check)."""
    lines = []
    for k in sorted(spec.fields, key=order):
        lines.append(f"- {k}: {spec.fields[k].value or '(open)'}")
        if resolved.get(k):
            lines.append(f"    codes that implement the user's answer: {', '.join(resolved[k])}")
    return "\n".join(lines) or "(empty)"


def without_qualifier(quote: str, qualifier: str) -> str | None:
    """The quote with the qualifier's words taken out and every other word kept: the reading a field that drops
    the qualifier implements. None when the qualifier's words are not one run of the quote's words."""
    folded, at = [], []  # the quote folded as ``words`` folds it, and each folded character's place in the quote
    for i, ch in enumerate(quote):
        f = ch.translate(_FOLD).lower()
        folded.append(f)
        at += [i] * len(f)
    spans = [(at[m.start()], at[m.end() - 1] + 1, m.group()) for m in _WORD.finditer("".join(folded))]
    qw = words(qualifier) if not _ELLIPSIS.search(qualifier) else []
    i = _find([w for _, _, w in spans], qw, 0) if qw else -1
    if i < 0:
        return None
    a, b, q = spans[i][0], spans[i + len(qw) - 1][1], qualifier.strip()
    if q[-1] in _QUOTE_MARKS:  # a qualifier that ends in a quote mark takes the quote's closing mark along
        while b < len(quote) and quote[b] in _QUOTE_MARKS:
            b += 1
    if q[0] in _QUOTE_MARKS:
        while a > 0 and quote[a - 1] in _QUOTE_MARKS:
            a -= 1
    text = quote[:a].rstrip() + " " + quote[b:].lstrip()
    text = re.sub(r"\(\s*\)", "", text)
    text = re.sub(r"\s+([,.;:)])", r"\1", text)
    return re.sub(r"\s{2,}", " ", text).strip().strip(",;:").strip()


def criteria_list_text(criteria: list[CriterionWords]) -> str:
    """The criteria as the check sees them, numbered, with their qualifiers numbered and, under them, each
    criterion's words without one qualifier (written by code, so that the reading a test compares against is the
    words minus that qualifier, not the criterion left out)."""
    out = []
    for i, c in enumerate(criteria, 1):
        quals = "; ".join(f"({j}) \"{q}\"" for j, q in enumerate(c.qualifiers, 1)) or "(none)"
        lines = [f"C{i}. \"{c.quote}\"", f"    qualifiers: {quals}"]
        for j, q in enumerate(c.qualifiers, 1):
            if (w := without_qualifier(c.quote, q)) is not None:
                lines.append(f"    without ({j}): \"{w}\"")
        out.append("\n".join(lines))
    return "\n".join(out) or "(no criteria)"


def _section(text: str, start: str, end: str | None) -> str:
    i = text.index(start)
    j = text.index(end, i) if end else len(text)
    return text[i:j].strip()


def usual_definitions() -> str:
    """The team's usual definitions, from the ACES guide (how request wording fixes the inclusive flags; the usual
    defaults) and the team conventions: what the check may not call an unsupported addition."""
    guide = prompts.load("aces_guide")
    wording = _section(guide, "**Request wording and the inclusive flags.**", "## 3.")
    usual = _section(guide, "Usual defaults when nothing settles a decision:", None)
    return "\n\n".join(["# The team's usual definitions", usual, wording, prompts.load("team_conventions")])


def reading_system() -> str:
    """The reading step's system prompt: the team and the role only (it never sees the spec)."""
    return "\n\n".join([prompts.load("team"), prompts.load("criteria")])


def critique_system() -> str:
    """The check's system prompt: the team, the role, the usual definitions and the keys; not the guides on ACES
    patterns or the data (context control: the check judges meaning, not encoding)."""
    return "\n\n".join([prompts.load("team"), prompts.load("critique"), usual_definitions(), prompts.keys_text()])


# ---------------------------------------------------------------------------
# Checks of the two steps (code decides what stands)
# ---------------------------------------------------------------------------

def _valid_key(key: str) -> bool:
    try:
        parse_key(key)
    except ValueError:
        return False
    return True


def criteria_problems(o: CriteriaOut, texts: list[str]) -> tuple[list[str], CriteriaOut]:
    """The problems of a reading, and the reading without what they name: a criterion must quote the request or an
    answer, and each qualifier must be words of its criterion's quote. A criterion that quotes how a 'no
    preference' answer is shown states nothing and is dropped without a retry (in dev-r5 it cost three reading
    calls in each of three runs)."""
    errs: list[str] = []
    kept: list[CriterionWords] = []
    for i, c in enumerate(o.criteria):
        if not quote_in(c.quote, texts):
            if quote_in(c.quote, [NO_PREFERENCE_SHOWN], min_words=1):
                continue
            errs.append(f"criteria[{i}]: not the exact words of the request or of an answer: {c.quote!r}")
            continue
        quals = []
        for q in c.qualifiers:
            if quote_in(q, [c.quote], min_words=1):
                quals.append(q)
            else:
                errs.append(f"criteria[{i}]: the qualifier {q!r} is not words of its quote")
        kept.append(c.model_copy(update={"qualifiers": quals}))
    return errs, o.model_copy(update={"criteria": kept})


def dropped(check: CriterionCheck) -> list[int]:
    """The qualifiers (0-based) whose test patient gets another row from the spec than from the words."""
    return [j for j, t in enumerate(check.tests) if t.words != t.spec]


def follows(check: CriterionCheck) -> bool:
    """Code's verdict on a criterion: for every qualifier it tested, the spec gives the patient the row the words
    give."""
    return not dropped(check)


def critique_problems(o: CritiqueOut, spec: TaskSpec, texts: list[str],
                      criteria: list[CriterionWords]) -> tuple[list[str], CritiqueOut]:
    """The problems of a check, and the check without what they name.

    One check per criterion, with one test per qualifier. A finding's quote must be the words it claims
    (``quote_in``): unsupported_addition quotes its field's value, every other kind the request or an answer. A
    finding names an existing field, except `missing`, which names a key the spec lacks. A field that holds the
    user's answer, or code's decision on a 'no preference' answer, stands (``apply_proposal`` never overwrites it),
    so a finding on it is refused. A criterion whose fields drop a qualifier needs a finding on one of them."""
    errs: list[str] = []
    n = len(criteria)
    checks: dict[int, CriterionCheck] = {}
    for c in o.checks:
        if not 1 <= c.criterion <= n:
            errs.append(f"checks: there is no criterion C{c.criterion} (C1 to C{n})")
        elif c.criterion in checks:
            errs.append(f"checks: C{c.criterion} is checked twice")
        else:
            quals = criteria[c.criterion - 1].qualifiers
            if len(c.tests) != len(quals):
                errs.append(f"checks: C{c.criterion} has {len(quals)} qualifiers, so `tests` needs as many, not "
                            f"{len(c.tests)}")
            for q, t in zip(quals, c.tests):
                if t.words == t.without:
                    errs.append(f"checks: C{c.criterion}, {q!r}: its patient gets {t.words} with the qualifier and "
                                f"without it, so it does not test the qualifier; take a patient on the side of its "
                                f"limit where leaving it out changes the row")
            checks[c.criterion] = c.model_copy(update={"keys": [k for k in c.keys if _valid_key(k)]})
    if missing := [i for i in range(1, n + 1) if i not in checks]:
        errs.append("checks: check every criterion; missing " + ", ".join(f"C{i}" for i in missing))
    findings: list[CritiqueFinding] = []
    for i, f in enumerate(o.findings):
        field = spec.get(f.key)
        if f.kind == "missing":
            if field is not None:
                errs.append(f"findings[{i}]: the spec has {f.key}; a field that does not follow the words is a "
                            f"misread (or another kind), not missing")
                continue
        elif field is None:
            errs.append(f"findings[{i}]: the spec has no field {f.key}; name an existing field, or use the kind "
                        f"missing for a criterion that no field holds")
            continue
        elif field.source == FieldSource.USER or field.decided_by == "code":
            errs.append(f"findings[{i}]: {f.key} holds the user's answer and stands; report the field that applies "
                        f"the answer instead, if one does not follow it")
            continue
        if f.kind == QUOTE_FROM_FIELD:
            ok, where = quote_in(f.quote, [field.value or ""]), f"the value of {f.key}"
        else:
            ok, where = quote_in(f.quote, texts), "the request or of an answer"
        if not ok:
            errs.append(f"findings[{i}] ({f.key}, {f.kind}): not the exact words of {where}: {f.quote!r}")
            continue
        findings.append(f)
    for i, c in sorted(checks.items()):
        if not follows(c) and not any(f.key in c.keys or (f.kind == "missing" and not c.keys) for f in findings):
            target = f"one of its fields ({', '.join(c.keys)})" if c.keys else "the missing field"
            quals = criteria[i - 1].qualifiers
            diff = "; ".join(f"for {quals[j]!r} the words give {c.tests[j].words} and the spec {c.tests[j].spec}"
                             if j < len(quals) else f"test {j + 1}" for j in dropped(c))
            errs.append(f"C{i}: {diff}, but no finding names {target}: add that finding; or, if a finding on "
                        f"another field explains it, add that field to the criterion's keys; or correct the test if "
                        f"the spec does give that patient the row the words give")
    out = o.model_copy(update={"checks": [checks[i] for i in sorted(checks)], "findings": findings})
    return errs, out


def findings_text(findings: Iterable[CritiqueFinding]) -> str:
    return "\n".join(f"- {f.key} ({f.kind.replace('_', ' ')}): {f.problem}\n  the words: \"{f.quote}\"\n"
                     f"  suggested fix: {f.fix}" for f in findings)


def revision_problems(r: RevisionOut, keys: set[str]) -> list[str]:
    """Every reviewed field once, in ``fields`` (revised) or ``kept``; nothing else; questions only about reviewed
    fields, at most one each."""
    got = [f.key for f in r.fields] + [k.key for k in r.kept]
    errs = []
    if missing := sorted(keys - set(got)):
        errs.append(f"answer every reviewed field, in fields (revised) or in kept: {', '.join(missing)}")
    if extra := sorted({k for k in got if k not in keys}):
        errs.append(f"return only the reviewed fields ({', '.join(sorted(keys))}), not {', '.join(extra)}")
    if dup := sorted({k for k in got if got.count(k) > 1}):
        errs.append(f"each reviewed field goes once, in fields or in kept: {', '.join(dup)}")
    if bad := sorted({q.key for q in r.questions if q.key not in keys}):
        errs.append(f"a question may only be about a reviewed field, not {', '.join(bad)}")
    elif len({q.key for q in r.questions}) != len(r.questions):
        errs.append("at most one question per reviewed field")
    return errs


def revision_fallback(r: RevisionOut, keys: set[str]) -> RevisionOut:
    """After the retries: the reviewed fields as revised (first of each), the rest kept as they are."""
    fields, seen = [], set()
    for f in r.fields:
        if f.key in keys and f.key not in seen:
            fields.append(f)
            seen.add(f.key)
    kept = [k for k in r.kept if k.key in keys and k.key not in seen]
    questions, asked = [], set()
    for q in r.questions:
        if q.key in keys and q.key not in asked:
            questions.append(q)
            asked.add(q.key)
    return RevisionOut(fields=fields, kept=kept, questions=questions)


# ---------------------------------------------------------------------------
# The test patients cover the criteria
# ---------------------------------------------------------------------------

def criteria_text(criteria: list[CriterionWords], keys: dict[int, list[str]] | None = None) -> str:
    """The criteria for the test patients: numbered, with their qualifiers and the fields that implement them."""
    out = []
    for i, c in enumerate(criteria, 1):
        s = f"C{i}. \"{c.quote}\""
        if c.qualifiers:
            s += " (qualifiers: " + "; ".join(f"\"{q}\"" for q in c.qualifiers) + ")"
        k = (keys or {}).get(i)
        s += f" (keys: {', '.join(k)})" if k else " (no field)"
        out.append(s)
    return "\n".join(out)


NO_ROW_KEYS = frozenset({"timing.input_window"})       # what the model may use: no patient's rows depend on it
ANY_ROW_KEYS = frozenset({"timing.prediction_time"})   # every row is at the prediction time


def uncovered(patients: Iterable, n: int, keys: dict[int, list[str]] | None = None) -> list[int]:
    """The criteria C1..Cn that no patient tests (its ``criteria``). A criterion whose fields are only the input
    window needs no patient, since no row depends on it, and one whose fields are only the prediction time (and the
    input window) is tested by any patient with an expected row (in dev-r5 these cost a rewrite of the patients in
    three runs)."""
    patients, keys = list(patients), keys or {}
    covered = {c for p in patients for c in p.criteria}
    rows = any(p.expected for p in patients)

    def tested(i: int) -> bool:
        k = set(keys.get(i) or ())
        return (i in covered or bool(k) and k <= NO_ROW_KEYS
                or bool(k) and k <= NO_ROW_KEYS | ANY_ROW_KEYS and rows)
    return [i for i in range(1, n + 1) if not tested(i)]


def coverage_problems(patients: Iterable, n: int, keys: dict[int, list[str]] | None = None) -> list[str]:
    """Each criterion C1..Cn is tested by at least one patient (``uncovered``), and the numbers exist."""
    patients = list(patients)
    covered = {c for p in patients for c in p.criteria}
    errs = []
    if bad := sorted(c for c in covered if not 1 <= c <= n):
        errs.append(f"criteria are numbered 1 to {n}; there is no {', '.join(map(str, bad))}")
    if missing := uncovered(patients, n, keys):
        errs.append("each criterion needs at least one patient that tests it; none tests "
                    + ", ".join(f"C{i}" for i in missing))
    return errs


def tag_note(note: str, numbers: Iterable[int], criteria: list[CriterionWords], width: int = 120) -> str:
    """The patient's note with the words of the criteria it tests, for the review of a failing patient."""
    quotes = []
    for i in sorted(set(numbers)):
        if 1 <= i <= len(criteria):
            q = " ".join(criteria[i - 1].quote.split())
            quotes.append(f"\"{q if len(q) <= width else q[:width] + '...'}\"")
    return f"{note} [tests the words: {'; '.join(quotes)}]" if quotes else note
