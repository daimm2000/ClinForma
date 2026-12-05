"""Code sets checked by code (r2, Dec 5; review fixes r3, Dec 5).

After the question round, the owner of an answered `codes.<concept>` key turns the user's answer into codes
(``workflow.node_resolve``); this module validates those codes, finds the demo codes a config's predicates match,
and runs these lints on every config the implementer writes (fixed and adaptive):

- conformance: for each kind of code the answer counts (a lab result, an ICU chart item, a drug start), some
  predicate, alone or joined with others by ``or()``, matches exactly the answer's codes of that kind (held-out
  r1 run H08 lost an answer this way). A predicate that serves another field (a broader outcome, a stay end) may
  share codes with the set and match more; the lint looks for one exact match per kind, not at every predicate
  that shares a code;
- left out: every exact match of a kind also matches a code the owner left out because of the answer;
- vacuous bound: a lower bound of 0 or less that every recorded value of the predicate's codes passes does
  nothing but drop results that have no numeric value (aces_guide section 3, item 10). The single agent's
  self-test runs this lint too;
- never matches: a value bound on codes that never carry a numeric value on the demo data.

A lint only points the implementer at a problem; the implementer may keep its config, and code never edits one.
"""

from __future__ import annotations

import re
from functools import lru_cache

import yaml

from clinforma.tools.lookup_codes import known_codes, load_vocab

SHOW = 8  # codes listed per problem
ROLES = ("START", "END")  # MEDICATION//START//x and MEDICATION//END//x are two kinds: an episode's two ends
STAY_ENDS = {"ICU_ADMISSION": "ICU_STAY", "ICU_DISCHARGE": "ICU_STAY", "HOSPITAL_ADMISSION": "HOSPITAL_STAY",
             "HOSPITAL_DISCHARGE": "HOSPITAL_STAY", "ED_REGISTRATION": "ED_STAY", "ED_OUT": "ED_STAY"}
ICD = ("DIAGNOSIS//ICD//", "PROCEDURE//ICD//")


def matches(entry: str) -> set[str]:
    """The demo codes a code-set entry names: an exact code, or an ACES regex (a leading ``^``), matched the way
    ACES matches ``{regex: ...}`` (polars ``str.contains``)."""
    entry = entry.strip()
    if entry.startswith("^"):
        return _contains(entry)
    return {entry} if entry in known_codes() else set()


def entry_problems(entries: list[str]) -> list[str]:
    """Entries that name no demo code (an invented code, a description instead of a code, a regex that matches
    nothing), and ICD codes given one by one: a list of the demo's codes misses the rest of the category on the
    full data, so diagnosis and procedure ICD sets are prefix regexes."""
    out = []
    bad = [e for e in entries if not matches(e)]
    if bad:
        out.append(f"not a demo code or a regex that matches one: {', '.join(repr(e) for e in bad[:SHOW])}; give "
                   "each code exactly as lookup_codes shows it, or a regex starting with ^ that lookup_codes "
                   "confirmed")
    icd = [e for e in entries if e.strip().startswith(ICD)]
    if icd:
        out.append(f"ICD codes listed one by one: {', '.join(repr(e) for e in icd[:SHOW])}; write diagnosis and "
                   "procedure ICD sets as prefix regexes (for example ^DIAGNOSIS//ICD//(9CM//428|10CM//I50)), so "
                   "the config also matches the category's codes that the demo data lacks")
    return out


def expand(entries: list[str]) -> set[str]:
    out: set[str] = set()
    for e in entries:
        out |= matches(e)
    return out


def _predicates(config_yaml: str) -> dict:
    try:
        cfg = yaml.safe_load(config_yaml) or {}
    except yaml.YAMLError:
        return {}
    preds = cfg.get("predicates") if isinstance(cfg, dict) else None
    return {str(k): v for k, v in preds.items()} if isinstance(preds, dict) else {}


def predicate_matches(config_yaml: str) -> dict[str, set[str]]:
    """The demo codes each plain predicate of a config matches (a literal code, ``{any: [...]}`` or
    ``{regex: ...}``); derived predicates (``expr``) are left out."""
    known = known_codes()
    out: dict[str, set[str]] = {}
    for name, p in _predicates(config_yaml).items():
        if not isinstance(p, dict) or "code" not in p:
            continue
        code = p["code"]
        if isinstance(code, str):
            out[name] = {code} & known
        elif isinstance(code, dict) and isinstance(code.get("regex"), str):
            out[name] = _contains(code["regex"])
        elif isinstance(code, dict) and isinstance(code.get("any"), list):
            out[name] = {str(c) for c in code["any"]} & known
    return out


def group_matches(config_yaml: str) -> dict[str, set[str]]:
    """``predicate_matches`` plus each derived ``or(...)`` predicate, which matches the union of its inputs (an
    input may itself be an ``or``). An ``and(...)`` predicate, or an ``or`` over one, is not a code set and is
    left out."""
    preds = _predicates(config_yaml)
    plain = predicate_matches(config_yaml)

    def union(name: str, seen: frozenset) -> set[str] | None:
        if name in plain:
            return plain[name]
        p = preds.get(name)
        expr = p.get("expr") if isinstance(p, dict) else None
        if name in seen or not isinstance(expr, str):
            return None
        expr = expr.strip()
        if not (expr.startswith("or(") and expr.endswith(")")):
            return None
        acc: set[str] = set()
        for child in expr[3:-1].split(","):
            m = union(child.strip(), seen | {name})
            if m is None:
                return None
            acc |= m
        return acc

    out = dict(plain)
    for name in preds:
        if name not in out:
            m = union(name, frozenset())
            if m is not None:
                out[name] = m
    return out


def _contains(regex: str) -> set[str]:
    codes = load_vocab()["code"]
    try:
        return set(codes.filter(codes.str.contains(regex)).to_list())
    except Exception:  # an invalid regex names nothing
        return set()


def _show(codes: set[str]) -> str:
    s = sorted(codes)
    return ", ".join(s[:SHOW]) + (f" and {len(s) - SHOW} more" if len(s) > SHOW else "")


def kind(code: str) -> str:
    """The kind of event a code records: its first segment (LAB, ICU_CHART, DIAGNOSIS, ICU_ADMISSION, ...), with
    START or END kept (a drug's or a procedure's start and end are two kinds)."""
    parts = code.split("//", 2)
    return f"{parts[0]}//{parts[1]}" if len(parts) > 1 and parts[1] in ROLES else parts[0]


def _event(k: str) -> str:
    """Kinds that are two ends of one event (a start and an end, an admission and a discharge) share an event."""
    first = k.split("//", 1)[0]
    return STAY_ENDS.get(first, first)


@lru_cache(maxsize=1)
def _codes_by_first() -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for c in known_codes():
        out.setdefault(c.split("//", 1)[0], []).append(c)
    return out


def left_out_codes(notes: list[str]) -> list[str]:
    """The demo codes named in an owner's ``left_out`` notes (a code or a ^regex, with a few words of why). A code
    that appears only inside a longer code of the same note ("HOSPITAL_DISCHARGE//HOME" in
    "HOSPITAL_DISCHARGE//HOME HEALTH CARE") is not counted."""
    found: set[str] = set()
    for note in notes:
        spans = []
        for first, codes in _codes_by_first().items():
            if first not in note:
                continue
            for c in codes:
                i = note.find(c)
                while i != -1:
                    spans.append((i, i + len(c), c))
                    i = note.find(c, i + 1)
        for s, e, c in spans:
            if not any(s2 <= s and e <= e2 and e2 - s2 > e - s for s2, e2, _ in spans):
                found.add(c)
        for tok in note.split():
            if tok.startswith("^"):
                found |= _contains(tok.rstrip(",;:"))
    return sorted(found)


TWIN_KINDS = ("LAB//RESULT", "ICU_CHART")  # measurements: one test can sit under two item numbers or two units


def _twin_kind(code: str) -> str:
    parts = code.split("//", 2)
    return f"{parts[0]}//{parts[1]}" if parts[0] == "LAB" and len(parts) > 1 else parts[0]


@lru_cache(maxsize=1)
def _by_description() -> dict[tuple[str, str], list[str]]:
    vocab = load_vocab()
    out: dict[tuple[str, str], list[str]] = {}
    for code, desc in zip(vocab["code"].to_list(), vocab["description"].to_list()):
        if desc and _twin_kind(code) in TWIN_KINDS:
            out.setdefault((_twin_kind(code), desc), []).append(code)
    return out


def twin_problems(entries: list[str], left_out: list[str]) -> list[str]:
    """Measurement codes with the same description and kind as a code of the set (a second item number for one
    test, or the same item under another unit) that the set neither includes nor leaves out with a reason (r3)."""
    want = expand(entries)
    if not want:
        return []
    vocab = load_vocab()
    desc = dict(zip(vocab["code"].to_list(), vocab["description"].to_list()))
    dropped = set(left_out_codes(left_out))
    twins: dict[str, str] = {}
    for c in sorted(want):
        if _twin_kind(c) not in TWIN_KINDS or not desc.get(c):
            continue
        for t in _by_description().get((_twin_kind(c), desc[c]), ()):
            if t not in want and t not in dropped:
                twins.setdefault(t, c)
    if not twins:
        return []
    shown = "; ".join(f"{t} (same description as {c}: '{desc[c]}')" for t, c in sorted(twins.items())[:SHOW])
    return [f"codes with the same description as codes of the set: {shown}. Add each one the answer counts, or list "
            "it in left_out with the reason"]


def conformance_problems(config_yaml: str, resolved: dict[str, list[str]],
                         left_out: dict[str, list[str]] | None = None) -> list[str]:
    """For each resolved code set and each kind of code in it: some predicate, alone or as an ``or()`` of
    predicates, must match exactly the set's codes of that kind. Predicates that share codes with the set but match
    more (or fewer) may serve another field and are named only when no exact match exists. A kind that no
    predicate touches is named unless another kind of the same event is used (a stay's admission without its
    discharge). ``left_out`` (codes per key that the owner left out because of the answer): flagged when every
    exact match of a kind also matches one of them."""
    gm = group_matches(config_yaml)
    out = []
    for key, entries in resolved.items():
        want = expand(entries)
        if not want:
            continue
        users = {n: m for n, m in gm.items() if m & want}
        if not users:
            out.append(f"{key}: the user's answer resolves to {_show(want)}, and no predicate matches any of them")
            continue
        dropped = set((left_out or {}).get(key) or ()) - want
        used_events = {_event(kind(c)) for m in users.values() for c in m}
        for k in sorted({kind(c) for c in want}):
            wk = {c for c in want if kind(c) == k}
            part = {n: {c for c in m if kind(c) == k} for n, m in users.items()}
            exact = sorted(n for n, mk in part.items() if mk == wk)
            if exact:
                if dropped and all(users[n] & dropped for n in exact):
                    n = exact[0]
                    out.append(f"{key}: predicate `{n}` matches exactly the answer's {k} codes but also matches "
                               f"{_show(users[n] & dropped)}, which the answer leaves out")
                continue
            near = sorted(((n, mk) for n, mk in part.items() if mk), key=lambda x: (len(wk ^ x[1]), x[0]))
            if not near:
                if _event(k) not in used_events:
                    out.append(f"{key}: the user's answer counts {_show(wk)}, and no predicate matches any of them")
                continue
            desc = []
            for n, mk in near[:3]:
                bits = ([f"leaves out {_show(wk - mk)}"] if wk - mk else []) + \
                       ([f"also matches {_show(mk - wk)}"] if mk - wk else [])
                desc.append(f"`{n}` {' and '.join(bits)}")
            out.append(f"{key}: no predicate (alone or joined by or()) matches exactly the answer's {k} codes "
                       f"({_show(wk)}): {'; '.join(desc)}")
    return out


def _stats() -> dict[str, dict]:
    vocab = load_vocab()
    return {r["code"]: r for r in vocab.select("code", "n_numeric", "value_min").iter_rows(named=True)}


def vacuous_bound_problems(config_yaml: str, *, aces_flag_default: bool = False) -> list[str]:
    """A ``value_min`` of 0 or less (and no ``value_max``) that every recorded demo value of the predicate's codes
    passes only drops results without a numeric value.

    ``aces_flag_default``: an omitted ``value_min_inclusive`` is strict, as in ACES 0.8.2 (the multi-agent systems,
    r3). The default keeps r2's reading (an omitted flag is inclusive) for the single agent's finish check, whose
    code path stays as it was in r2's held-out run."""
    stats = _stats()
    pm = predicate_matches(config_yaml)
    out = []
    for name, p in _predicates(config_yaml).items():
        if not isinstance(p, dict) or p.get("value_max") is not None:
            continue
        lo = p.get("value_min")
        if not isinstance(lo, (int, float)) or isinstance(lo, bool) or lo > 0:
            continue
        inclusive = (p.get("value_min_inclusive") is True if aces_flag_default
                     else bool(p.get("value_min_inclusive", True)))
        vals = [stats[c]["value_min"] for c in pm.get(name, set())
                if c in stats and (stats[c]["n_numeric"] or 0) > 0 and stats[c]["value_min"] is not None]
        if vals and (lo < min(vals) or (lo == min(vals) and inclusive)):
            out.append(f"predicate `{name}` has value_min {lo}, which every recorded value of its codes passes: its "
                       "only effect is to drop results without a numeric value. A measurement is the code alone "
                       "(guide section 3, item 10); remove the bound unless the spec asks for numeric results")
    return out


def strippable_bounds(config_yaml: str) -> list[str]:
    """Predicates whose ``value_min`` is vacuous in the sense of ``vacuous_bound_problems`` and whose codes have no
    negative value in the demo data, so the bound is vacuous on any data: a quantity that is never negative (r3: the
    multi-agent implementer's vacuous bounds are removed by code; a negative bound on a quantity that can be negative,
    such as a base excess, may be a real threshold and is left alone)."""
    stats = _stats()
    pm = predicate_matches(config_yaml)
    flagged = {m.group(1) for p in vacuous_bound_problems(config_yaml, aces_flag_default=True)
               if (m := re.match(r"predicate `([^`]+)`", p))}
    out = []
    for name in sorted(flagged):
        vals = [stats[c]["value_min"] for c in pm.get(name, set())
                if c in stats and (stats[c]["n_numeric"] or 0) > 0 and stats[c]["value_min"] is not None]
        if vals and min(vals) >= 0:
            out.append(name)
    return out


def strip_value_min(config_yaml: str, names: list[str]) -> str:
    """The config with ``value_min`` (and its inclusive flag) removed from the named predicates."""
    try:
        cfg = yaml.safe_load(config_yaml)
    except yaml.YAMLError:
        return config_yaml
    preds = cfg.get("predicates") if isinstance(cfg, dict) else None
    if not isinstance(preds, dict):
        return config_yaml
    changed = False
    for key, p in preds.items():
        if str(key) in names and isinstance(p, dict) and "value_min" in p:
            p.pop("value_min")
            p.pop("value_min_inclusive", None)
            changed = True
    return yaml.safe_dump(cfg, sort_keys=False) if changed else config_yaml


def never_matches_problems(config_yaml: str) -> list[str]:
    """A value bound on codes none of which carries a numeric value on the demo data: the predicate never
    matches."""
    stats = _stats()
    pm = predicate_matches(config_yaml)
    out = []
    for name, p in _predicates(config_yaml).items():
        if not isinstance(p, dict) or (p.get("value_min") is None and p.get("value_max") is None):
            continue
        codes = [c for c in pm.get(name, set()) if c in stats]
        if codes and not any((stats[c]["n_numeric"] or 0) > 0 for c in codes):
            out.append(f"predicate `{name}` has a value bound, but none of its codes ({_show(set(codes))}) has a "
                       "numeric value on the demo data, so the predicate never matches: bound a code that records "
                       "the value, or drop the bound")
    return out


def lint(config_yaml: str, resolved: dict[str, list[str]] | None = None,
         left_out: dict[str, list[str]] | None = None) -> list[str]:
    """Every lint, for the multi-agent implementer."""
    return (conformance_problems(config_yaml, resolved or {}, left_out)
            + vacuous_bound_problems(config_yaml, aces_flag_default=True)
            + never_matches_problems(config_yaml))
