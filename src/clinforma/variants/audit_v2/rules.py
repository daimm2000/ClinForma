"""The record rules in code: stays, facts from the first-wave patients, record structures, statements and the
writer's code checks. Pure functions: no LLM, no ACES.

A stay of kind K runs from a K admission record to the next K end record (hospital: HOSPITAL_ADMISSION// to
HOSPITAL_DISCHARGE//; ICU: ICU_ADMISSION// to ICU_DISCHARGE//). Only timed events count, sorted by time.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from clinforma.spec import parse_dt

KINDS = {"hospital": ("HOSPITAL_ADMISSION//", "HOSPITAL_DISCHARGE//"),
         "icu": ("ICU_ADMISSION//", "ICU_DISCHARGE//")}
KIND_NAME = {"hospital": "hospital", "icu": "ICU"}
DEATH = "MEDS_DEATH"
BIRTH = "MEDS_BIRTH"
RULES = ("A", "B", "C")
RULE_RECORDS = {"A": ("death_without_discharge",),
                "B": ("admitted_again_while_open",),
                "C": ("admitted_at_discharge_minute", "admitted_again_while_open", "second_discharge")}
MIN_EVENTS, MAX_EVENTS = 4, 15
TIME_FMT = "%Y-%m-%d %H:%M"

STAYS_RE = re.compile(
    r"\b(?:stays?|admi(?:t|ts|tted|tting|ssions?)|readmi\w*|discharg\w*|icu|intensive care|inpatients?"
    r"|hospitali[sz]\w*)\b|(?:HOSPITAL|ICU)_(?:ADMISSION|DISCHARGE)", re.IGNORECASE)

CODES_SUFFIX = ". Use exact codes from the spec's evidence or the data reference."


# ---------------------------------------------------------------------------
# Events and stays
# ---------------------------------------------------------------------------

def mentions_stays(text: str) -> str | None:
    """The first word of ``text`` that ties it to a stay, an admission, a discharge or an ICU stay; else None."""
    m = STAYS_RE.search(text or "")
    return m.group(0) if m else None


def timed(events) -> list[tuple[datetime, str]]:
    """The timed events as (time, code), sorted."""
    return sorted((parse_dt(e.time), e.code) for e in events if e.time)


def _times(ev: list[tuple[datetime, str]], prefix: str) -> list[datetime]:
    return sorted(t for t, c in ev if c.startswith(prefix))


def admissions(ev, kind: str) -> list[datetime]:
    return _times(ev, KINDS[kind][0])


def ends(ev, kind: str) -> list[datetime]:
    return _times(ev, KINDS[kind][1])


def deaths(ev) -> list[datetime]:
    return _times(ev, DEATH)


def fmt(t: datetime) -> str:
    return t.strftime(TIME_FMT)


def _units(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def fmt_delta(d: timedelta) -> str:
    """A duration in whole days, else in hours (and minutes)."""
    m = int(d.total_seconds() // 60)
    if m and m % 1440 == 0:
        return _units(m // 1440, "day")
    h, mm = divmod(m, 60)
    if not h:
        return _units(mm, "minute")
    return _units(h, "hour") + (f" {_units(mm, 'minute')}" if mm else "")


# ---------------------------------------------------------------------------
# Record structures (for the patient's stay kind K)
# ---------------------------------------------------------------------------

def open_death(ev, kind: str) -> tuple[datetime, datetime] | None:
    """(a, d) for rule A: d is the first death, a the latest K admission before it, and no K end record comes after
    a. None when the record is not a death during an open K stay."""
    ds = deaths(ev)
    if not ds:
        return None
    d = ds[0]
    before = [a for a in admissions(ev, kind) if a < d]
    if not before:
        return None
    a = before[-1]
    if any(e > a for e in ends(ev, kind)):
        return None
    return a, d


def admitted_again_while_open(ev, kind: str) -> bool:
    """Rule B: K admissions a1 < a2 with no K end record and no death in (a1, a2]."""
    adm, stops = admissions(ev, kind), ends(ev, kind) + deaths(ev)
    for a1 in adm:
        later = [a for a in adm if a > a1]
        if later and not any(a1 < x <= later[0] for x in stops):
            return True
    return False


def first_stay(ev, kind: str) -> tuple[datetime, datetime] | None:
    """(a0, e0): the earliest K admission and the first K end record after it; None when either is missing."""
    adm = admissions(ev, kind)
    if not adm:
        return None
    a0 = adm[0]
    later = [e for e in ends(ev, kind) if e > a0]
    return (a0, later[0]) if later else None


def second_end(ev, kind: str) -> datetime | None:
    """Rule C: the first K end record e1 after the first stay's end record e0 with no K admission in [e0, e1].

    The plan wrote (e0, e1]; an admission at e0 itself (a same-minute handover) starts a new stay, so the end record
    that follows it closes that stay and is not a second end record of the first stay."""
    fs = first_stay(ev, kind)
    if fs is None:
        return None
    _, e0 = fs
    adm = admissions(ev, kind)
    for e1 in ends(ev, kind):
        if e1 > e0 and not any(e0 <= a <= e1 for a in adm):
            return e1
    return None


def has_record(rule: str, record: str, kind: str, ev) -> bool:
    """Whether the patient's timeline has the irregular record its rule and record name."""
    if rule == "A":
        return open_death(ev, kind) is not None
    if rule == "B":
        return admitted_again_while_open(ev, kind)
    fs = first_stay(ev, kind)
    if fs is None:
        return False
    a0, e0 = fs
    adm = admissions(ev, kind)
    if record == "admitted_at_discharge_minute":
        return e0 in adm
    if record == "admitted_again_while_open":
        return any(a0 < a < e0 for a in adm)
    if record == "second_discharge":
        return second_end(ev, kind) is not None
    return False


def structure_message(i: int, rule: str, record: str, kind: str) -> str:
    k = KIND_NAME[kind]
    head = f"patients[{i}] (rule {rule}, {k} stay)"
    if rule == "A":
        return f"{head}: no death during an open {k} stay with no {k} end record after it"
    if rule == "B":
        return f"{head}: no second {k} admission while the first {k} stay is open"
    if record == "admitted_at_discharge_minute":
        return f"{head}: no {k} admission at the minute of the first {k} stay's end record"
    if record == "admitted_again_while_open":
        return f"{head}: no {k} admission between the first {k} admission and its end record"
    return f"{head}: no second {k} end record after the first stay's end record without an admission between"


# ---------------------------------------------------------------------------
# Facts from the first-wave patients
# ---------------------------------------------------------------------------

@dataclass
class Facts:
    n_patients: int = 0
    n_rows: int = 0
    anchors: dict[str, Counter] = field(default_factory=lambda: {k: Counter() for k in KINDS})
    every_stay: int | None = None          # a patient with rows for more than one stay of one kind (rule-C gate)
    death_after_min: timedelta | None = None

    def anchor_set(self, kind: str) -> set[str]:
        return {a for a, n in self.anchors.get(kind, Counter()).items() if n}

    def to_dict(self) -> dict:
        return {"n_patients": self.n_patients, "n_rows": self.n_rows,
                "anchors": {k: dict(v) for k, v in self.anchors.items() if v},
                "every_stay": self.every_stay,
                "death_after_min_minutes": (None if self.death_after_min is None
                                            else int(self.death_after_min.total_seconds() // 60))}


def compute_facts(patients) -> Facts:
    """Where the first wave's expected prediction times sit relative to stays, whether one patient expects rows for
    more than one stay of one kind, and the earliest death after a kept prediction time."""
    f = Facts(n_patients=len(patients))
    for i, p in enumerate(patients):
        ev = timed(p.events)
        rows = [parse_dt(r.prediction_time) for r in p.expected]
        f.n_rows += len(rows)
        for kind in KINDS:
            adm, en = admissions(ev, kind), ends(ev, kind)
            for t in rows:
                if t in en:
                    f.anchors[kind]["at_end"] += 1
                    continue
                for a in adm:
                    nxt = [e for e in en if e >= a]
                    if a <= t and nxt and t < nxt[0]:
                        f.anchors[kind]["inside"] += 1
                        break
            if f.every_stay is None and len(adm) >= 2 and len(rows) >= 2:
                f.every_stay = i
        ds = deaths(ev)
        for t in rows:
            after = [d for d in ds if d > t]
            if after and (f.death_after_min is None or after[0] - t < f.death_after_min):
                f.death_after_min = after[0] - t
    return f


def _rows(n: int) -> str:
    return f"{n} row{'' if n == 1 else 's'}"


def facts_text(f: Facts) -> str:
    lines = ["# Facts from the team's other test patients (computed by code)",
             f"- {f.n_patients} patients with {f.n_rows} expected rows; the config passed all of them."]
    places = []
    for kind in KINDS:
        k = KIND_NAME[kind]
        art = "an" if k[0] in "AEIOU" else "a"
        c = f.anchors.get(kind, Counter())
        if c.get("inside"):
            places.append(f"inside {art} {k} stay ({_rows(c['inside'])})")
        if c.get("at_end"):
            places.append(f"at {art} {k} end record ({_rows(c['at_end'])})")
    lines.append("- Where prediction times sit: " + ("; ".join(places) if places
                                                     else "neither inside a stay nor at a stay's end record") + ".")
    if f.every_stay is None:
        lines.append("- Rows for more than one stay of one patient: none.")
    else:
        lines.append(f"- Rows for more than one stay of one patient: yes (patient #{f.every_stay}), so the spec "
                     "samples every stay and rule C does not apply.")
    if f.death_after_min is not None:
        lines.append(f"- The earliest death after a prediction time that still kept its row came "
                     f"{fmt_delta(f.death_after_min)} after it.")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Statements
# ---------------------------------------------------------------------------

def holds(actual, p) -> bool:
    """Whether the rows a config produced for patient ``p`` agree with its statements. Only whether samples exist
    at the stated times is checked: labels, duplicates and other rows are ignored."""
    times = {parse_dt(t) for t, *_ in actual}
    if p.no_samples:
        return not actual
    return ({parse_dt(t) for t in p.sample_at} <= times
            and not ({parse_dt(t) for t in p.no_sample_at} & times))


def statement_messages(i: int, p, f: Facts, ev) -> list[str]:
    """Checks that the statements fit where the team's predictions sit (only when the first wave has rows at or
    inside stays of the patient's kind)."""
    anchors = f.anchor_set(p.stay)
    if not anchors:
        return []
    k = KIND_NAME[p.stay]
    s_at = [parse_dt(t) for t in p.sample_at]
    n_at = [parse_dt(t) for t in p.no_sample_at]
    out = []
    if p.rule == "A":
        a, d = open_death(ev, p.stay)
        if "inside" in anchors:
            if not s_at or not all(a < t < d for t in s_at):
                out.append(f"patients[{i}] (rule A): predictions sit inside the {k} stay, so state sample_at with "
                           "times after the admission and before the death")
            D = f.death_after_min
            if D is not None and s_at and any(d - t < D for t in s_at):
                out.append(f"patients[{i}] (rule A): put the death at least {fmt_delta(D)} after the prediction "
                           "time; the team's other patients show that an earlier death can leave the stay out")
        elif not (p.no_samples or d in s_at or d in n_at):
            out.append(f"patients[{i}] (rule A): predictions sit at {k} end records, so state the death time in "
                       "sample_at or no_sample_at, or state no_samples")
    elif p.rule == "B":
        if not (n_at or p.no_samples):
            out.append(f"patients[{i}] (rule B): state no_sample_at or no_samples")
    else:
        a0, e0 = first_stay(ev, p.stay)
        if not s_at:
            out.append(f"patients[{i}] (rule C): state sample_at for the first stay's sample")
        if anchors == {"at_end"}:
            if e0 not in s_at:
                out.append(f"patients[{i}] (rule C): sample_at must hold the first stay's end record time {fmt(e0)}")
            if p.record == "second_discharge":
                e1 = second_end(ev, p.stay)
                if e1 not in n_at:
                    out.append(f"patients[{i}] (rule C): no_sample_at must hold the second end record time {fmt(e1)}")
        elif anchors == {"inside"}:
            if s_at and not all(a0 <= t < e0 for t in s_at):
                out.append(f"patients[{i}] (rule C): sample_at times must fall inside the first stay")
    return out


# ---------------------------------------------------------------------------
# The writer's code checks
# ---------------------------------------------------------------------------

def patient_messages(i: int, p, f: Facts, kc: frozenset[str]) -> list[str]:
    out = []
    ev = timed(p.events)
    if p.record not in RULE_RECORDS[p.rule]:
        out.append(f"patients[{i}]: record {p.record} does not belong to rule {p.rule}")
    elif not has_record(p.rule, p.record, p.stay, ev):
        out.append(structure_message(i, p.rule, p.record, p.stay))
    else:
        out += statement_messages(i, p, f, ev)
    bad = sorted({e.code for e in p.events if e.time is not None and e.code not in kc})
    if bad:
        out.append(f"patients[{i}]: codes not in the demo vocabulary: {', '.join(bad)}{CODES_SUFFIX}")
    births = [t for t, c in ev if c == BIRTH]
    if not ev or not births or births[0] != ev[0][0]:
        out.append(f"patients[{i}]: the first event must be MEDS_BIRTH")
    if not MIN_EVENTS <= len(p.events) <= MAX_EVENTS:
        out.append(f"patients[{i}]: use {MIN_EVENTS}-{MAX_EVENTS} events")
    return out


def writer_messages(out, f: Facts, stays_match: str | None, kc: frozenset[str]) -> list[str]:
    """Every problem code finds in the writer's reply (§3.5 of the plan), in a fixed order."""
    msgs = []
    declared = [r.rule for r in out.rules]
    if sorted(declared) != list(RULES):
        msgs.append("rules: give exactly one entry for each of A, B and C")
    applies = {r.rule: r.applies for r in out.rules}
    if applies.get("A") is False and stays_match:
        msgs.append(f"rule A applies: the spec mentions stays ('{stays_match}')")
    if applies.get("C") and f.every_stay is not None:
        msgs.append("rule C does not apply: the team's other test patients expect rows for more than one stay of "
                    "one patient, so the spec samples every stay")
    tested = {x: [i for i, p in enumerate(out.patients) if p.rule == x] for x in RULES}
    for x in RULES:
        if x not in applies:
            continue
        if applies[x] and not tested[x]:
            msgs.append(f"rule {x} applies but no patient tests it")
        if not applies[x]:
            msgs += [f"rule {x} does not apply but patients[{i}] tests it" for i in tested[x]]
    if applies.get("C") and tested["C"]:
        have = {out.patients[i].record for i in tested["C"]}
        missing = [r for r in RULE_RECORDS["C"] if r not in have]
        if missing:
            msgs.append("rule C needs one patient for each record: " + ", ".join(RULE_RECORDS["C"])
                        + f" (missing: {', '.join(missing)})")
    for i, p in enumerate(out.patients):
        msgs += patient_messages(i, p, f, kc)
    return msgs
