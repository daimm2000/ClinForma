"""timing: samples selected by codes that are recorded at discharge, after the prediction time.

    python -m clinforma.eval.timing <config.yaml> [--data demo|<parquet>] [--json]

In this data (MIMIC_IV_MEDS 0.5.0) every ``DIAGNOSIS//…``, ``PROCEDURE//ICD//…``, ``DRG//…`` and ``HCPCS//…``
event carries the discharge time of its admission; in the public demo that holds for 4506 of 4506, 667 of
667, 454 of 454 and 58 of 58 events, and for no other code family. A config that selects samples by such
codes after the prediction time uses information that is not in the record when the prediction is made.
ACES runs such a config without complaint, and a reference, a second reference and hidden patients written
from the same hidden spec all repeat it.

``late_code_windows`` runs the config and compares times sample by sample. It reports three forms:

- a ``has`` constraint on such a predicate, in a window that ends after the prediction time. On the window
  that carries the label, a ``has`` on the label predicate itself, or on a predicate it is built from, is
  not looked at, because an outcome may be defined by later codes; any other ``has`` there selects samples
  like a ``has`` anywhere else;
- a window bounded by an event of such a predicate (``start -> p``, ``end <- p``), when that event comes
  after the prediction time: the sample is dropped when the event never comes;
- a trigger on such a predicate, when it comes after the prediction time.

A predicate that matches every event (a pattern over all codes with no value test) is not counted: like
ACES's ``_ANY_EVENT`` it asks whether the record continues.

Evaluation code only. ``check_task`` runs it on a task's reference and prints a warning for the author;
after a batch it can be run on the configs the systems produced. It prints counts only.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

import polars as pl

from clinforma.tools.aces_runner import AcesError, load_config, resolve_dataset
from clinforma.tools.lookup_codes import known_codes

# Code families whose events carry their admission's discharge time (tests/eval/test_timing.py checks the demo).
LATE_PREFIXES = ("DIAGNOSIS//", "PROCEDURE//ICD//", "DRG//", "HCPCS//")
# Text that marks such a family in a regular expression. A pattern may stand for codes that the 100-patient
# demo lacks, so it is judged by its text as well as by the demo codes it matches.
_LATE_MARKERS = ("DIAGNOSIS", "PROCEDURE//ICD", "DRG", "HCPCS", "ICD//")

NO_ROWS = "the config gives no rows on this data, so nothing was compared"
NO_USE = "no trigger, window bound or has constraint uses diagnosis, ICD-procedure, DRG or HCPCS codes"


@dataclass
class LateWindow:
    """One place where a config selects samples by codes recorded at discharge."""

    window: str               # the window's name; "trigger" for the trigger event
    predicate: str
    rows: int                 # samples the config produced on the data
    # Samples in which the window's end (for a bound or the trigger: that event) is after the prediction time.
    # None when there is nothing to compare: ACES ignores the has constraints of a zero-length window.
    rows_after: int | None
    kind: str = "has"         # "has" constraint, event "bound" of the window, or "trigger"

    @property
    def flagged(self) -> bool:
        return bool(self.rows_after)

    def to_text(self) -> str:
        if self.kind == "trigger":
            what, when = f"the trigger is {self.predicate}", "it comes"
        elif self.kind == "bound":
            what, when = f"window {self.window} runs to an event of {self.predicate}", "that event comes"
        else:
            what, when = f"window {self.window} tests {self.predicate}", "ends"
        if self.rows_after is None:
            return f"{what}: not compared (ACES ignores the has constraints of a zero-length window)"
        return (f"{what}: {when} after the prediction time in {self.rows_after} of {self.rows} rows"
                f"{'  <-- uses codes that are not in the record yet' if self.flagged else ''}")


def _regex_hits(rx: str, vocab: frozenset[str]) -> list[str] | None:
    """The vocabulary codes a pattern matches, with the matching ACES itself uses; None for an invalid pattern."""
    try:
        codes = pl.Series("code", sorted(vocab), dtype=pl.String)
        return codes.filter(codes.str.contains(rx)).to_list()
    except Exception:
        return None


def _is_late_code(spec, vocab: frozenset[str]) -> bool:
    """True when a plain predicate's ``code`` (a literal, ``{any: [...]}`` or ``{regex: ...}``) selects a late family."""
    if isinstance(spec, str):
        return spec.startswith(LATE_PREFIXES)
    if not isinstance(spec, dict):
        return False
    if spec.get("any"):
        return any(str(c).startswith(LATE_PREFIXES) for c in spec["any"])
    rx = spec.get("regex")
    if not rx:
        return False
    hits = _regex_hits(rx, vocab) or []
    return any(c.startswith(LATE_PREFIXES) for c in hits) or any(m in rx.upper() for m in _LATE_MARKERS)


def _matches_every_event(predicate, vocab: frozenset[str]) -> bool:
    """True for a plain predicate with a pattern that matches every known code and no value or other-column test."""
    rx = predicate.code.get("regex") if isinstance(predicate.code, dict) else None
    if not rx or predicate.other_cols or predicate.value_min is not None or predicate.value_max is not None:
        return False
    hits = _regex_hits(rx, vocab)
    return bool(vocab) and hits is not None and len(hits) == len(vocab)


def late_code_predicates(cfg, vocab: frozenset[str] | None = None) -> dict[str, list[str]]:
    """Predicate name -> the plain predicates under it whose codes are recorded at discharge (empty if none)."""
    vocab = known_codes() if vocab is None else vocab
    out: dict[str, list[str]] = {}

    def visit(name: str, seen: frozenset[str] = frozenset()) -> list[str]:
        if name in out:
            return out[name]
        p = cfg.predicates.get(name)
        if p is None or name in seen:
            return []
        if p.is_plain:
            late = [name] if _is_late_code(p.code, vocab) and not _matches_every_event(p, vocab) else []
        else:
            late = sorted({q for inp in p.input_predicates for q in visit(inp, seen | {name})})
        out[name] = late
        return late

    for name in cfg.predicates:
        visit(name)
    return out


def _query(config_yaml: str, data_path: str | Path):
    """(parsed config, ACES's own result table). The result keeps one summary column per window."""
    from aces import predicates, query
    from omegaconf import DictConfig

    cfg = load_config(config_yaml)
    data_path = Path(data_path)
    if not data_path.exists():
        raise AcesError(f"FileNotFoundError: dataset not found: {data_path}")
    data_cfg = DictConfig({"path": str(data_path), "standard": "meds", "ts_format": "%Y-%m-%d %H:%M", "prune": True})
    try:
        return cfg, query.query(cfg, predicates.get_predicates_df(cfg, data_cfg))
    except Exception as e:
        raise AcesError(f"{type(e).__name__}: {e}") from e


def late_code_windows(config_yaml: str, data_path: str | Path) -> list[LateWindow]:
    """Every use of late-recorded codes to select samples, with how often it reaches past the prediction time
    on ``data_path`` (see the module docstring). Raises AcesError when the config does not run or has no
    prediction time.
    """
    cfg, result = _query(config_yaml, data_path)
    if not any(w.index_timestamp for w in cfg.windows.values()):
        raise AcesError("ConfigError: no window sets `index_timestamp` (start or end), so there is no prediction time")
    late = late_code_predicates(cfg)
    rows = result.height

    def after(column: str, field: str | None = None) -> int | None:
        """Samples whose time in ``column`` is after the prediction time; None when ACES kept no such column."""
        if rows == 0:
            return 0
        if column not in result.columns or "index_timestamp" not in result.columns:
            return None
        t = result[column] if field is None else result[column].struct.field(field)
        return int((t > result["index_timestamp"]).fill_null(False).sum())

    out = []
    # the trigger: the sample exists only because of this event
    if late.get(cfg.trigger.predicate):
        out.append(LateWindow("trigger", cfg.trigger.predicate, rows, after("trigger"), kind="trigger"))
    for wname, w in cfg.windows.items():
        # has constraints; on the label window, not those on the label predicate or on a predicate it is built from
        names = [p for p in (w.has or {}) if late.get(p)]
        if w.label:
            own = set(late.get(w.label, []))
            names = [p for p in names if not set(late[p]) <= own]
        if names:
            # ACES keeps a window's span in the summary of the bound that is defined relative to the other one
            side = "end" if w.root_node == "start" else "start"
            n_after = after(f"{wname}.{side}_summary", "timestamp_at_end")
            out += [LateWindow(wname, p, rows, n_after) for p in names]
        # a bound on an event of such a predicate: "start -> p" looks forward, "end <- p" backward ("-p")
        for side, expr in (("start", w.start_endpoint_expr), ("end", w.end_endpoint_expr)):
            event = getattr(expr, "end_event", None) or ""
            if late.get(event.lstrip("-")):
                field = "timestamp_at_start" if event.startswith("-") else "timestamp_at_end"
                out.append(LateWindow(wname, event.lstrip("-"), rows, after(f"{wname}.{side}_summary", field),
                                      kind="bound"))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Find samples selected by codes recorded at discharge (diagnosis, "
                                             "ICD-procedure, DRG, HCPCS) after the prediction time. Exit code 0: "
                                             "none; 1: some; 2: the check could not be made.")
    ap.add_argument("config", help="path to an ACES task config (YAML)")
    ap.add_argument("--data", default="demo", help='"demo" (default) or a MEDS parquet file')
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    def cannot(message: str) -> int:
        print(json.dumps({"error": message}) if args.json else f"ERROR: {message}")
        return 2

    try:
        found = late_code_windows(Path(args.config).read_text(), resolve_dataset(args.data))
    except AcesError as e:
        return cannot(str(e))
    except OSError as e:
        return cannot(f"{type(e).__name__}: {e}")
    if found and found[0].rows == 0:
        return cannot(NO_ROWS)
    if args.json:
        print(json.dumps([{**asdict(f), "flagged": f.flagged} for f in found], indent=2))
    elif not found:
        print(NO_USE)
    else:
        for f in found:
            print(f.to_text())
    return 1 if any(f.flagged for f in found) else 0


if __name__ == "__main__":
    sys.exit(main())
