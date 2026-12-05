"""Code sets checked by code (r2, Dec 5).

After the question round, the owner of an answered `codes.<concept>` key turns the user's answer into codes
(``workflow.node_resolve``); this module validates those codes, finds the demo codes a config's predicates match,
and runs two lints on every config the implementer writes:

- conformance: a predicate that matches some codes of a resolved set must match all of them, and no other code of
  the same family (the user's answer is applied exactly; held-out r1 run H08 and dev-r1t lost an answer this way);
- vacuous bound: a lower bound of 0 or less that every recorded value of the predicate's codes passes does
  nothing but drop results that have no numeric value (aces_guide section 3, item 10).

A lint only points the implementer at a problem; the implementer may keep its config, and code never edits one.
"""

from __future__ import annotations

import yaml

from clinforma.tools.lookup_codes import known_codes, load_vocab

SHOW = 8  # codes listed per problem


def matches(entry: str) -> set[str]:
    """The demo codes a code-set entry names: an exact code, or an ACES regex (a leading ``^``), matched the way
    ACES matches ``{regex: ...}`` (polars ``str.contains``)."""
    entry = entry.strip()
    if entry.startswith("^"):
        codes = load_vocab()["code"]
        try:
            return set(codes.filter(codes.str.contains(entry)).to_list())
        except Exception:  # an invalid regex names nothing
            return set()
    return {entry} if entry in known_codes() else set()


def entry_problems(entries: list[str]) -> list[str]:
    """Entries that name no demo code (an invented code, a description instead of a code, a regex that matches
    nothing)."""
    bad = [e for e in entries if not matches(e)]
    if not bad:
        return []
    return [f"not a demo code or a regex that matches one: {', '.join(repr(e) for e in bad[:SHOW])}; give each code "
            "exactly as lookup_codes shows it, or a regex starting with ^ that lookup_codes confirmed"]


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
    return preds if isinstance(preds, dict) else {}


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
            out[str(name)] = {code} & known
        elif isinstance(code, dict) and isinstance(code.get("regex"), str):
            out[str(name)] = _contains(code["regex"])
        elif isinstance(code, dict) and isinstance(code.get("any"), list):
            out[str(name)] = {str(c) for c in code["any"]} & known
    return out


def _contains(regex: str) -> set[str]:
    codes = load_vocab()["code"]
    try:
        return set(codes.filter(codes.str.contains(regex)).to_list())
    except Exception:
        return set()


def _show(codes: set[str]) -> str:
    s = sorted(codes)
    return ", ".join(s[:SHOW]) + (f" and {len(s) - SHOW} more" if len(s) > SHOW else "")


def _family(code: str) -> str:
    return code.split("//", 1)[0]


def conformance_problems(config_yaml: str, resolved: dict[str, list[str]]) -> list[str]:
    """For each resolved code set: some predicate must use it, and each predicate that matches part of it must
    match all of it and no other code of its families."""
    pm = predicate_matches(config_yaml)
    out = []
    for key, entries in resolved.items():
        want = expand(entries)
        if not want:
            continue
        families = {_family(c) for c in want}
        users = {n: m for n, m in pm.items() if m & want}
        if not users:
            out.append(f"{key}: the user's answer resolves to {_show(want)}, and no predicate matches any of them")
            continue
        for name, m in sorted(users.items()):
            missing = want - m
            extra = {c for c in m - want if _family(c) in families}
            if missing or extra:
                parts = []
                if missing:
                    parts.append(f"leaves out {_show(missing)}")
                if extra:
                    parts.append(f"also matches {_show(extra)}")
                out.append(f"predicate `{name}` uses the codes of {key} but {' and '.join(parts)}; the codes that "
                           f"implement the user's answer are exactly: {_show(want)}")
    return out


def vacuous_bound_problems(config_yaml: str) -> list[str]:
    """A ``value_min`` of 0 or less (and no ``value_max``) that every recorded demo value of the predicate's codes
    passes only drops results without a numeric value."""
    vocab = load_vocab()
    stats = {r["code"]: r for r in vocab.select("code", "n_numeric", "value_min").iter_rows(named=True)}
    pm = predicate_matches(config_yaml)
    out = []
    for name, p in _predicates(config_yaml).items():
        if not isinstance(p, dict) or p.get("value_max") is not None:
            continue
        lo = p.get("value_min")
        if not isinstance(lo, (int, float)) or isinstance(lo, bool) or lo > 0:
            continue
        inclusive = bool(p.get("value_min_inclusive", True))
        vals = [stats[c]["value_min"] for c in pm.get(str(name), set())
                if c in stats and (stats[c]["n_numeric"] or 0) > 0 and stats[c]["value_min"] is not None]
        if vals and (lo < min(vals) or (lo == min(vals) and inclusive)):
            out.append(f"predicate `{name}` has value_min {lo}, which every recorded value of its codes passes: its "
                       "only effect is to drop results without a numeric value. A measurement is the code alone "
                       "(guide section 3, item 10); remove the bound unless the spec asks for numeric results")
    return out


def lint(config_yaml: str, resolved: dict[str, list[str]] | None = None) -> list[str]:
    return conformance_problems(config_yaml, resolved or {}) + vacuous_bound_problems(config_yaml)
