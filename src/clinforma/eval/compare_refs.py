"""compare_refs: compare a task's reference config with a second, independently written config.

    python -m clinforma.eval.compare_refs <task_folder> [--other reference_b.yaml] [--all] [--json]

Both configs run on the public demo data and on the task's hidden patients (``timelines.yaml``).
The output lists every patient whose rows differ, with the rows each config gives and, for hidden
patients, the expected rows. A difference means that at least one config does not implement
``hidden_spec.yaml``, or that ``hidden_spec.yaml`` does not determine the rows; the author settles each
one against ``hidden_spec.yaml``.

Part of the task-authoring kit (``docs/task_authoring.md``): only the task author runs it, so it prints
patient-level rows. Exit code 0 when the two configs give the same rows on both data sets, 1 when they
differ, 2 when a file is missing or a config does not run.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path

import yaml
from pydantic import ValidationError

from clinforma.eval.compare import compare_rows, row_counter
from clinforma.paths import demo_data_path
from clinforma.spec import Timelines
from clinforma.tools.aces_runner import AcesError, run_aces_df
from clinforma.tools.timelines import build_timeline


@dataclass
class PatientDiff:
    subject_id: int
    reference: list[str]
    other: list[str]
    expected: list[str] | None = None      # hidden patients only


@dataclass
class RefComparison:
    task: str
    other: str
    error: str | None = None
    demo_rows: tuple[int, int] | None = None          # (reference, other)
    demo_positive: tuple[int, int] | None = None
    demo_diffs: list[PatientDiff] = field(default_factory=list)
    hidden_patients: int = 0
    hidden_diffs: list[PatientDiff] = field(default_factory=list)

    @property
    def same(self) -> bool:
        return self.error is None and not self.demo_diffs and not self.hidden_diffs

    def to_text(self, show: int | None = 20) -> str:
        head = f"compare_refs {self.task}: reference.yaml vs {self.other}"
        if self.error:
            return f"{head}: ERROR\n  {self.error}"
        lines = [f"{head}: {'SAME' if self.same else 'DIFFERENT'}"]
        (ra, rb), (pa, pb) = self.demo_rows, self.demo_positive
        demo = "identical" if not self.demo_diffs else f"{len(self.demo_diffs)} patient(s) differ"
        lines.append(f"  demo data: {ra} rows ({pa} positive) vs {rb} rows ({pb} positive); {demo}")
        lines += self._patients(self.demo_diffs, show)
        hid = "identical" if not self.hidden_diffs else f"{len(self.hidden_diffs)} of {self.hidden_patients} differ"
        lines.append(f"  hidden patients: {hid}")
        lines += self._patients(self.hidden_diffs, show)
        return "\n".join(lines)

    def _patients(self, diffs: list[PatientDiff], show: int | None) -> list[str]:
        out = []
        for d in diffs[:show]:
            out.append(f"    patient {d.subject_id}:")
            out.append(f"      reference.yaml: {', '.join(d.reference) or 'no rows'}")
            out.append(f"      {self.other}: {', '.join(d.other) or 'no rows'}")
            if d.expected is not None:
                out.append(f"      expected: {', '.join(d.expected) or 'no rows'}")
        if show is not None and len(diffs) > show:
            out.append(f"    ... {len(diffs) - show} more (use --all)")
        return out


def _fmt(rows: Counter, sid: int) -> list[str]:
    mine = sorted((t, lab, n) for (s, t, lab), n in rows.items() if s == sid)
    return [f"{t:%Y-%m-%d %H:%M} {lab}" + (f" x{n}" if n > 1 else "") for t, lab, n in mine]


def _diffs(a: Counter, b: Counter, expected: Counter | None = None) -> list[PatientDiff]:
    d = compare_rows(a, b)
    sids = sorted({r[0] for r in d.missing + d.extra} | {r[0] for r in d.wrong_label} | {r[0] for r in d.duplicates})
    return [PatientDiff(s, _fmt(a, s), _fmt(b, s), _fmt(expected, s) if expected is not None else None) for s in sids]


def compare_refs(folder: str | Path, other: str | Path | None = None) -> RefComparison:
    folder = Path(folder)
    other_path = Path(other) if other else folder / "reference_b.yaml"
    cmp = RefComparison(task=folder.name, other=other_path.name)
    missing = [str(p) for p in (folder / "reference.yaml", folder / "timelines.yaml", other_path) if not p.exists()]
    if missing:
        cmp.error = "missing file(s): " + ", ".join(missing)
        return cmp
    ref_yaml, other_yaml = (folder / "reference.yaml").read_text(), other_path.read_text()
    try:
        timelines = Timelines.model_validate(yaml.safe_load((folder / "timelines.yaml").read_text()))
    except (ValidationError, yaml.YAMLError) as e:
        cmp.error = f"timelines.yaml: {e}"
        return cmp
    with tempfile.TemporaryDirectory() as tmp:
        built = build_timeline([p.as_timeline_input() for p in timelines.patients], out_path=str(Path(tmp) / "hidden.parquet"))
        if not built["ok"]:
            cmp.error = f"timelines.yaml does not build: {built['errors'] or built['unknown_codes']}"
            return cmp
        runs = {}
        for name, text in (("reference.yaml", ref_yaml), (other_path.name, other_yaml)):
            try:
                runs[name] = (row_counter(run_aces_df(text, demo_data_path())), row_counter(run_aces_df(text, built["path"])))
            except AcesError as e:
                cmp.error = f"{name} does not run: {e}"
                return cmp
    (demo_a, hid_a), (demo_b, hid_b) = runs["reference.yaml"], runs[other_path.name]
    cmp.demo_rows = (sum(demo_a.values()), sum(demo_b.values()))
    cmp.demo_positive = tuple(sum(n for (_, _, lab), n in c.items() if lab) for c in (demo_a, demo_b))
    cmp.demo_diffs = _diffs(demo_a, demo_b)
    expected = Counter((p.subject_id, e.prediction_time, e.label) for p in timelines.patients for e in p.expected)
    cmp.hidden_patients = len(timelines.patients)
    cmp.hidden_diffs = _diffs(hid_a, hid_b, expected)
    return cmp


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Compare a task's reference.yaml with a second config, row by row.")
    ap.add_argument("folders", nargs="+", help="task folder(s)")
    ap.add_argument("--other", default="reference_b.yaml",
                    help="the second config: a file name inside each task folder (default reference_b.yaml)")
    ap.add_argument("--all", action="store_true", help="list every differing patient (default: the first 20)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    code = 0
    for f in args.folders:
        cmp = compare_refs(f, Path(f) / args.other)
        code = max(code, 2 if cmp.error else (0 if cmp.same else 1))
        print(json.dumps({**asdict(cmp), "same": cmp.same}, indent=2, default=str) if args.json
              else cmp.to_text(None if args.all else 20))
    return code


if __name__ == "__main__":
    sys.exit(main())
