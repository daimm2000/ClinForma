"""timing: criteria on codes that are recorded at discharge, tested past the prediction time.

    python -m clinforma.eval.timing <config.yaml> [--data demo|<parquet>] [--json]

In this data (MIMIC_IV_MEDS 0.5.0) every ``DIAGNOSIS//…``, ``PROCEDURE//ICD//…``, ``DRG//…`` and ``HCPCS//…``
event carries the discharge time of its admission; in the public demo that holds for 4506 of 4506, 667 of
667, 454 of 454 and 58 of 58 events. A window that tests such codes and ends after the prediction time
selects samples by information that is not in the record when the prediction is made. ACES runs such a
config without complaint, and a reference, a second reference and hidden patients written from the same
hidden spec all repeat it.

``late_code_windows`` finds these windows by running the config: for every window with a ``has`` constraint
on such a predicate, it compares the window's end with the prediction time, sample by sample. A window
that carries the label is not looked at: an outcome may be defined by later codes.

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
# Used only for a regular expression that matches no demo code at all.
_LATE_MARKERS = ("DIAGNOSIS", "PROCEDURE//ICD", "DRG", "HCPCS")


@dataclass
class LateWindow:
    """One ``has`` constraint on codes recorded at discharge."""

    window: str
    predicate: str
    rows: int          # samples the config produced on the data
    rows_after: int    # samples whose window ends after the prediction time

    @property
    def flagged(self) -> bool:
        return self.rows_after > 0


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
    try:
        codes = pl.Series("code", sorted(vocab), dtype=pl.String)
        hits = codes.filter(codes.str.contains(rx)).to_list()      # the matching ACES itself uses
    except Exception:
        hits = []
    if hits:
        return any(c.startswith(LATE_PREFIXES) for c in hits)
    return any(m in rx for m in _LATE_MARKERS)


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
            late = [name] if _is_late_code(p.code, vocab) else []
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
    """Every ``has`` constraint on late-recorded codes, outside the label window, with how often its window
    ends after the prediction time on ``data_path``. Raises AcesError when the config does not run.
    """
    cfg, result = _query(config_yaml, data_path)
    late = late_code_predicates(cfg)
    out = []
    for wname, w in cfg.windows.items():
        if w.label:
            continue
        names = [p for p in (w.has or {}) if late.get(p)]
        if not names:
            continue
        # ACES keeps a window's span in the summary of the bound that is defined relative to the other one
        col = f"{wname}.{'end' if w.root_node == 'start' else 'start'}_summary"
        after = 0
        if result.height and col in result.columns and "index_timestamp" in result.columns:
            end = result[col].struct.field("timestamp_at_end")
            after = int((end > result["index_timestamp"]).fill_null(False).sum())
        out += [LateWindow(wname, p, result.height, after) for p in names]
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Find windows that test codes recorded at discharge and end after "
                                             "the prediction time.")
    ap.add_argument("config", help="path to an ACES task config (YAML)")
    ap.add_argument("--data", default="demo", help='"demo" (default) or a MEDS parquet file')
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    try:
        found = late_code_windows(Path(args.config).read_text(), resolve_dataset(args.data))
    except AcesError as e:
        print(f"ERROR: {e}")
        return 2
    flagged = [f for f in found if f.flagged]
    if args.json:
        print(json.dumps([{**asdict(f), "flagged": f.flagged} for f in found], indent=2))
    elif not found:
        print("no window tests diagnosis, ICD-procedure, DRG or HCPCS codes outside the label window")
    else:
        for f in found:
            print(f"window {f.window} tests {f.predicate}: ends after the prediction time in "
                  f"{f.rows_after} of {f.rows} rows{'  <-- uses codes that are not in the record yet' if f.flagged else ''}")
    return 1 if flagged else 0


if __name__ == "__main__":
    sys.exit(main())
