"""The reference check of the analysis plan (§13, "Corrections of the tasks"): items for a blind judge, then the
corrected copy of the task set that his answers call for (S3, §8).

    python scripts/reference_check.py results/eval/<batch> --out DIR [--runs 0] [--seed N] [--task-root DIR]
    python scripts/reference_check.py --apply DIR/answers.json --copy-to NEW_DIR

**Which tasks are looked at.** A task is looked at when the final configs of at least two systems on run index
``--runs`` (default 0) give the same rows on the demo data and on the hidden patients, and those rows differ from the
reference's. The reference's rows are those of ``reference.yaml`` on the demo data and the expected rows of
``timelines.yaml`` on the hidden patients: the rows a run is scored against. A config that is missing, or does not
run, has no rows and agrees with nothing. The batch is read one row per run (``eval/rows.py``) and the way it was
scored (``rescore.json``: its task folders, and the S1 spans whose demo rows were left out, which are then left
out of the demo rows of the reference and of every config here too); ``--task-root DIR`` takes the task
folders from ``DIR/<task_id>``.

**Which patients are shown.** Every hidden patient on which the two labellings differ, and one demo patient for each
kind of difference. The kinds, in this order: ``reference_only`` (a row only the reference has), ``systems_only`` (a
row only the systems' config has), ``reference_1_systems_0`` (the same row, patient and prediction time, with label
1 in the reference and 0 in the systems' config) and ``reference_0_systems_1`` (the reverse). A patient's kind is the
first that applies to it. Rows are multisets, so they are compared per prediction time as multisets of labels: rows
equal on both sides cancel; the rows left on the two sides at one prediction time are paired one to one, and each
pair is a label change (its two rows then have opposite labels); a row left without a partner is a row only its side
has. So a reference with two rows at a time where the systems have one equal row has a ``reference_only`` row there.
The demo patient shown for a kind is the one with the fewest events shown in its item, the lowest subject id on a
tie. A task therefore gives its differing hidden patients and at most four demo patients.

**Items.** An item shows the task, the patient's events and the patient's two labellings, the reference's and the
systems', as A and B. It names no system, shows no score and no kind, and leaves out a hidden patient's note and
probed decision points, because they say which labelling the author meant. It shows no value of
``hidden_spec.yaml``: the judge opens it himself, as ``specs/<task_id>.yaml``, a copy in ``--out``. No item names the
task folder, whose ``reference.yaml`` and ``timelines.yaml`` say which labelling is the reference's. A hidden
patient's events are shown in full. A demo patient has thousands, so its item shows the static events and those whose
code a predicate of the reference or of the agreeing configs tests, and ``events/<item>.csv`` holds every event.

**Blinding.** Nothing in an item may tell which letter is the reference's. ``random.Random(seed)`` draws the order of
each task's patients, so that it follows neither their kinds (whose order is public) nor their source, and then, item
by item, the letter of the reference's labelling. The seed is ``--seed``, or by default a fresh one
(``secrets.randbits(64)``): a seed written in the script would let anyone draw the letters again. Only ``key.json``
records it; the terminal and ``items.md`` never show it. What stays: one demo patient is shown per kind, and a
patient's kind is the first that applies (plan §13). A judge who reasons from these public rules can sometimes infer
a letter: a demo patient on whom each side has a row the other lacks is of the first kind, so another demo patient of
the task on whom only one side has such a row is of the second, and the same holds for the two label-change kinds.
And ``timelines.yaml`` holds one row per hidden patient and prediction time, so a labelling with two rows at one
prediction time of a hidden patient is the systems'. Both need deliberate reasoning about the rules, and closing
either would hide what plan §13 shows.

It writes into ``--out`` (a new or empty folder): ``items.md`` for the judge; ``specs/`` with the copies of the
specs; ``answers.json``, one entry per item, null until the judge writes "A", "B" or "unsure"; and ``key.json``,
which the judge does not open. ``key.json`` holds the seed; per item, which letter is the reference's labelling and
both labellings; per task, the agreeing systems, the config a correction takes, how many patients differed per source
and kind and which were shown; and where the task set lives. When the agreeing systems' configs are different texts
with the same rows, the correction takes the first in the order single, fixed, adaptive (then any other label), and
``config_texts_differ`` records it. The terminal shows counts only (tasks looked at, items written), whatever the
batch.

**--apply.** Reads the answers and the ``key.json`` next to them. A task is corrected only when the judge picked the
systems' labelling on every item of it; "unsure", the reference's letter or no answer on any item leaves the whole
task as it is. The script copies the whole task set the items were built from (every task folder and its
``tasks.yaml``) into ``--copy-to NEW_DIR``, which must be new or empty and may not lie inside ``eval/tasks/heldout``,
``eval/tasks/dev`` or the task set itself. In a corrected task it changes two files only: ``reference.yaml`` becomes
the agreeing config, and in ``timelines.yaml`` the expected rows of the hidden patients on which the labellings
differed become that config's rows. It checks in code, before anything is written, that the config gives every other
hidden patient its expected rows, so those rows stay as they were. ``alternatives/`` and every other file are copied
unchanged, so the recall measures and S2 stay those of the frozen references (§8, S3). Every check runs before the
copy is written. ``corrections.json`` next to the answers lists the tasks corrected and the tasks left, with the
answers per item. The copy is then used through ``python -m clinforma.eval.rescore BATCH --out NEW --task-root
NEW_DIR``. For a held-out batch the terminal shows counts only.
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import io
import json
import random
import secrets
import shutil
import sys
import tempfile
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import polars as pl
import yaml
from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.scalarstring import DoubleQuotedScalarString
from ruamel.yaml.util import load_yaml_guess_indent

from clinforma.eval.check_task import TaskFolder, load_task
from clinforma.eval.compare import row_counter
from clinforma.eval.coverage import by_subject, subjects_differing
from clinforma.eval.errors import scored_against, task_folder
from clinforma.eval.rows import is_heldout, library_messages_silenced, load_rows
from clinforma.eval.scorer import Span, TaskEval, prepare, without_spans
from clinforma.paths import REPO_ROOT, demo_data_path, runs_dir
from clinforma.spec import Timelines
from clinforma.tools.aces_runner import run_aces_df
from clinforma.tools.timelines import build_timeline

SOURCES = ("hidden", "demo")
SYSTEMS = ("single", "fixed", "adaptive")
KINDS = ("reference_only", "systems_only", "reference_1_systems_0", "reference_0_systems_1")
FROZEN = (REPO_ROOT / "eval" / "tasks" / "heldout", REPO_ROOT / "eval" / "tasks" / "dev")
Rows = tuple[Counter, Counter]
"""A config's rows: on the demo data (without the subjects the batch leaves out), and on the hidden patients."""


class CheckError(Exception):
    """The check cannot go on. The message names no task or patient, so it is shown for any batch."""


# ------------------------------------------------------------------------------------------------ rows


_PREPARED: dict[tuple, TaskEval] = {}
_ROWS: dict[tuple, Rows | None] = {}


@functools.lru_cache(maxsize=None)
def _load(folder: str) -> TaskFolder:
    return load_task(folder)


def prepared(folder: str | Path, exclude_demo_spans: Iterable[Span] | None = None) -> TaskEval:
    """The scorer's view of a task: the reference's demo rows (without the rows in ``exclude_demo_spans``, S1), the
    hidden patients' file and their expected rows."""
    key = (str(Path(folder).resolve()), tuple(sorted(set(exclude_demo_spans or ()))))
    if key not in _PREPARED:
        _PREPARED[key] = prepare(_load(key[0]), list(key[1]) or None)
    return _PREPARED[key]


def reference_rows(te: TaskEval) -> Rows:
    return te.ref_demo, te.expected


def config_rows(te: TaskEval, config: str | None) -> Rows | None:
    """A config's rows on the demo data and the hidden patients; None when there is no config or it does not run."""
    if not config or not config.strip():
        return None
    key = (id(te), hashlib.sha256(config.encode()).hexdigest())
    if key not in _ROWS:
        try:
            demo = without_spans(row_counter(run_aces_df(config, demo_data_path())), te.excluded)
            hidden = row_counter(run_aces_df(config, te.hidden_path))
        except Exception:
            _ROWS[key] = None
        else:
            _ROWS[key] = (demo, hidden)
    return _ROWS[key]


def differing_subjects(te: TaskEval, rows: Rows) -> dict[str, list[int]]:
    """The patients whose rows differ from the reference's: {"hidden": [...], "demo": [...]}."""
    ref_demo, expected = reference_rows(te)
    return {"hidden": sorted(subjects_differing(rows[1], expected)), "demo": sorted(subjects_differing(rows[0], ref_demo))}


def _frozen(rows: Rows) -> tuple[frozenset, frozenset]:
    return frozenset(rows[0].items()), frozenset(rows[1].items())


def label_order(labels: list[str]) -> list[str]:
    """single, fixed, adaptive first, in that order; any other label after them, in the order given."""
    return sorted(labels, key=lambda x: (SYSTEMS.index(x) if x in SYSTEMS else len(SYSTEMS), labels.index(x)))


def agreeing_groups(rows_by_label: dict[str, Rows | None], reference: Rows) -> list[list[str]]:
    """The groups of at least two labels whose configs give the same rows, rows that differ from the reference's
    (labels in ``label_order``; configs without rows are in no group)."""
    groups: dict[tuple, list[str]] = {}
    for label, rows in rows_by_label.items():
        if rows is not None:
            groups.setdefault(_frozen(rows), []).append(label)
    ref = _frozen(reference)
    return [label_order(labels) for k, labels in groups.items() if len(labels) >= 2 and k != ref]


# ------------------------------------------------------------------------------------------------ kinds


def patient_kind(reference: Counter, systems: Counter) -> str | None:
    """The kind of difference between one patient's rows (``KINDS``, the first that applies); None when equal.

    Per prediction time the labels are compared as multisets: equal rows cancel, the rows left on the two sides are
    paired one to one as label changes, and a row left without a partner is a row only its side has.
    """
    def labels(rows: Counter) -> dict:
        out: dict = {}
        for (_, t, lab), n in rows.items():
            out.setdefault(t, Counter())[bool(lab)] += n
        return out

    ref, sys_ = labels(reference), labels(systems)
    found = set()
    for t in ref.keys() | sys_.keys():
        r, s = ref.get(t, Counter()), sys_.get(t, Counter())
        only_r, only_s = r - s, s - r
        n_r, n_s = sum(only_r.values()), sum(only_s.values())
        pairs = min(n_r, n_s)
        if pairs:          # only_r then holds one label, only_s the other
            found.add("reference_1_systems_0" if only_r[True] else "reference_0_systems_1")
        if n_r > pairs:
            found.add("reference_only")
        if n_s > pairs:
            found.add("systems_only")
    return next((k for k in KINDS if k in found), None)


def kinds_of(te: TaskEval, rows: Rows) -> dict[str, dict[int, str]]:
    """The kind of every differing patient: {"hidden": {subject: kind}, "demo": {subject: kind}}."""
    ref = reference_rows(te)
    out = {}
    for i, source in ((1, "hidden"), (0, "demo")):
        r, s = by_subject(ref[i]), by_subject(rows[i])
        out[source] = {sid: patient_kind(r.get(sid, Counter()), s.get(sid, Counter()))
                       for sid in sorted(subjects_differing(rows[i], ref[i]))}
    return out


def pick_demo(kinds: dict[int, str | None], shown: dict[int, int]) -> dict[str, int]:
    """For each kind present, in ``KINDS`` order, the patient with the fewest events shown (lowest id on a tie)."""
    out = {}
    for kind in KINDS:
        of_kind = [sid for sid, k in kinds.items() if k == kind]
        if of_kind:
            out[kind] = min(of_kind, key=lambda sid: (shown.get(sid, 0), sid))
    return out


# ------------------------------------------------------------------------------------------------ events


@functools.lru_cache(maxsize=1)
def _demo_frame(path: str) -> pl.DataFrame:
    return pl.read_parquet(path)


def code_exprs(config: str) -> list[pl.Expr]:
    """How the predicates of a config match the ``code`` column, as ACES matches it (a value, a regex or a list)."""
    try:
        cfg = yaml.safe_load(config)
    except yaml.YAMLError:
        return []
    out = []
    for section in ("predicates", "patient_demographics"):
        preds = cfg.get(section) if isinstance(cfg, dict) else None
        for p in preds.values() if isinstance(preds, dict) else []:
            spec = p.get("code") if isinstance(p, dict) else None
            if isinstance(spec, str):
                out.append(pl.col("code") == spec)
            elif isinstance(spec, dict) and isinstance(spec.get("regex"), str) and spec["regex"]:
                out.append(pl.col("code").str.contains(spec["regex"]))
            elif isinstance(spec, dict) and isinstance(spec.get("any"), list) and spec["any"]:
                out.append(pl.col("code").is_in([str(c) for c in spec["any"]]))
    return out


def tested_events(events: pl.DataFrame, configs: list[str]) -> pl.DataFrame:
    """The static events and those whose code a predicate of one of the configs tests (all events when the configs
    give no code to match)."""
    exprs = [e for c in configs for e in code_exprs(c)]
    if not exprs:
        return events
    return events.filter(pl.col("time").is_null() | functools.reduce(lambda a, b: a | b, exprs))


def demo_events(subject_id: int) -> pl.DataFrame:
    return _demo_frame(str(demo_data_path())).filter(pl.col("subject_id") == subject_id).sort("time", nulls_last=False)


def shown_event_counts(subjects: list[int], configs: list[str]) -> dict[int, int]:
    """How many events the item of each demo patient would show."""
    frame = _demo_frame(str(demo_data_path())).filter(pl.col("subject_id").is_in(list(subjects)))
    counts = tested_events(frame, configs).group_by("subject_id").len()
    got = dict(zip(counts["subject_id"].to_list(), counts["len"].to_list()))
    return {sid: int(got.get(sid, 0)) for sid in subjects}


# ------------------------------------------------------------------------------------------------ which tasks


@dataclass
class Case:
    """A task that is looked at: the systems that agree, their rows and their configs."""

    task_id: str
    folder: Path
    te: TaskEval
    labels: list[str]                     # the agreeing labels, in ``label_order``
    rows: Rows
    configs: dict[str, str]               # label -> final config, for the agreeing labels

    @property
    def config_label(self) -> str:
        return self.labels[0]


def _final_config(row: dict) -> str | None:
    path = runs_dir() / str(row.get("run_id")) / "state.json"
    return json.loads(path.read_text()).get("final_config") if row.get("run_id") and path.is_file() else None


def folders_of(rows: list[dict], run_index: int, task_root: Path | None) -> dict[str, Path]:
    """Task id -> task folder, for the rows of one run index."""
    out = {}
    for r in rows:
        if r.get("run_index", 0) == run_index and r["task_id"] not in out:
            out[r["task_id"]] = (task_root / r["task_id"] if task_root is not None
                                 else task_folder(r.get("task_set"), r["task_id"]))
    return out


def select(rows: list[dict], run_index: int = 0, task_root: Path | None = None,
           exclude_demo_spans: Iterable[Span] | None = None) -> tuple[list[Case], dict]:
    """The tasks looked at among the rows of one run index, and counts: tasks with rows of that run index, and
    runs without a saved state (their configs count as missing)."""
    by_task: dict[str, dict[str, dict]] = {}
    for r in rows:
        if r.get("run_index", 0) == run_index:
            by_task.setdefault(r["task_id"], {})[r.get("label") or r["system"]] = r
    folders = folders_of(rows, run_index, task_root)
    cases, no_state = [], 0
    for task_id in sorted(by_task):
        te = prepared(folders[task_id], exclude_demo_spans)
        configs = {}
        for label, r in by_task[task_id].items():
            if not (runs_dir() / str(r.get("run_id")) / "state.json").is_file():
                no_state += 1
            configs[label] = _final_config(r)
        rows_by_label = {label: config_rows(te, c) for label, c in configs.items()}
        for labels in agreeing_groups(rows_by_label, reference_rows(te)):
            cases.append(Case(task_id, folders[task_id], te, labels, rows_by_label[labels[0]],
                              {x: configs[x] for x in labels}))
    return cases, {"tasks": len(by_task), "no_state": no_state}


# ------------------------------------------------------------------------------------------------ items


def _time(t: datetime) -> str:
    return t.strftime("%Y-%m-%d %H:%M:%S" if t.second else "%Y-%m-%d %H:%M")


def labelling(rows: Counter) -> list[list]:
    """A patient's rows as [prediction time, label] pairs, in time order (a row produced twice is listed twice)."""
    return [[_time(t), bool(lab)] for (_, t, lab), n in sorted(rows.items(), key=lambda kv: (kv[0][1], kv[0][2]))
            for _ in range(n)]


def fresh_seed() -> int:
    """A seed for the A/B letters and the order of the items that nobody can know before key.json holds it."""
    return secrets.randbits(64)


def make_items(cases: list[Case], seed: int) -> tuple[list[dict], dict[str, dict]]:
    """The items of every case, with what key.json records per task. ``random.Random(seed)`` draws the order of a
    task's patients (so that it follows neither their kinds nor their source) and then, item by item, the letter of
    the reference's labelling."""
    rng = random.Random(seed)
    items: list[dict] = []
    tasks: dict[str, dict] = {}
    for case in cases:
        if case.task_id in tasks:          # only possible with four or more labels in the batch
            raise CheckError("two groups of systems agree on different rows for one task; a correction needs one")
        ref = reference_rows(case.te)
        kinds = kinds_of(case.te, case.rows)
        filter_configs = [case.te.task.reference_yaml, *case.configs.values()]
        demo_pick = pick_demo(kinds["demo"], shown_event_counts(sorted(kinds["demo"]), filter_configs))
        chosen = [("hidden", sid, kinds["hidden"][sid]) for sid in sorted(kinds["hidden"])]
        chosen += [("demo", sid, kind) for kind, sid in demo_pick.items()]
        rng.shuffle(chosen)                # the kinds' order is public (plan §13): an item's place must not tell it
        ids = []
        for source, sid, kind in chosen:
            i = 0 if source == "demo" else 1
            letter = "A" if rng.random() < 0.5 else "B"
            other = "B" if letter == "A" else "A"
            item = {"id": f"item-{len(items) + 1:03d}", "task_id": case.task_id, "folder": str(case.folder),
                    "subject_id": sid, "source": source, "kind": kind, "reference": letter,
                    "rows": {letter: labelling(by_subject(ref[i]).get(sid, Counter())),
                             other: labelling(by_subject(case.rows[i]).get(sid, Counter()))}}
            items.append(item)
            ids.append(item["id"])
        config = case.configs[case.config_label]
        tasks[case.task_id] = {
            "folder": str(case.folder), "labels": case.labels, "config_label": case.config_label, "config": config,
            "config_texts_differ": len(set(case.configs.values())) > 1,
            "filter_configs": filter_configs,
            "differing": {source: {"total": len(kinds[source]),
                                   **{k: sum(1 for v in kinds[source].values() if v == k) for k in KINDS}}
                          for source in SOURCES},
            "shown": {"hidden": sorted(kinds["hidden"]), "demo": {k: demo_pick.get(k) for k in KINDS}},
            "items": ids,
        }
    return items, tasks


def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return _time(value)
    if isinstance(value, float):
        return f"{value:g}"
    return str(value).replace("|", "\\|")


def _table(events: list[tuple]) -> list[str]:
    lines = ["| time | code | value | text |", "|---|---|---|---|"]
    return lines + ["| " + " | ".join(_cell(v) for v in ev) + " |" for ev in events]


def _shown_labelling(rows: list[list]) -> list[str]:
    if not rows:
        return ["- no row: the patient is not in the cohort"]
    return [f"- prediction time {t}: label {'true' if lab else 'false'}" for t, lab in rows]


def spec_copy(task_id: str) -> str:
    """Where the judge finds a task's ``hidden_spec.yaml``: a copy in the ``--out`` folder. The task folder also holds
    ``reference.yaml`` and ``timelines.yaml``, which tell the reference's labelling, so no item names it."""
    return f"specs/{task_id}.yaml"


def item_markdown(item: dict, out: Path, filter_configs: list[str]) -> list[str]:
    """One item for the judge; a demo patient's every event goes to ``out/events/<id>.csv``."""
    task = _load(str(Path(item["folder"]).resolve()))
    lines = [f"## {item['id']}", "", f"Task `{item['task_id']}`; its definition: `{spec_copy(item['task_id'])}`.", ""]
    if item["source"] == "hidden":
        p = next(p for p in task.timelines.patients if p.subject_id == item["subject_id"])
        events = [(e.time, e.code, e.value, e.text) for e in p.events]
        lines += [f"Patient {item['subject_id']}: a synthetic patient of the task, all {len(events)} events.", ""]
    else:
        every = demo_events(item["subject_id"])
        (out / "events").mkdir(exist_ok=True)
        every.write_csv(out / "events" / f"{item['id']}.csv")
        shown = tested_events(every, filter_configs)
        cols = [c if c in shown.columns else None for c in ("time", "code", "numeric_value", "text_value")]
        events = [tuple(r.get(c) if c else None for c in cols) for r in shown.iter_rows(named=True)]
        lines += [f"Patient {item['subject_id']}: a MIMIC-IV demo patient. Shown: {len(events)} of its "
                  f"{every.height} events, the static ones and those whose code a predicate of either labelling's "
                  f"configs tests. Every event: `events/{item['id']}.csv`.", ""]
    lines += _table(events)
    for letter in ("A", "B"):
        lines += ["", f"Labelling {letter}:", *_shown_labelling(item["rows"][letter])]
    return lines + [""]


def write_items(out: Path, items: list[dict], tasks: dict[str, dict], meta: dict) -> None:
    out.mkdir(parents=True, exist_ok=True)
    if tasks:
        (out / "specs").mkdir(exist_ok=True)
    for task_id, entry in tasks.items():
        shutil.copyfile(Path(entry["folder"]) / "hidden_spec.yaml", out / spec_copy(task_id))
    md = ["# Which labelling follows the task's definition?", "",
          f"{len(items)} item(s) from {len(tasks)} task(s). For each item, open the task's definition, "
          "`specs/<task>.yaml` next to this file (a copy of its `hidden_spec.yaml`), and decide which of the two "
          "labellings of the patient follows it. Write \"A\", \"B\" or \"unsure\" for the item in `answers.json`, "
          "next to this file. Do not open `key.json`, nor the task folders: they would tell which is which.", ""]
    for item in items:
        md += item_markdown(item, out, tasks[item["task_id"]]["filter_configs"])
    (out / "items.md").write_text("\n".join(md))
    (out / "answers.json").write_text(json.dumps({i["id"]: None for i in items}, indent=1) + "\n")
    (out / "key.json").write_text(json.dumps({**meta, "tasks": tasks, "items": items}, indent=1) + "\n")


# ------------------------------------------------------------------------------------------------ --apply


def _other(letter: str) -> str:
    return "B" if letter == "A" else "A"


def read_answers(answers_path: Path, key: dict) -> dict[str, str | None]:
    """The judge's answers by item: "A", "B", "unsure" or None. Raises CheckError on an unknown item or answer."""
    answers = json.loads(answers_path.read_text())
    if not isinstance(answers, dict):
        raise CheckError(f"{answers_path} must map each item id to \"A\", \"B\" or \"unsure\"")
    ids = {i["id"] for i in key["items"]}
    unknown = [a for a in answers if a not in ids]
    if unknown:
        raise CheckError(f"{len(unknown)} answer(s) name no item of key.json")
    out = {}
    for item_id, a in answers.items():
        value = a.strip().lower() if isinstance(a, str) else a
        if value in (None, ""):
            out[item_id] = None
        elif value in ("a", "b", "unsure"):
            out[item_id] = value.upper() if value in ("a", "b") else "unsure"
        else:
            raise CheckError(f"{item_id}: the answer must be \"A\", \"B\" or \"unsure\"")
    return out


def decide(key: dict, answers: dict[str, str | None]) -> tuple[list[str], list[str]]:
    """The tasks to correct (the systems' labelling picked on every item of the task) and the tasks left."""
    items = {i["id"]: i for i in key["items"]}
    corrected, left = [], []
    for task_id, entry in key["tasks"].items():
        ok = bool(entry["items"]) and all(answers.get(i) == _other(items[i]["reference"]) for i in entry["items"])
        (corrected if ok else left).append(task_id)
    return corrected, left


def _yaml_rt(text: str) -> YAML:
    """A round-trip YAML that writes ``text`` back as it was (indentation guessed from it)."""
    _, ind, bsi = load_yaml_guess_indent(text)
    ind, bsi = ind or 2, bsi or 0
    y = YAML()
    y.preserve_quotes = True
    y.width = 4096
    y.indent(mapping=max(ind - bsi, 2), sequence=max(ind, 2), offset=bsi)
    return y


def _expected_seq(rows: list[tuple[datetime, bool]]) -> CommentedSeq:
    seq = CommentedSeq()
    for t, lab in rows:
        m = CommentedMap()
        m["prediction_time"] = DoubleQuotedScalarString(_time(t))
        m["label"] = bool(lab)
        m.fa.set_flow_style()
        seq.append(m)
    if not rows:
        seq.fa.set_flow_style()
    return seq


def rewrite_expected(text: str, new: dict[int, list[tuple[datetime, bool]]]) -> str:
    """``timelines.yaml`` with the expected rows of the patients in ``new`` replaced, the rest kept as written."""
    y = _yaml_rt(text)
    data = y.load(text)
    for p in data["patients"]:
        if p["subject_id"] in new:
            p["expected"] = _expected_seq(new[p["subject_id"]])
    buf = io.StringIO()
    y.dump(data, buf)
    return buf.getvalue()


def _without_expected(data: dict, subjects: set[int]) -> dict:
    return {**data, "patients": [{k: v for k, v in p.items() if not (k == "expected" and p["subject_id"] in subjects)}
                                 for p in data["patients"]]}


def corrected_timelines(folder: Path, entry: dict) -> tuple[str, list[int]]:
    """The corrected ``timelines.yaml`` of a task and the hidden patients whose expected rows it changes.

    The agreeing config is run on the task's hidden patients. It must change exactly the hidden patients that
    differed at the check: every other hidden patient keeps its expected rows. Raises CheckError otherwise, or when a
    changed patient would get two rows at one prediction time (``timelines.yaml`` cannot hold that).
    """
    task = load_task(folder)
    with tempfile.TemporaryDirectory(prefix="clinforma_refcheck_") as tmp:
        res = build_timeline([p.as_timeline_input() for p in task.timelines.patients], str(Path(tmp) / "hidden.parquet"))
        if not res["ok"]:
            raise CheckError("the hidden patients of a task to correct do not build")
        try:
            rows = row_counter(run_aces_df(entry["config"], res["path"]))
        except Exception:
            raise CheckError("the config of a task to correct does not run on its hidden patients") from None
    new = by_subject(rows)
    old = {p.subject_id: Counter((p.subject_id, e.prediction_time, e.label) for e in p.expected)
           for p in task.timelines.patients}
    if set(new) - set(old):
        raise CheckError("the config of a task to correct gives rows to a subject that is not a hidden patient")
    changed = {sid for sid in old if new.get(sid, Counter()) != old[sid]}
    recorded = set(entry["shown"]["hidden"])
    if changed - recorded:
        raise CheckError(f"the config of a task to correct would change {len(changed - recorded)} hidden patient(s) "
                         "that did not differ at the check: the task set has changed since; nothing was written")
    if recorded - changed:
        raise CheckError(f"{len(recorded - changed)} hidden patient(s) of a task to correct that differed at the check "
                         "no longer differ: the task set has changed since; nothing was written")
    target = {sid: [(t, lab) for (_, t, lab), n in sorted(new.get(sid, Counter()).items(),
                                                          key=lambda kv: (kv[0][1], kv[0][2])) for _ in range(n)]
              for sid in changed}
    for sid, rs in target.items():
        if len({t for t, _ in rs}) < len(rs):
            raise CheckError("the config of a task to correct gives a hidden patient two rows at one prediction time, "
                             "which timelines.yaml cannot hold; nothing was written")
    text = (folder / "timelines.yaml").read_text()
    out = rewrite_expected(text, target)
    # nothing but the expected rows of the changed patients may differ, and those must be the config's rows
    before, after = yaml.safe_load(text), yaml.safe_load(out)
    if _without_expected(before, changed) != _without_expected(after, changed):
        raise CheckError("rewriting timelines.yaml would change more than the expected rows; nothing was written")
    rewritten = {p.subject_id: Counter((p.subject_id, e.prediction_time, e.label) for e in p.expected)
                 for p in Timelines.model_validate(after).patients}
    if any(rewritten[sid] != new.get(sid, Counter()) for sid in changed):
        raise CheckError("the rewritten expected rows are not the config's rows; nothing was written")
    return out, sorted(changed)


def _inside(path: Path, folder: Path) -> bool:
    return path == folder or folder in path.parents


def apply(answers_path: Path, copy_to: Path) -> int:
    key_path = answers_path.parent / "key.json"
    if not key_path.is_file():
        raise CheckError(f"no key.json next to {answers_path}")
    key = json.loads(key_path.read_text())
    answers = read_answers(answers_path, key)
    if not key.get("task_set"):
        raise CheckError("key.json names no single task set (its task folders lie in more than one folder)")
    source = Path(key["task_set"])
    target = copy_to.resolve()
    if any(_inside(target, f.resolve()) for f in FROZEN):
        raise CheckError("--copy-to may not lie inside eval/tasks/heldout or eval/tasks/dev")
    if _inside(target, source.resolve()):
        raise CheckError("--copy-to may not lie inside the task set it copies")
    if copy_to.exists() and (not copy_to.is_dir() or any(copy_to.iterdir())):
        raise CheckError(f"--copy-to {copy_to} exists and is not empty; give a new folder")
    if not source.is_dir():
        raise CheckError(f"the task set {source} named in key.json is not there")
    corrected, left = decide(key, answers)
    rewritten = {t: corrected_timelines(source / t, key["tasks"][t]) for t in corrected}   # every check first
    copy_to.mkdir(parents=True, exist_ok=True)
    for child in sorted(source.iterdir()):
        if child.is_dir():
            shutil.copytree(child, copy_to / child.name)
        elif child.name == "tasks.yaml":
            shutil.copy2(child, copy_to / child.name)
    for t in corrected:
        (copy_to / t / "reference.yaml").write_text(key["tasks"][t]["config"])
        (copy_to / t / "timelines.yaml").write_text(rewritten[t][0])
        load_task(copy_to / t)                                       # the corrected folder still loads
    items = {i["id"]: i for i in key["items"]}

    def answers_of(t: str) -> dict:
        return {i: answers.get(i) for i in key["tasks"][t]["items"]}

    record = {
        "copy": str(target), "task_set": str(source),
        "corrected": [{"task_id": t, "config_label": key["tasks"][t]["config_label"],
                       "hidden_patients_changed": rewritten[t][1], "answers": answers_of(t)} for t in corrected],
        "left": [{"task_id": t, "answers": answers_of(t)} for t in left],
    }
    (answers_path.parent / "corrections.json").write_text(json.dumps(record, indent=1) + "\n")
    n_sys = sum(1 for i, a in answers.items() if a == _other(items[i]["reference"]))
    n_ref = sum(1 for i, a in answers.items() if a == items[i]["reference"])
    print(f"tasks corrected: {len(corrected)} of {len(key['tasks'])} looked at; items: {len(items)} (the systems' "
          f"labelling picked on {n_sys}, the reference's on {n_ref}, unsure or unanswered {len(items) - n_sys - n_ref})")
    if not key.get("heldout", True):
        for t in corrected:
            print(f"- corrected: {t} (reference.yaml from {key['tasks'][t]['config_label']}; hidden patients "
                  f"changed: {', '.join(map(str, rewritten[t][1])) or 'none'})")
        for t in left:
            print(f"- left: {t}")
    print(f"wrote the task set to {copy_to}, and {answers_path.parent / 'corrections.json'}")
    return 0


# ------------------------------------------------------------------------------------------------ main


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python scripts/reference_check.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("batch", nargs="?", help="a batch folder, e.g. results/eval/heldout")
    ap.add_argument("--out", help="a new or empty folder for items.md, answers.json and key.json")
    ap.add_argument("--runs", type=int, default=0, help="the run index whose final configs are compared (default 0)")
    ap.add_argument("--seed", type=int, help="the seed of the A/B letters and of the order of the items (default: a "
                                             "fresh one; key.json records it, and nothing else shows it)")
    ap.add_argument("--task-root", help="take every task folder from DIR/<task_id> (default: as the batch was scored)")
    ap.add_argument("--apply", metavar="ANSWERS", help="write the corrected copy of the task set that answers.json "
                                                       "calls for")
    ap.add_argument("--copy-to", metavar="NEW_DIR", help="with --apply: a new or empty folder for the corrected copy")
    args = ap.parse_args(argv)
    if args.apply:
        if not args.copy_to:
            ap.error("--apply needs --copy-to NEW_DIR: a new or empty folder for the corrected copy of the task set")
        try:
            with library_messages_silenced(True):
                return apply(Path(args.apply), Path(args.copy_to))
        except CheckError as e:
            ap.error(str(e))
    if not args.batch or not args.out:
        ap.error("give a batch folder and --out DIR (or --apply ANSWERS --copy-to NEW_DIR)")
    batch, out = Path(args.batch), Path(args.out)
    if not (batch / "scores.jsonl").is_file():
        ap.error(f"no scores.jsonl in {batch}")
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        ap.error(f"--out {out} exists and is not empty; give a new folder")
    rows = load_rows(batch)
    root, spans = scored_against(batch)
    if args.task_root:
        root = Path(args.task_root)
    folders = folders_of(rows, args.runs, root)
    heldout = is_heldout(rows, batch) or any("heldout" in f.resolve().parts for f in folders.values())
    parents = sorted({str(f.resolve().parent) for f in folders.values()})
    seed = args.seed if args.seed is not None else fresh_seed()
    try:
        with library_messages_silenced(True):
            cases, counts = select(rows, args.runs, root, spans)
            items, tasks = make_items(cases, seed)
            write_items(out, items, tasks, {"batch": str(batch), "run_index": args.runs, "seed": seed,
                                            "excluded_demo_spans": [sp.to_json() for sp in sorted(spans)],
                                            "heldout": heldout,
                                            "task_set": parents[0] if len(parents) == 1 else None,
                                            "task_sets": parents})
    except Exception as e:
        if not heldout:
            raise
        print(f"error: the check failed ({type(e).__name__}); details are not shown for a held-out batch",
              file=sys.stderr)
        return 1
    print(f"tasks looked at: {len(tasks)} of {counts['tasks']} with run-{args.runs} rows; items written: {len(items)}")
    if counts["no_state"]:
        print(f"runs without a saved state: {counts['no_state']} (no config, so they agree with nothing)")
    print(f"wrote {out / 'items.md'}, {out / 'answers.json'} and {out / 'key.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
