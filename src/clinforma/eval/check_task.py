"""check_task: validate one task folder (brief §5.1).

    python -m clinforma.eval.check_task eval/tasks/dev/<task_id> [--no-mutation] [--json] [--tasks tasks.yaml]

Checks, in order:
1. the six files exist and parse; decision-point keys are valid; must_ask keys are in hidden_spec; no two
   keys of one family share a name or an alias;
2. every timeline code exists in the demo vocabulary;
3. reference.yaml loads in ACES;
4. reference.yaml on the hidden patients reproduces every expected row;
5. reference.yaml on the demo data: rows and positives (warn on 0 rows or a single label);
6. mutation check: every mutant must change the output on some hidden patient, compared with
   the reference's own output (or be waived in mutation_waivers.yaml with a reason). A waived
   mutant must also leave every demo row unchanged;
7. the other answer: for each must_ask key, alternatives/<key>.yaml is the reference rewritten for the
   answer a system would use without asking. It must change the rows of at least one hidden patient
   (warn when the file is missing);
8. codes recorded at discharge (diagnoses, ICD procedures, DRG, HCPCS): warn when a window tests them
   and ends after the prediction time (``eval/timing.py``).
With ``--tasks tasks.yaml`` it also checks the task set's file (``check_task_set``): one entry per task
folder given, with a known type, clinical areas, the guide-example flag and a default / non-default label
for every must_ask key. The results are reported by these groups, and the file cannot change after the
tasks are frozen.
Exit code 1 when any check fails. Warnings do not change the exit code.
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
from clinforma.eval.timing import late_code_windows
from clinforma.spec import HiddenSpec, MustAskItem, Timelines, _norm_name, parse_key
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
    # must-ask key -> {"hidden_changed": [subject ids], "demo_changed": n patients} for alternatives/<key>.yaml
    other_answers: dict[str, dict] = field(default_factory=dict)
    # has-constraints on codes recorded at discharge whose window ends after the prediction time
    late_code_windows: list[dict] = field(default_factory=list)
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
            line = f"  must-ask {key}: also answered under {', '.join(others) if others else '(no other key)'}"
            o = self.other_answers.get(key)
            if o:
                line += (f"; the other answer changes {len(o['hidden_changed'])} hidden and "
                         f"{o['demo_changed']} demo patient(s)")
            lines.append(line)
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
    for msg in alias_collisions(task.hidden_spec):
        rep.fail(msg)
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

        # 7. the other answer to each must-ask decision
        if ref_tl is not None:
            _check_other_answers(task, rep, ref_tl, tl_path, demo)

        # 8. codes recorded at discharge, tested past the prediction time
        if ref_tl is not None:
            _check_late_codes(task.reference_yaml, rep, tl_path)
    return rep


def alias_collisions(hidden: HiddenSpec) -> list[str]:
    """Aliases that can never lead to their own key, as error messages.

    ``match_key`` returns the asked key itself when the hidden spec has it; otherwise the first key of the
    family whose name or alias equals the asked name. So an alias is dead when it equals another key's
    name, or an alias of a key written earlier in the file: a question filed under it gets that key's answer.
    """
    out = []
    names: dict[tuple[str, str], str] = {}
    for key in hidden.fields:
        fam, name = parse_key(key)
        if name is None:
            continue
        first = names.setdefault((fam, _norm_name(name)), key)
        if first != key:
            out.append(f"{key}: its name differs from {first} only in underscores; rename one of the two keys")
    alias_owner: dict[tuple[str, str], str] = {}
    for key, f in hidden.fields.items():
        fam, name = parse_key(key)
        if name is None:
            continue
        for alias in f.aliases:
            n = _norm_name(str(alias))
            if not n:
                out.append(f"{key}: alias {alias!r} has no letters or digits")
                continue
            winner = names.get((fam, n))
            if winner is None or winner == key:
                winner = alias_owner.setdefault((fam, n), key)
            if winner != key:
                out.append(f"{key}: alias {alias!r} is also the name or an alias of {winner}; a question filed "
                           f"under it gets the answer of {winner}. Remove it or make it specific to {key}")
    return out


def _patients_changed(a, b) -> set[int]:
    d = compare_rows(a, b)
    return {r[0] for r in d.missing + d.extra} | {r[0] for r in d.wrong_label} | {r[0] for r in d.duplicates}


def _check_other_answers(task: TaskFolder, rep: CheckReport, ref_tl, tl_path: Path, ref_demo) -> None:
    """Step 7: alternatives/<key>.yaml must change the rows of at least one hidden patient."""
    alt_dir = task.path / "alternatives"
    must = [m.key for m in task.must_ask if m.key in task.hidden_spec.fields]
    for f in sorted(alt_dir.glob("*.yaml")) if alt_dir.is_dir() else []:
        if f.stem not in must:
            rep.warnings.append(f"alternatives/{f.name}: {f.stem} is not a must_ask key of this task")
    probes = {p.subject_id: set(p.probes) for p in task.timelines.patients}
    for key in must:
        f = alt_dir / f"{key}.yaml"
        if not f.exists():
            rep.warnings.append(f"no alternatives/{key}.yaml: nothing shows that the other answer to must-ask "
                                f"{key} changes a label")
            continue
        alt = f.read_text()
        try:
            changed = _patients_changed(run_aces_df(alt, tl_path), ref_tl)
            demo_changed = len(_patients_changed(run_aces_df(alt, _demo_path()), ref_demo)) if ref_demo is not None else 0
        except AcesError as e:
            rep.fail(f"alternatives/{key}.yaml does not run: {e}")
            continue
        rep.other_answers[key] = {"hidden_changed": sorted(changed), "demo_changed": demo_changed}
        if not changed:
            rep.fail(f"alternatives/{key}.yaml gives the reference's rows on every hidden patient: add a hidden "
                     f"patient whose rows depend on {key}, or correct the file if it is not the other answer")
        elif not any(key in probes.get(sid, ()) for sid in changed):
            rep.warnings.append(f"alternatives/{key}.yaml changes patient(s) {', '.join(map(str, sorted(changed)))}, "
                                f"none of which lists {key} under probes")


def _check_late_codes(reference_yaml: str, rep: CheckReport, tl_path: Path) -> None:
    """Step 8: warn about windows that test codes recorded at discharge and end after the prediction time."""
    found: dict[tuple[str, str], dict] = {}
    for where, path in (("demo", _demo_path()), ("hidden", tl_path)):
        try:
            late = late_code_windows(reference_yaml, path)
        except AcesError:
            continue                                   # a reference that does not run is reported above
        for lw in late:
            item = found.setdefault((lw.window, lw.predicate), {"window": lw.window, "predicate": lw.predicate})
            item[f"{where}_rows"], item[f"{where}_after"] = lw.rows, lw.rows_after
    for item in found.values():
        if not (item.get("demo_after") or item.get("hidden_after")):
            continue
        rep.late_code_windows.append(item)
        rep.warnings.append(
            f"window {item['window']} tests {item['predicate']} and ends after the prediction time in "
            f"{item.get('demo_after', 0)} of {item.get('demo_rows', 0)} demo rows and {item.get('hidden_after', 0)} of "
            f"{item.get('hidden_rows', 0)} hidden-patient rows. Diagnosis, ICD-procedure, DRG and HCPCS codes carry "
            "their admission's discharge time, so they are not in the record yet when the prediction is made "
            "(guide §4, trap 1). Predict at discharge or test the codes only up to the prediction time; if the "
            "window is meant to look past the prediction time, say why in notes.md")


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
        return len(_patients_changed(run_aces_df(mutant_yaml, _demo_path()), ref_demo))
    except AcesError:
        return 0


TASK_TYPES = ("mortality", "readmission", "abnormal_lab", "post_discharge_mortality", "icu_stay")
DEFAULT_LABELS = ("default", "non-default")
TASK_SET_FIELDS = ("type", "clinical_areas", "resembles_guide_example", "defaults")


@dataclass
class TaskSetReport:
    """What ``tasks.yaml`` says about a set of task folders, and what is wrong with it."""

    path: str
    ok: bool = True
    errors: list[str] = field(default_factory=list)
    n_tasks: int = 0
    by_type: dict[str, int] = field(default_factory=dict)
    n_underspecified: int = 0
    n_must_ask: int = 0
    n_non_default: int = 0

    def fail(self, msg: str) -> None:
        self.ok = False
        self.errors.append(msg)

    def to_text(self) -> str:
        lines = [f"check_task {Path(self.path).name}: {'PASS' if self.ok else 'FAIL'}"]
        if self.n_tasks:
            types = ", ".join(f"{n} {t}" for t, n in sorted(self.by_type.items()))
            lines.append(f"  {self.n_tasks} tasks: {types}")
            lines.append(f"  {self.n_underspecified} underspecified, {self.n_tasks - self.n_underspecified} fully "
                         f"specified; {self.n_must_ask} must-ask decisions, {self.n_non_default} with a non-default answer")
        lines += [f"  ERROR: {e}" for e in self.errors]
        return "\n".join(lines)


def check_task_set(tasks_yaml: str | Path, folders: list[str | Path]) -> TaskSetReport:
    """Check a task set's ``tasks.yaml`` against the task folders it describes (guide §2, "tasks.yaml").

    Every folder needs exactly one entry and every entry a folder. An entry holds a known ``type``, a
    non-empty list of ``clinical_areas``, a true or false ``resembles_guide_example``, and under ``defaults``
    exactly the task's must_ask keys, each ``default`` or ``non-default``. Only ``must_ask.yaml`` is read
    from each folder; ``check_task`` checks the rest.
    """
    tasks_yaml = Path(tasks_yaml)
    rep = TaskSetReport(path=str(tasks_yaml))
    if not tasks_yaml.exists():
        rep.fail(f"{tasks_yaml.name} not found at {tasks_yaml}")
        return rep
    try:
        data = yaml.safe_load(tasks_yaml.read_text())
    except yaml.YAMLError as e:
        rep.fail(f"{tasks_yaml.name} does not parse: {e}")
        return rep
    if not isinstance(data, dict) or not all(isinstance(v, dict) for v in data.values()):
        rep.fail(f"{tasks_yaml.name} must hold one entry per task: '<task_id>:' followed by its fields")
        return rep

    must_ask: dict[str, list[str]] = {}
    for folder in map(Path, folders):
        try:
            items = TypeAdapter(list[MustAskItem]).validate_python(_read_yaml(folder / "must_ask.yaml") or [])
        except (OSError, ValidationError, yaml.YAMLError) as e:
            rep.fail(f"{folder.name}: must_ask.yaml cannot be read: {type(e).__name__}")
            continue
        must_ask[folder.name] = [m.key for m in items]
    for task_id in must_ask:
        if task_id not in data:
            rep.fail(f"no entry for {task_id}")
    for task_id in data:
        if task_id not in must_ask:
            rep.fail(f"entry {task_id} has no task folder among the folders given")

    for task_id, keys in must_ask.items():
        entry = data.get(task_id)
        if entry is None:
            continue
        rep.n_tasks += 1
        for name in entry:
            if name not in TASK_SET_FIELDS:
                rep.fail(f"{task_id}: unknown field {name} (the fields are {', '.join(TASK_SET_FIELDS)})")
        kind = entry.get("type")
        if kind in TASK_TYPES:
            rep.by_type[kind] = rep.by_type.get(kind, 0) + 1
        else:
            rep.fail(f"{task_id}: type {kind!r} is not one of {', '.join(TASK_TYPES)}")
        areas = entry.get("clinical_areas")
        if not isinstance(areas, list) or not areas or not all(isinstance(a, str) and a.strip() for a in areas):
            rep.fail(f"{task_id}: clinical_areas must be a list with at least one area, for example [cardiology]")
        if not isinstance(entry.get("resembles_guide_example"), bool):
            rep.fail(f"{task_id}: resembles_guide_example must be true or false")
        defaults = entry.get("defaults") or {}
        if not isinstance(defaults, dict):
            rep.fail(f"{task_id}: defaults must map each must_ask key to default or non-default")
            defaults = {}
        missing = [k for k in keys if k not in defaults]
        extra = [k for k in defaults if k not in keys]
        if missing or extra:
            parts = ([f"missing: {', '.join(missing)}"] if missing else []) + \
                    ([f"not a must_ask key: {', '.join(map(str, extra))}"] if extra else [])
            rep.fail(f"{task_id}: defaults must list exactly the task's must_ask keys ({'; '.join(parts)})")
        for k in keys:
            if k in defaults and defaults[k] not in DEFAULT_LABELS:
                rep.fail(f"{task_id}: defaults.{k} must be 'default' or 'non-default', not {defaults[k]!r}")
        rep.n_underspecified += bool(keys)
        rep.n_must_ask += len(keys)
        rep.n_non_default += sum(1 for k in keys if defaults.get(k) == "non-default")
    return rep


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Validate ClinForma task folders.")
    ap.add_argument("folders", nargs="+")
    ap.add_argument("--no-mutation", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--tasks", metavar="TASKS_YAML",
                    help="also check the task set's tasks.yaml against the folders given")
    args = ap.parse_args(argv)
    all_ok = True
    for f in args.folders:
        rep = check_task(f, run_mutation=not args.no_mutation)
        all_ok &= rep.ok
        print(json.dumps(asdict(rep), indent=2, default=str) if args.json else rep.to_text())
    if args.tasks:
        set_rep = check_task_set(args.tasks, args.folders)
        all_ok &= set_rep.ok
        print(json.dumps(asdict(set_rep), indent=2) if args.json else set_rep.to_text())
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
