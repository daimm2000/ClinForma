"""Row-level comparison of ACES outputs with expected rows.

Rows are keyed by (subject_id, prediction_time); the value is the boolean label.
Comparisons are multiset-aware: ACES can emit two rows with the same key (for example two
triggers at the same minute that resolve to the same discharge), and a plain dict would
silently merge them.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Mapping, Union

import polars as pl

from clinforma.spec import Timelines

RowKey = tuple[int, datetime]
RowTriple = tuple[int, datetime, bool]
Rows = Union[pl.DataFrame, Mapping[RowKey, bool], Counter]


@dataclass
class RowDiff:
    missing: list[RowTriple] = field(default_factory=list)   # expected, not produced
    extra: list[RowTriple] = field(default_factory=list)     # produced, not expected
    wrong_label: list[tuple[int, datetime, bool, bool]] = field(default_factory=list)  # (sid, t, expected, actual)
    # same key produced a different number of times (or with mixed labels): (sid, t, n_actual, n_expected)
    duplicates: list[tuple[int, datetime, int, int]] = field(default_factory=list)

    @property
    def equal(self) -> bool:
        return not (self.missing or self.extra or self.wrong_label or self.duplicates)

    def summary(self) -> str:
        parts = []
        for sid, t, lab in self.missing:
            parts.append(f"missing row {sid} @ {t:%Y-%m-%d %H:%M} (expected label {lab})")
        for sid, t, lab in self.extra:
            parts.append(f"unexpected row {sid} @ {t:%Y-%m-%d %H:%M} (label {lab})")
        for sid, t, exp, act in self.wrong_label:
            parts.append(f"wrong label {sid} @ {t:%Y-%m-%d %H:%M}: expected {exp}, got {act}")
        for sid, t, n_act, n_exp in self.duplicates:
            parts.append(f"duplicate rows {sid} @ {t:%Y-%m-%d %H:%M}: {n_act} produced, {n_exp} expected")
        return "; ".join(parts) if parts else "match"


def df_to_rows(df: pl.DataFrame) -> dict[RowKey, bool]:
    """Key -> label. Duplicate keys collapse (last wins): use row_counter for comparisons."""
    if df.height == 0:
        return {}
    return {(int(r["subject_id"]), r["prediction_time"]): bool(r["label"]) for r in df.iter_rows(named=True)}


def row_counter(rows: Rows) -> Counter:
    """Multiset of (subject_id, prediction_time, label) triples."""
    if isinstance(rows, Counter):
        return Counter(rows)
    if isinstance(rows, pl.DataFrame):
        if rows.height == 0:
            return Counter()
        return Counter((int(r["subject_id"]), r["prediction_time"], bool(r["label"])) for r in rows.iter_rows(named=True))
    return Counter((int(k[0]), k[1], bool(v)) for k, v in rows.items())


def expected_rows(timelines: Timelines) -> dict[RowKey, bool]:
    out: dict[RowKey, bool] = {}
    for p in timelines.patients:
        for e in p.expected:
            out[(p.subject_id, e.prediction_time)] = e.label
    return out


def _by_key(c: Counter) -> dict[RowKey, list[bool]]:
    out: dict[RowKey, list[bool]] = {}
    for (sid, t, lab), n in c.items():
        out.setdefault((sid, t), []).extend([lab] * n)
    return {k: sorted(v) for k, v in out.items()}


def compare_rows(actual: Rows, expected: Rows) -> RowDiff:
    act, exp = _by_key(row_counter(actual)), _by_key(row_counter(expected))
    d = RowDiff()
    for key in sorted(set(act) | set(exp)):
        a, e = act.get(key, []), exp.get(key, [])
        if a == e:
            continue
        if not a:
            d.missing.extend((key[0], key[1], lab) for lab in e)
        elif not e:
            d.extra.extend((key[0], key[1], lab) for lab in a)
        elif len(a) == len(e) == 1:
            d.wrong_label.append((key[0], key[1], e[0], a[0]))
        else:
            d.duplicates.append((key[0], key[1], len(a), len(e)))
    return d


def per_patient_diffs(actual: Rows, timelines: Timelines) -> dict[int, RowDiff]:
    """Diff per patient; returns only the patients whose rows do not match."""
    act = row_counter(actual)
    out = {}
    for p in timelines.patients:
        exp = Counter((p.subject_id, e.prediction_time, e.label) for e in p.expected)
        mine = Counter({k: n for k, n in act.items() if k[0] == p.subject_id})
        d = compare_rows(mine, exp)
        if not d.equal:
            out[p.subject_id] = d
    return out


def jaccard(a: Rows, b: Rows) -> float:
    """Multiset Jaccard over (subject_id, prediction_time, label) triples; 1.0 when both are empty."""
    ca, cb = row_counter(a), row_counter(b)
    union = sum((ca | cb).values())
    if union == 0:
        return 1.0
    return sum((ca & cb).values()) / union
