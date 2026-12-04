"""check_task: validate one task folder (brief §5.1).

    python -m clinforma.eval.check_task eval/tasks/dev/<task_id> [--no-mutation] [--json] [--tasks tasks.yaml]

Checks, in order:
1. the six files exist and parse; decision-point keys are valid; must_ask keys are in hidden_spec, each once;
   every alias leads to its own key (``alias_collisions``);
2. every timeline code exists in the demo vocabulary, and every diagnosis, ICD-procedure, DRG and HCPCS
   event of a hidden patient is at one of that patient's discharge times, as in the data;
3. reference.yaml loads in ACES, and no window with has constraints has zero length (ACES ignores them);
4. reference.yaml on the hidden patients reproduces every expected row;
5. reference.yaml on the demo data: rows and positives (warn on 0 rows or a single label);
6. mutation check: every mutant must change the output on some hidden patient, compared with
   the reference's own output (or be waived in mutation_waivers.yaml with a reason). A waived
   mutant must also leave every demo row unchanged;
7. the other answer: for each must_ask key, alternatives/<key>.yaml is the reference rewritten for the
   answer a system would use without asking. The file must exist, run, and change the rows of at least
   one hidden patient, and no two files may be the same config. The report lists the hidden patients it
   changes and the config paths in which it differs from the reference;
8. codes recorded at discharge (diagnoses, ICD procedures, DRG, HCPCS): warn when the reference selects
   samples by them after the prediction time (``eval/timing.py``).
With ``--tasks tasks.yaml`` it also checks the task set's file (``check_task_set``): one entry per task
folder given, with a known type, clinical areas, the guide-example flag, what changed after the task's first
pass, and a default / non-default label for every must_ask key. The results are reported by these groups,
and the file cannot change after the tasks are frozen.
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
from clinforma.eval.timing import LATE_PREFIXES, late_code_windows
from clinforma.spec import HiddenSpec, MustAskItem, Timelines, _norm_name, is_valid_key, match_key, parse_dt, parse_key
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
    # must-ask key -> what alternatives/<key>.yaml does: {"hidden_changed": [subject ids], "demo_changed": n patients
    # (None: not compared), "differs_in": [config paths that differ from reference.yaml] (None: not compared)}
    other_answers: dict[str, dict] = field(default_factory=dict)
    # uses of codes recorded at discharge after the prediction time: has constraints, window bounds, the trigger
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
            if o and o["demo_changed"] is None:
                line += f"; the other answer changes {len(o['hidden_changed'])} hidden patient(s) (demo data not compared)"
            elif o:
                line += (f"; the other answer changes {len(o['hidden_changed'])} hidden and "
                         f"{o['demo_changed']} demo patient(s)")
            lines.append(line)
            if o and o["hidden_changed"]:
                lines.append(f"      hidden patients changed: {', '.join(map(str, o['hidden_changed']))}")
            if o and o["differs_in"] is not None:
                lines.append(f"      differs from reference.yaml in: {', '.join(o['differs_in']) or '(nothing)'}")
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


def _one_line(e: Exception) -> str:
    return " ".join(str(e).split())


class _UniqueKeyLoader(yaml.SafeLoader):
    """A YAML loader that refuses a mapping with the same key twice (plain YAML keeps the last one silently)."""

    def construct_mapping(self, node, deep=False):
        seen, twice = set(), []
        for key_node, _ in node.value:
            try:
                key = self.construct_object(key_node, deep=True)
                if key in seen and key not in twice:
                    twice.append(key)
                seen.add(key)
            except TypeError:                          # an unhashable key: the parent class reports it
                pass
        if twice:
            raise yaml.constructor.ConstructorError(
                None, None, f"listed more than once: {', '.join(map(str, twice))}", node.start_mark)
        return super().construct_mapping(node, deep)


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
        try:
            items = _read_yaml(wf) or []
        except yaml.YAMLError as e:
            problems.append(f"mutation_waivers.yaml: not valid YAML ({_one_line(e)}); put a reason that contains "
                            "': ' in quotes")
            items = []
        if not isinstance(items, list):
            problems.append("mutation_waivers.yaml: must be a list of entries with 'mutant' and 'reason'")
            items = []
        for item in items:
            if not isinstance(item, dict) or not isinstance(item.get("mutant"), str) or not item.get("reason"):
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
    listed = [m.key for m in task.must_ask]
    must_keys = list(dict.fromkeys(listed))                # a key listed twice is reported once, and checked once
    for key in must_keys:
        if listed.count(key) > 1:
            rep.fail(f"must_ask.yaml lists {key} more than once")
        if key not in hidden_keys:
            rep.fail(f"must_ask key {key} is not in hidden_spec.yaml")
    for key in must_keys:
        if key in hidden_keys:
            rep.also_answered_under[key] = carriers(task.hidden_spec, key)[1:]
    for msg in alias_collisions(task.hidden_spec):
        rep.fail(msg)
    probed = {k for p in task.timelines.patients for k in p.probes}
    for key in must_keys:
        # a patient may be tagged with any key that carries the decision's sentence (guide §2)
        if not probed.intersection(carriers(task.hidden_spec, key) or [key]):
            rep.warnings.append(f"no hidden patient probes must_ask key {key}")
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
        for msg in misplaced_discharge_codes(task.timelines):
            rep.fail(msg)

        # 3. reference loads
        try:
            ref_config = load_config(task.reference_yaml)
        except AcesError as e:
            rep.fail(f"reference.yaml does not load in ACES: {e}")
            return rep
        for wname, w in ref_config.windows.items():
            # ACES puts a window's has constraints on the bound that is defined from the other one, and drops
            # that bound, with the constraints, when it has no offset and no event: wherever the other one is
            own = w.end_endpoint_expr if w.root_node == "start" else w.start_endpoint_expr
            if w.has and own is None:
                rep.fail(f"reference.yaml: window {wname} has zero length, so ACES ignores its has constraints "
                         f"({', '.join(w.has)}); give the window a length or move the constraints to another window")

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


MAX_EVENTS_SHOWN = 8


def misplaced_discharge_codes(timelines: Timelines) -> list[str]:
    """Hidden patients whose diagnosis, ICD-procedure, DRG or HCPCS events are not at one of their discharge
    times, one message per patient. In the data every such event carries its admission's discharge time
    (``eval/timing.py``), so a patient that has one at another time is a record that cannot occur, and a
    reference written to the same belief would reproduce its expected rows.
    """
    out = []
    for p in timelines.patients:
        discharges = {parse_dt(e.time) for e in p.events if e.time and e.code.startswith("HOSPITAL_DISCHARGE//")}
        off = [e for e in p.events
               if e.code.startswith(LATE_PREFIXES) and (not e.time or parse_dt(e.time) not in discharges)]
        if off:
            shown = [f"{e.code} {f'at {e.time}' if e.time else 'with no time'}" for e in off[:MAX_EVENTS_SHOWN]]
            if len(off) > MAX_EVENTS_SHOWN:
                shown.append(f"and {len(off) - MAX_EVENTS_SHOWN} more")
            problem = ("not at one of the patient's HOSPITAL_DISCHARGE times" if discharges
                       else "the patient has no HOSPITAL_DISCHARGE event")
            out.append(f"patient {p.subject_id}: {', '.join(shown)}: {problem}. In the data, diagnosis, "
                       "ICD-procedure, DRG and HCPCS events carry their admission's discharge time (demo_vocab.md "
                       "§2), so this record cannot occur. Give each event the time of its stay's HOSPITAL_DISCHARGE "
                       "event, or remove it if that stay has no discharge in the record. Then work out the patient's "
                       "expected rows again from hidden_spec.yaml, and check that the patient still tests the keys "
                       "under its probes: a patient that needs the code before a prediction time carries it on an "
                       "earlier admission. If hidden_spec.yaml or request.md counts a code of a stay before that "
                       "stay's discharge, correct them (guide §5, check 8)")
    return out


def alias_collisions(hidden: HiddenSpec) -> list[str]:
    """Aliases that do not lead to their own key, as error messages.

    The verdict is ``match_key``'s own, since that is what the simulated user and the scorer call: an alias
    is reported when a question filed under it, in its key's family, gets another key. That happens when the
    alias is another key's name, or when a key written earlier in the file lists it too.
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
    candidates = hidden.aliases()
    for key, f in hidden.fields.items():
        fam, name = parse_key(key)
        if name is None:
            continue
        for alias in f.aliases:
            n = _norm_name(alias)
            if is_valid_key(alias.strip()):
                alias_fam, alias_name = parse_key(alias.strip())
                if alias_fam == fam and alias_name:
                    out.append(f"{key}: alias {alias!r} is a full key; an alias is the <name> part only. "
                               f"Write {alias_name!r} instead")
                else:
                    out.append(f"{key}: alias {alias!r} is a full key of another family; an alias is the <name> "
                               "part only, and a question only matches keys of its own family. Remove it; if the "
                               "question could be filed under that key, write the decision's note under it as well "
                               "(guide §2, One decision, several keys)")
                continue
            if not n:
                out.append(f"{key}: alias {alias!r} has no ASCII letters or digits; remove it")
                continue
            asked = f"codes.{n}.threshold" if fam == "codes.threshold" else f"{fam}.{n}"
            if is_valid_key(asked):
                winner = match_key(asked, candidates)
            else:
                # The alias starts with a digit, so no key can be spelled with it. It still matches by shared
                # words, and the first key of the family that lists it wins every such match.
                winner = next(k for k, g in hidden.fields.items()
                              if parse_key(k)[0] == fam and n in {_norm_name(a) for a in g.aliases})
            if winner == key:
                continue
            if _norm_name(parse_key(winner)[1]) == n:
                out.append(f"{key}: alias {alias!r} is also the name of {winner}; a question filed under it gets "
                           f"the answer of {winner}. Remove it or make it specific to {key}")
            else:
                out.append(f"{key}: alias {alias!r} is listed under both {winner} and {key}; a question that matches "
                           f"it goes to {winner}, which is written first. Keep it only under the key it describes")
    return out


def _patients_changed(a, b) -> set[int]:
    d = compare_rows(a, b)
    return {r[0] for r in d.missing + d.extra} | {r[0] for r in d.wrong_label} | {r[0] for r in d.duplicates}


_ABSENT = object()


def _config(text: str) -> dict | None:
    """A config as plain data without its ``metadata`` block; None when the text is not a YAML mapping."""
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        return None
    return {k: v for k, v in data.items() if k != "metadata"} if isinstance(data, dict) else None


def _flat(node, path: str = "") -> dict:
    """A config as {path: value}, with paths such as ``windows.target.end_inclusive``."""
    if isinstance(node, dict) and node:
        out = {}
        for k, v in node.items():
            out.update(_flat(v, f"{path}.{k}" if path else str(k)))
        return out
    return {path: node}


def _config_changes(a: dict, b: dict) -> dict[str, str]:
    """What config ``a`` changes in config ``b``: {path: a's value as text, "(absent)" for a path only b has}."""
    fa, fb = _flat(a), _flat(b)
    return {k: repr(fa[k]) if k in fa else "(absent)"
            for k in fa.keys() | fb.keys() if fa.get(k, _ABSENT) != fb.get(k, _ABSENT)}


def _config_diff(a: dict, b: dict) -> list[str]:
    """The paths, such as ``windows.target.end_inclusive``, whose values differ between two configs."""
    return sorted(_config_changes(a, b))


def _check_other_answers(task: TaskFolder, rep: CheckReport, ref_tl, tl_path: Path, ref_demo) -> None:
    """Step 7: every must-ask key has alternatives/<key>.yaml, and that config changes a hidden patient's rows.

    Rows show that a file changes something, not that it changes its own decision. For that the report lists
    the config paths in which each file differs from the reference, and two files may not be the same config.
    """
    alt_dir = task.path / "alternatives"
    listed = {m.key for m in task.must_ask}
    must = list(dict.fromkeys(m.key for m in task.must_ask if m.key in task.hidden_spec.fields))
    for f in sorted(alt_dir.iterdir()) if alt_dir.is_dir() else []:
        if not f.name.startswith(".") and not (f.suffix == ".yaml" and f.stem in listed):
            rep.warnings.append(f"alternatives/{f.name} is not named <must_ask key>.yaml for a must_ask key of this "
                                "task, so the file is not checked")
    probes = {p.subject_id: set(p.probes) for p in task.timelines.patients}
    ref_config = _config(task.reference_yaml)
    configs: dict[str, dict] = {}
    for key in must:
        f = alt_dir / f"{key}.yaml"
        if not f.is_file():
            rep.fail(f"no alternatives/{key}.yaml: copy reference.yaml to that file and change only the {key} "
                     "decision to the other answer (guide §2, alternatives)")
            continue
        alt = f.read_text()
        try:
            alt_tl = run_aces_df(alt, tl_path)
        except AcesError as e:
            rep.fail(f"alternatives/{key}.yaml does not run on the hidden patients: {e}")
            continue
        changed = _patients_changed(alt_tl, ref_tl)
        demo_changed, alt_demo = None, None    # stay None when the reference or this file does not run on the demo data
        if ref_demo is not None:
            try:
                alt_demo = run_aces_df(alt, _demo_path())
                demo_changed = len(_patients_changed(alt_demo, ref_demo))
            except AcesError as e:
                rep.fail(f"alternatives/{key}.yaml does not run on the demo data: {e}")
        config = _config(alt)
        same_as_reference = config is not None and config == ref_config
        if config is not None and not same_as_reference:
            configs[key] = config
        rep.other_answers[key] = {
            "hidden_changed": sorted(changed), "demo_changed": demo_changed,
            "differs_in": _config_diff(config, ref_config) if config is not None and ref_config is not None else None}
        same_decision = set(carriers(task.hidden_spec, key))       # the key, and the keys that carry its sentence
        if same_as_reference:
            rep.fail(f"alternatives/{key}.yaml is the same config as reference.yaml: change the {key} decision in "
                     "it to the other answer (guide §2, alternatives)")
            continue
        if alt_tl.height == 0 and ref_tl.height and alt_demo is not None and alt_demo.height == 0 and ref_demo.height:
            # a file that selects nobody "changes" every patient, whatever its decision is
            rep.warnings.append(f"alternatives/{key}.yaml gives no rows at all on the hidden patients and the demo "
                                "data, where reference.yaml gives rows: check that it is reference.yaml with only "
                                f"the {key} decision changed")
        if not changed:
            rep.fail(f"alternatives/{key}.yaml gives the reference's rows on every hidden patient: add a hidden "
                     f"patient whose rows depend on {key}, or correct the file if it is not the other answer. If no "
                     f"patient's rows can depend on {key}, it is not a must-ask decision: take it out of must_ask.yaml")
        elif not any(same_decision & probes.get(sid, set()) for sid in changed):
            rep.warnings.append(f"alternatives/{key}.yaml changes patient(s) {', '.join(map(str, sorted(changed)))}, "
                                f"none of which lists {key} under probes: add the key to the probes of a patient it "
                                "changes, or correct the file")
    keys = list(configs)
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            if configs[a] == configs[b]:
                rep.fail(f"alternatives/{a}.yaml and alternatives/{b}.yaml are the same config: each file changes "
                         f"only its own decision. If {a} and {b} are one decision, list it once in must_ask.yaml "
                         "(guide §2, One decision, several keys)")
    # A file written from another alternative instead of from the reference carries that file's change too.
    if ref_config is not None:
        changes = {k: _config_changes(c, ref_config) for k, c in configs.items()}
        for a in keys:
            for b in keys:
                if a != b and changes[b] and changes[b].items() < changes[a].items():
                    rep.warnings.append(f"alternatives/{a}.yaml contains every change of alternatives/{b}.yaml "
                                        f"({', '.join(sorted(changes[b]))}) as well as its own: write it from "
                                        f"reference.yaml, with only the other answer to {a}")


def _check_late_codes(reference_yaml: str, rep: CheckReport, tl_path: Path) -> None:
    """Step 8: warn where the reference selects samples by codes recorded at discharge, after the prediction time."""
    found: dict[tuple[str, str, str], dict] = {}
    ran = []
    for where, path in (("demo", _demo_path()), ("hidden", tl_path)):
        try:
            late = late_code_windows(reference_yaml, path)
        except AcesError:
            continue                                   # a reference that does not run is reported above
        ran.append(where)
        for lw in late:
            item = found.setdefault((lw.window, lw.predicate, lw.kind),
                                    {"window": lw.window, "predicate": lw.predicate, "kind": lw.kind})
            item[f"{where}_rows"], item[f"{where}_after"] = lw.rows, lw.rows_after
    for item in found.values():
        if not (item.get("demo_after") or item.get("hidden_after")):
            continue
        rep.late_code_windows.append(item)
        counts = " and ".join(f"{item.get(f'{where}_after') or 0} of {item.get(f'{where}_rows', 0)} {name} rows"
                              for where, name in (("demo", "demo"), ("hidden", "hidden-patient")) if where in ran)
        if "demo" not in ran:
            counts += " (the demo data was not run)"
        what = {"has": f"window {item['window']} tests {item['predicate']} and ends after the prediction time in",
                "bound": f"window {item['window']} runs to an event of {item['predicate']}, which comes after the "
                         "prediction time in",
                "trigger": f"the trigger {item['predicate']} comes after the prediction time in"}[item["kind"]]
        rep.warnings.append(
            f"{what} {counts}. Diagnosis, ICD-procedure, DRG and HCPCS codes carry their admission's discharge time, "
            "so they are not in the record yet when the prediction is made (guide §4, trap 1; demo_vocab.md §2). "
            "Predict at discharge, or test the codes only up to the prediction time (only codes of stays already "
            "discharged by then count; do not move the codes in timelines.yaml). If this is meant to look past "
            "the prediction time, say why in notes.md")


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
# What changed after a task first passed check_task, strongest first (guide §2, "tasks.yaml").
TASK_CHANGES = ("definition", "request", "unchanged")
TASK_SET_FIELDS = ("type", "clinical_areas", "resembles_guide_example", "changed_after_first_pass", "defaults")


@dataclass
class TaskSetReport:
    """What ``tasks.yaml`` says about a set of task folders, and what is wrong with it."""

    path: str
    ok: bool = True
    errors: list[str] = field(default_factory=list)
    n_tasks: int = 0
    by_type: dict[str, int] = field(default_factory=dict)
    by_change: dict[str, int] = field(default_factory=dict)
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
            lines.append(f"  {self.n_tasks} task{'s' if self.n_tasks != 1 else ''}: {types}")
            lines.append(f"  {self.n_underspecified} underspecified, {self.n_tasks - self.n_underspecified} fully "
                         f"specified; {self.n_must_ask} must-ask decisions, {self.n_non_default} with a non-default answer")
            changes = ", ".join(f"{self.by_change[c]} {c}" for c in TASK_CHANGES if self.by_change.get(c))
            lines.append(f"  changed after the first pass: {changes or 'not given'}")
        lines += [f"  ERROR: {e}" for e in self.errors]
        return "\n".join(lines)


def check_task_set(tasks_yaml: str | Path, folders: list[str | Path]) -> TaskSetReport:
    """Check a task set's ``tasks.yaml`` against the task folders it describes (guide §2, "tasks.yaml").

    Every folder needs exactly one entry and every entry a folder. An entry holds a known ``type``, a
    non-empty list of ``clinical_areas``, a true or false ``resembles_guide_example``, a
    ``changed_after_first_pass`` of ``unchanged``, ``request`` or ``definition``, and under ``defaults``
    exactly the task's must_ask keys, each ``default`` or ``non-default``. Only ``must_ask.yaml`` is read
    from each folder; ``check_task`` checks the rest.
    """
    tasks_yaml = Path(tasks_yaml)
    rep = TaskSetReport(path=str(tasks_yaml))
    if not tasks_yaml.is_file():
        rep.fail(f"{tasks_yaml.name} not found at {tasks_yaml}")
        return rep
    try:
        data = yaml.load(tasks_yaml.read_text(), Loader=_UniqueKeyLoader)
    except (yaml.YAMLError, UnicodeError) as e:
        rep.fail(f"{tasks_yaml.name} does not parse: {_one_line(e)}")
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
        must_ask[folder.name] = list(dict.fromkeys(m.key for m in items))    # check_task reports a key listed twice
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
        change = entry.get("changed_after_first_pass")
        if isinstance(change, str) and change in TASK_CHANGES:
            rep.by_change[change] = rep.by_change.get(change, 0) + 1
        else:
            rep.fail(f"{task_id}: changed_after_first_pass {change!r} is not one of "
                     f"{', '.join(reversed(TASK_CHANGES))}")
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
