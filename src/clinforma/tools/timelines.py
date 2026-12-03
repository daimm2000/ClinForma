"""build_timeline: turn synthetic patients (timelines.yaml shape) into a MEDS parquet file.

Input shape, per patient:
    {"subject_id": 9000001, "events": [{"time": "2170-03-01 08:00", "code": "...", "value": 1.2}, ...]}
``time`` may be "YYYY-MM-DD HH:MM[:SS]", "YYYY-MM-DD" (midnight) or null for static codes
(e.g. GENDER//F). Other patient keys (probes, note, expected) are ignored here.
Every code is checked against the demo vocabulary.
"""

from __future__ import annotations

import tempfile
from datetime import datetime
from pathlib import Path

import polars as pl

from clinforma.tools.lookup_codes import known_codes

MIN_SYNTHETIC_ID = 9_000_001
MAX_SYNTHETIC_ID = 9_999_999  # MIMIC-IV subject_ids are 10,000,000-19,999,999
MEDS_SCHEMA = {
    "subject_id": pl.Int64,
    "time": pl.Datetime("us"),
    "code": pl.String,
    "numeric_value": pl.Float32,
    "text_value": pl.String,
}
_TIME_FORMATS = ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d")


class TimelineError(ValueError):
    pass


def parse_time(value) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value
    s = str(value).strip()
    for fmt in _TIME_FORMATS:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    raise TimelineError(f"unparseable time {value!r} (use 'YYYY-MM-DD HH:MM')")


def _collect(patients: list[dict]) -> tuple[list[tuple], list[str]]:
    rows, errors = [], []
    seen_ids = set()
    for i, p in enumerate(patients or []):
        sid = p.get("subject_id")
        if not isinstance(sid, int) or isinstance(sid, bool):
            errors.append(f"patient #{i}: subject_id must be an integer, got {sid!r}")
            continue
        if not MIN_SYNTHETIC_ID <= sid <= MAX_SYNTHETIC_ID:
            errors.append(f"patient {sid}: synthetic subject_id must be in 9000001..9999999 (never a MIMIC id)")
            continue
        if sid in seen_ids:
            errors.append(f"patient {sid}: duplicate subject_id")
            continue
        seen_ids.add(sid)
        events = p.get("events") or []
        if not events:
            errors.append(f"patient {sid}: no events")
        for j, ev in enumerate(events):
            code = ev.get("code")
            if not code or not isinstance(code, str):
                errors.append(f"patient {sid} event #{j}: missing code")
                continue
            try:
                t = parse_time(ev.get("time"))
            except TimelineError as e:
                errors.append(f"patient {sid} event #{j} ({code}): {e}")
                continue
            value = ev.get("value", ev.get("numeric_value"))
            if value is not None:
                try:
                    value = float(value)
                except (TypeError, ValueError):
                    errors.append(f"patient {sid} event #{j} ({code}): value {value!r} is not a number")
                    continue
            rows.append((sid, t, code, value, ev.get("text")))
    return rows, errors


def timelines_to_frame(patients: list[dict]) -> pl.DataFrame:
    """Convert patients to a MEDS frame. Raises TimelineError on malformed input."""
    rows, errors = _collect(patients)
    if errors:
        raise TimelineError("; ".join(errors))
    return _frame(rows)


def _frame(rows: list[tuple]) -> pl.DataFrame:
    df = pl.DataFrame(rows, schema=list(MEDS_SCHEMA.items()), orient="row")
    return df.sort("subject_id", "time", nulls_last=False, maintain_order=True)


def build_timeline(patients: list[dict], out_path: str | None = None) -> dict:
    """Write synthetic patients to a MEDS parquet file and validate their codes.

    Returns {"ok", "path", "n_patients", "n_events", "unknown_codes", "errors", "warnings"}.
    ``ok`` is False when any patient is malformed or any code is not in the demo
    vocabulary; the file is still written when the input could be parsed.
    """
    rows, errors = _collect(patients)
    vocab = known_codes()
    unknown = sorted({r[2] for r in rows if r[2] not in vocab})
    warnings = []
    by_subject: dict[int, list[str]] = {}
    for r in rows:
        by_subject.setdefault(r[0], []).append(r[2])
    for sid, codes in by_subject.items():
        if "MEDS_BIRTH" not in codes:
            warnings.append(f"patient {sid}: no MEDS_BIRTH event (age criteria cannot be evaluated)")
    path = None
    if rows:
        if out_path is None:
            out_path = str(Path(tempfile.mkdtemp(prefix="clinforma_tl_")) / "timeline.parquet")
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        _frame(rows).write_parquet(out_path)
        path = str(out_path)
    return {
        "ok": not errors and not unknown and bool(rows),
        "path": path,
        "n_patients": len(by_subject),
        "n_events": len(rows),
        "unknown_codes": unknown,
        "errors": errors,
        "warnings": warnings,
    }
