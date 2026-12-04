"""check_task: validate one task folder (brief §5.1).

    python -m clinforma.eval.check_task eval/tasks/dev/<task_id> [--no-mutation] [--json]

Checks, in order:
1. the six files exist and parse; decision-point keys are valid; must_ask keys are in hidden_spec;
2. every timeline code exists in the demo vocabulary;
3. reference.yaml loads in ACES;
4. reference.yaml on the hidden patients reproduces every expected row;
5. reference.yaml on the demo data: rows and positives (warn on 0 rows or a single label);
6. mutation check: every mutant must change the output on some hidden patient, compared with
   the reference's own output (or be waived in mutation_waivers.yaml with a reason). A waived
   mutant must also leave every demo row unchanged.
Exit code 1 when any check fails.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

import yaml
from pydantic import TypeAdapter, ValidationError

from clinforma.eval.compare import compare_rows, per_patient_diffs, row_counter
from clinforma.eval.decisions import carriers
from clinforma.eval.mutation import mutants
from clinforma.spec import HiddenSpec, MustAskItem, Timelines
from clinforma.tools.aces_runner import AcesError, load_config, run_aces_df
from clinforma.tools.timelines import build_timeline

REQUIRED_FILES = ["request.md", "hidden_spec.yaml", "must_ask.yaml", "reference.yaml", "timelines.yaml", "notes.md"]


@dataclass
class TaskFolder:
    path: Path
    task_id: str
    request: str
    hidden_spec: HiddenSpec
    must_ask: list[MustAskItem]
    reference_yaml: str
    timelines: Timelines
    notes: str
    waivers: dict[str, str]


@dataclass
class CheckReport:
    task: str
    ok: bool = True
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    demo_rows: int | None = None
    demo_positives: int | None = None
    demo_subjects: int | None = None
    timeline_mismatches: dict[int, str] = field(default_factory=dict)
    also_answered_under: dict[str, list[str]] = field(default_factory=dict)   # must-ask key -> other keys with its note
    n_mutants: int = 0
    surviving_mutants: list[str] = field(default_factory=list)
    waived_mutants: list[str] = field(default_factory=list)
    invalid_mutants: list[str] = field(default_factory=list)

    def fail(self, msg: str) -> None:
        self.ok = False
        self.errors.append(msg)

    def to_text(self) -> str:
        lines = [f"check_task {self.task}: {'PASS' if self.ok else 'FAIL'}"]
        if self.demo_rows is not None:
            lines.append(f"  demo data: {self.demo_rows} rows, {self.demo_positives} positive, {self.demo_subjects} patients")
        for key, others in self.also_answered_under.items():
            lines.append(f"  must-ask {key}: also answered under {', '.join(others) if others else '(no other key)'}")
        if self.n_mutants:
            lines.append(f"  mutants: {self.n_mutants} total, {len(self.surviving_mutants)} surviving, "
                         f"{len(self.waived_mutants)} waived, {len(self.invalid_mutants)} invalid (config no longer runs)")
        for e in self.errors:
            lines.append(f"  ERROR: {e}")
        for w in self.warnings:
            lines.append(f"  warning: {w}")
        for s in self.surviving_mutants:
            lines.append(f"  surviving mutant: {s}")
        return "\n".join(lines)


def _read_yaml(path: Path):
    return yaml.safe_load(path.read_text())


def load_task(folder: str | Path) -> TaskFolder:
    """Load and validate a task folder. Raises ValueError with all problems found."""
    folder = Path(folder)
    problems = []
    for f in REQUIRED_FILES:
        if not (folder / f).exists():
            problems.append(f"missing {f}")
    if problems:
        raise ValueError("; ".join(problems))
    try:
        hidden = HiddenSpec.model_validate(_read_yaml(folder / "hidden_spec.yaml"))
    except (ValidationError, yaml.YAMLError) as e:
        problems.append(f"hidden_spec.yaml: {e}")
        hidden = None
    try:
        must = TypeAdapter(list[MustAskItem]).validate_python(_read_yaml(folder / "must_ask.yaml") or [])
    except (ValidationError, yaml.YAMLError) as e:
        problems.append(f"must_ask.yaml: {e}")
        must = None
    try:
        tl = Timelines.model_validate(_read_yaml(folder / "timelines.yaml"))
    except (ValidationError, yaml.YAMLError) as e:
        problems.append(f"timelines.yaml: {e}")
        tl = None
    waivers = {}
    wf = folder / "mutation_waivers.yaml"
    if wf.exists():
        for item in _read_yaml(wf) or []:
            if not isinstance(item, dict) or not item.get("mutant") or not item.get("reason"):
                problems.append("mutation_waivers.yaml: each entry needs 'mutant' and 'reason'")
                continue
            waivers[item["mutant"]] = item["reason"]
    request = (folder / "request.md").read_text().strip()
    if not request:
        problems.append("request.md is empty")
    if problems:
        raise ValueError("; ".join(problems))
    return TaskFolder(folder, folder.name, request, hidden, must, (folder / "reference.yaml").read_text(), tl,
                      (folder / "notes.md").read_text(), waivers)


def check_task(folder: str | Path, run_mutation: bool = True) -> CheckReport:
    folder = Path(folder)
    rep = CheckReport(task=folder.name)

    # 1. files, schemas, keys
    try:
        task = load_task(folder)
    except ValueError as e:
        rep.fail(str(e))
        return rep
    if task.hidden_spec.task_id != task.task_id:
        rep.warnings.append(f"hidden_spec.task_id {task.hidden_spec.task_id!r} differs from folder name {task.task_id!r}")
    hidden_keys = set(task.hidden_spec.fields)
    for item in task.must_ask:
        if item.key not in hidden_keys:
            rep.fail(f"must_ask key {item.key} is not in hidden_spec.yaml")
    for item in task.must_ask:
        if item.key in hidden_keys:
            rep.also_answered_under[item.key] = carriers(task.hidden_spec, item.key)[1:]
    probed = {k for p in task.timelines.patients for k in p.probes}
    for item in task.must_ask:
        if item.key not in probed:
            rep.warnings.append(f"no hidden patient probes must_ask key {item.key}")
    for p in task.timelines.patients:
        if not p.probes:
            rep.warnings.append(f"patient {p.subject_id} has no probes")
        for k in p.probes:
            if k not in hidden_keys:
                rep.warnings.append(f"patient {p.subject_id} probes {k}, which hidden_spec.yaml does not define")

    # 2. timeline codes
    with tempfile.TemporaryDirectory() as tmp:
        tl_path = Path(tmp) / "timelines.parquet"
        built = build_timeline([p.as_timeline_input() for p in task.timelines.patients], out_path=str(tl_path))
        for err in built["errors"]:
            rep.fail(f"timelines: {err}")
        for code in built["unknown_codes"]:
            rep.fail(f"timeline code not in the demo vocabulary: {code}")
        for w in built["warnings"]:
            rep.warnings.append(f"timelines: {w}")

        # 3. reference loads
        try:
            load_config(task.reference_yaml)
        except AcesError as e:
            rep.fail(f"reference.yaml does not load in ACES: {e}")
            return rep

        # 4. reference on hidden patients
        ref_tl = None
        if built["path"]:
            try:
                ref_tl = run_aces_df(task.reference_yaml, tl_path)
            except AcesError as e:
                rep.fail(f"reference.yaml fails on the hidden patients: {e}")
                return rep
            diffs = per_patient_diffs(ref_tl, task.timelines)
            for sid, d in diffs.items():
                rep.timeline_mismatches[sid] = d.summary()
                rep.fail(f"patient {sid}: reference output differs from expected: {d.summary()}")
            known = {p.subject_id for p in task.timelines.patients}
            stray = {(k[0], k[1]) for k in row_counter(ref_tl) if k[0] not in known}
            if stray:
                rep.fail(f"reference produced rows for unknown subjects: {sorted(stray)[:3]}")

        # 5. demo data
        demo = None
        try:
            demo = run_aces_df(task.reference_yaml, _demo_path())
            rep.demo_rows, rep.demo_subjects = demo.height, (demo["subject_id"].n_unique() if demo.height else 0)
            rep.demo_positives = int(demo["label"].sum()) if demo.height else 0
            if demo.height == 0:
                rep.warnings.append("reference.yaml gives 0 rows on the demo data")
            elif rep.demo_positives in (0, demo.height):
                rep.warnings.append("reference.yaml gives a single label value on the demo data")
        except AcesError as e:
            rep.fail(f"reference.yaml fails on the demo data: {e}")

        # 6. mutation check
        if run_mutation and ref_tl is not None:
            ms = mutants(task.reference_yaml)
            rep.n_mutants = len(ms)
            for m in ms:
                try:
                    out = run_aces_df(m.yaml, tl_path)
                except AcesError:
                    rep.invalid_mutants.append(m.id)
                    continue
                if compare_rows(out, ref_tl).equal:
                    if m.id in task.waivers:
                        rep.waived_mutants.append(m.id)
                        changed = _demo_patients_changed(m.yaml, demo)
                        if changed:
                            rep.fail(f"waived mutant {m.id} changes the rows of {changed} demo patient(s): a waiver is "
                                     "only for a mutant that cannot change a label; add a hidden patient that catches it")
                    else:
                        rep.surviving_mutants.append(f"{m.id}  ({m.description})")
            if rep.surviving_mutants:
                rep.fail(f"{len(rep.surviving_mutants)} mutant(s) survive: add hidden patients that catch them "
                         "(or waive a mutant that cannot change any label in mutation_waivers.yaml)")
            unknown_waivers = set(task.waivers) - {m.id for m in ms}
            for w in sorted(unknown_waivers):
                rep.warnings.append(f"waiver for unknown mutant {w}")
    return rep


def _demo_path() -> Path:
    from clinforma.paths import demo_data_path

    return demo_data_path()


def _demo_patients_changed(mutant_yaml: str, ref_demo) -> int:
    """How many demo patients get different rows from a (waived) mutant than from the reference.

    0 when the reference itself did not run on the demo data (that failure is already reported).
    """
    if ref_demo is None:
        return 0
    try:
        d = compare_rows(run_aces_df(mutant_yaml, _demo_path()), ref_demo)
    except AcesError:
        return 0
    return len({r[0] for r in d.missing + d.extra} | {r[0] for r in d.wrong_label} | {r[0] for r in d.duplicates})


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Validate a ClinForma task folder.")
    ap.add_argument("folders", nargs="+")
    ap.add_argument("--no-mutation", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    all_ok = True
    for f in args.folders:
        rep = check_task(f, run_mutation=not args.no_mutation)
        all_ok &= rep.ok
        print(json.dumps(asdict(rep), indent=2, default=str) if args.json else rep.to_text())
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
