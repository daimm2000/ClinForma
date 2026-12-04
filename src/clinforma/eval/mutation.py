"""Mutation check for reference configs (brief §5.1, step 6).

Each mutant makes one change to the reference config:
- flip_inclusive: flip one ``*_inclusive`` flag (window bounds and predicate value thresholds);
- shift_duration: shift one duration in a window bound by +1 or -1 of its own unit;
- drop_has: drop one ``has`` constraint.

A mutant "survives" when its output on the hidden patients equals the reference's own
output on them (``check_task`` makes the comparison), i.e. no hidden patient catches the
change. Authors add patients until none survive, or record a waiver
(``mutation_waivers.yaml``) for a mutant that cannot change any label.

A value threshold whose ``value_*_inclusive`` flag is left out is exclusive in ACES
(es-aces 0.8.2 reads a missing flag as false), so its mutant sets the flag to true.
Window bounds always carry their flags: ACES rejects a window without them.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass

import yaml

# A signed duration component inside a window bound, e.g. "+ 30 days", "- 6570d", "+24h".
DURATION_RE = re.compile(r"(?P<sign>[+-])\s*(?P<num>\d+(?:\.\d+)?)\s*(?P<unit>[a-zA-Z]+)")


@dataclass
class Mutant:
    id: str
    kind: str
    description: str
    yaml: str


def _dump(cfg: dict) -> str:
    return yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True)


def _fmt_num(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else f"{x:g}"


def mutants(config_yaml: str) -> list[Mutant]:
    cfg = yaml.safe_load(config_yaml)
    if not isinstance(cfg, dict):
        raise ValueError("config is not a YAML mapping")
    out: list[Mutant] = []

    windows = cfg.get("windows") or {}
    for wname, w in windows.items():
        if not isinstance(w, dict):
            continue
        # flip inclusive flags (skip bounds that are null: the record start/end has no events beyond it)
        for flag, bound in (("start_inclusive", "start"), ("end_inclusive", "end")):
            if flag in w and w.get(bound) is not None:
                m = copy.deepcopy(cfg)
                m["windows"][wname][flag] = not bool(w[flag])
                out.append(Mutant(f"flip_inclusive:windows.{wname}.{flag}", "flip_inclusive",
                                  f"windows.{wname}.{flag}: {w[flag]} -> {not bool(w[flag])}", _dump(m)))
        # shift durations
        for bound in ("start", "end"):
            expr = w.get(bound)
            if not isinstance(expr, str):
                continue
            for i, mt in enumerate(DURATION_RE.finditer(expr)):
                num = float(mt.group("num"))
                for delta in (+1, -1):
                    new_num = num + delta
                    new_expr = expr[: mt.start("num")] + _fmt_num(new_num) + expr[mt.end("num"):]
                    m = copy.deepcopy(cfg)
                    m["windows"][wname][bound] = new_expr
                    out.append(Mutant(f"shift_duration:windows.{wname}.{bound}#{i}{'+' if delta > 0 else '-'}1",
                                      "shift_duration", f"windows.{wname}.{bound}: '{expr}' -> '{new_expr}'", _dump(m)))
        # drop has constraints
        for pred in list((w.get("has") or {}).keys()):
            m = copy.deepcopy(cfg)
            del m["windows"][wname]["has"][pred]
            if not m["windows"][wname]["has"]:
                del m["windows"][wname]["has"]
            out.append(Mutant(f"drop_has:windows.{wname}.has.{pred}", "drop_has",
                              f"windows.{wname}: drop has[{pred}] = {w['has'][pred]}", _dump(m)))

    predicates = cfg.get("predicates") or {}
    for pname, p in predicates.items():
        if not isinstance(p, dict):
            continue
        for flag, bound in (("value_min_inclusive", "value_min"), ("value_max_inclusive", "value_max")):
            if p.get(bound) is None:
                continue
            # a missing (or null) flag means exclusive in ACES, so the threshold still has a flip
            current = bool(p.get(flag))
            shown = p[flag] if p.get(flag) is not None else "not set (exclusive)"
            m = copy.deepcopy(cfg)
            m["predicates"][pname][flag] = not current
            out.append(Mutant(f"flip_inclusive:predicates.{pname}.{flag}", "flip_inclusive",
                              f"predicates.{pname}.{flag}: {shown} -> {not current}", _dump(m)))
    return out
