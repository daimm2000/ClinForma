"""The reference check of the analysis plan (§13, "Which tasks are looked at"): items for a blind judge, then the
corrections his answers call for.

    python scripts/reference_check.py results/eval/<batch> --out DIR [--runs 0] [--seed 20261209] [--task-root DIR]
    python scripts/reference_check.py --apply DIR/answers.json --task-root COPY

**Which tasks.** A task is looked at when the final configs of at least two systems on run index ``--runs`` (default
0) give the same rows on the demo data and on the hidden patients, and those rows differ from the reference's. The
reference's rows are those of ``reference.yaml`` on the demo data and the expected rows of ``timelines.yaml`` on the
hidden patients: the rows a run is scored against. A config that is missing, or does not run, has no rows and agrees
with nothing. The batch is read one row per run (``eval/rows.py``) and the way it was scored (``rescore.json``: its
task folders and the demo subjects left out); ``--task-root DIR`` takes the task folders from ``DIR/<task_id>``.

**Items.** One for each patient on which the agreeing systems' rows differ from the reference's. An item shows the
task, the patient's events and the patient's two labellings, the reference's and the systems', as A and B in an
order drawn from ``random.Random(--seed)``. It names no system and shows no score. A hidden patient's note and its
probed decision points are left out, because they say which labelling the author meant, and the item shows no value
of ``hidden_spec.yaml``: the judge opens that file himself. A hidden patient's events are shown in full. A demo
patient has thousands, so its item shows the static events and those whose code a predicate of the reference or of
the systems' configs tests, and ``events/<item>.csv`` holds every event.

It writes into ``--out`` (a new or empty folder): ``items.md`` for the judge; ``answers.json``, one entry per item,
null until the judge writes "A", "B" or "unsure"; and ``key.json``, which letter is the reference's labelling in each
item, both labellings and the systems that agreed (the judge does not open it). The terminal shows counts only:
tasks looked at and items written.

**--apply.** Reads the answers and the ``key.json`` next to them, and prints the (task, patient) corrections: the
items on which the judge picked the systems' labelling. "unsure", the reference's letter or no answer leaves the
reference as it is. ``--task-root COPY`` names the copy of the task set that will be corrected. Every task to
correct must be in it, and it may not be the frozen ``eval/tasks/heldout`` or ``eval/tasks/dev``. The script edits no
task file. It prints what to change and writes ``corrections.json`` next to the answers. For a hidden patient that is
the patient's expected rows in ``timelines.yaml``. For a demo patient it is ``reference.yaml``, and the same decision
in ``alternatives/``. Then ``check_task`` runs on every corrected folder, and ``rescore --task-root COPY`` gives S3
(plan §8).
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import json
import random
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import polars as pl
import yaml

from clinforma.eval.check_task import TaskFolder, load_task
from clinforma.eval.compare import row_counter
from clinforma.eval.coverage import by_subject, subjects_differing
from clinforma.eval.errors import scored_against, task_folder
from clinforma.eval.rows import is_heldout, library_messages_silenced, load_rows
from clinforma.eval.scorer import TaskEval, prepare, without_subjects
from clinforma.paths import REPO_ROOT, demo_data_path, runs_dir
from clinforma.tools.aces_runner import run_aces_df

DEFAULT_SEED = 20261209
SOURCES = ("hidden", "demo")
FROZEN = (REPO_ROOT / "eval" / "tasks" / "heldout", REPO_ROOT / "eval" / "tasks" / "dev")
Rows = tuple[Counter, Counter]
"""A config's rows: on the demo data (without the subjects the batch leaves out), and on the hidden patients."""


class CheckError(Exception):
    """The check cannot go on. The message gives counts and folders only."""


# ------------------------------------------------------------------------------------------------ rows


_PREPARED: dict[tuple, TaskEval] = {}
_ROWS: dict[tuple, Rows | None] = {}


@functools.lru_cache(maxsize=None)
def _load(folder: str) -> TaskFolder:
    return load_task(folder)


def prepared(folder: str | Path, exclude_demo_subjects=None) -> TaskEval:
    """The scorer's view of a task: the reference's demo rows, the hidden patients' file and their expected rows."""
    key = (str(Path(folder).resolve()), tuple(sorted(exclude_demo_subjects or ())))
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
            demo = without_subjects(row_counter(run_aces_df(config, demo_data_path())), te.excluded)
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


def agreeing_groups(rows_by_label: dict[str, Rows | None], reference: Rows) -> list[list[str]]:
    """The groups of at least two labels whose configs give the same rows, rows that differ from the reference's
    (labels in the order given; configs without rows are in no group)."""
    groups: dict[tuple, list[str]] = {}
    for label, rows in rows_by_label.items():
        if rows is not None:
            groups.setdefault(_frozen(rows), []).append(label)
    ref = _frozen(reference)
    return [labels for k, labels in groups.items() if len(labels) >= 2 and k != ref]


# ------------------------------------------------------------------------------------------------ which tasks


@dataclass
class Case:
    """A task that is looked at: the systems that agree, their rows and their configs."""

    task_id: str
    folder: Path
    te: TaskEval
    labels: list[str]
    rows: Rows
    configs: list[str]


def _final_config(row: dict) -> str | None:
    path = runs_dir() / str(row.get("run_id")) / "state.json"
    return json.loads(path.read_text()).get("final_config") if row.get("run_id") and path.is_file() else None


def select(rows: list[dict], run_index: int = 0, task_root: Path | None = None,
           exclude_demo_subjects=None) -> tuple[list[Case], dict]:
    """The tasks looked at among the rows of one run index, and counts: tasks with rows of that run index, and
    runs without a saved state (their configs count as missing)."""
    by_task: dict[str, dict[str, dict]] = {}
    for r in rows:
        if r.get("run_index", 0) == run_index:
            by_task.setdefault(r["task_id"], {})[r.get("label") or r["system"]] = r
    cases, no_state = [], 0
    for task_id in sorted(by_task):
        folder = task_root / task_id if task_root is not None else task_folder(
            next(iter(by_task[task_id].values())).get("task_set"), task_id)
        te = prepared(folder, exclude_demo_subjects)
        configs = {}
        for label, r in by_task[task_id].items():
            if not (runs_dir() / str(r.get("run_id")) / "state.json").is_file():
                no_state += 1
            configs[label] = _final_config(r)
        rows_by_label = {label: config_rows(te, c) for label, c in configs.items()}
        for labels in agreeing_groups(rows_by_label, reference_rows(te)):
            cases.append(Case(task_id, folder, te, labels, rows_by_label[labels[0]], [configs[x] for x in labels]))
    return cases, {"tasks": len(by_task), "no_state": no_state}


# ------------------------------------------------------------------------------------------------ items


def _time(t: datetime) -> str:
    return t.strftime("%Y-%m-%d %H:%M:%S" if t.second else "%Y-%m-%d %H:%M")


def labelling(rows: Counter) -> list[list]:
    """A patient's rows as [prediction time, label] pairs, in time order (a row produced twice is listed twice)."""
    return [[_time(t), bool(lab)] for (_, t, lab), n in sorted(rows.items(), key=lambda kv: (kv[0][1], kv[0][2]))
            for _ in range(n)]


def make_items(cases: list[Case], seed: int = DEFAULT_SEED) -> list[dict]:
    """One item per differing patient of every case, in task, source (hidden, then demo) and patient order, with the
    reference's labelling under a letter drawn from ``random.Random(seed)``."""
    rng = random.Random(seed)
    items = []
    for case in cases:
        ref = reference_rows(case.te)
        diff = differing_subjects(case.te, case.rows)
        for source in SOURCES:
            i = 0 if source == "demo" else 1
            ref_by, sys_by = by_subject(ref[i]), by_subject(case.rows[i])
            for sid in diff[source]:
                letter = "A" if rng.random() < 0.5 else "B"
                other = "B" if letter == "A" else "A"
                items.append({
                    "id": f"item-{len(items) + 1:03d}", "task_id": case.task_id, "folder": str(case.folder),
                    "subject_id": sid, "source": source, "reference": letter, "labels": case.labels,
                    "rows": {letter: labelling(ref_by.get(sid, Counter())), other: labelling(sys_by.get(sid, Counter()))},
                    "configs": case.configs,
                })
    return items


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


def demo_events(subject_id: int) -> pl.DataFrame:
    return _demo_frame(str(demo_data_path())).filter(pl.col("subject_id") == subject_id).sort("time", nulls_last=False)


def tested_events(events: pl.DataFrame, configs: list[str]) -> pl.DataFrame:
    """The static events and those whose code a predicate of one of the configs tests (all events when the configs
    give no code to match)."""
    exprs = [e for c in configs for e in code_exprs(c)]
    if not exprs:
        return events
    return events.filter(pl.col("time").is_null() | functools.reduce(lambda a, b: a | b, exprs))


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


def item_markdown(item: dict, out: Path) -> list[str]:
    """One item for the judge; a demo patient's every event goes to ``out/events/<id>.csv``."""
    task = _load(str(Path(item["folder"]).resolve()))
    lines = [f"## {item['id']}", "", f"Task: `{item['task_id']}` (its `hidden_spec.yaml` is in `{item['folder']}`)", ""]
    if item["source"] == "hidden":
        p = next(p for p in task.timelines.patients if p.subject_id == item["subject_id"])
        events = [(e.time, e.code, e.value, e.text) for e in p.events]
        lines += [f"Patient {item['subject_id']}: a synthetic patient of the task, all {len(events)} events.", ""]
    else:
        every = demo_events(item["subject_id"])
        (out / "events").mkdir(exist_ok=True)
        every.write_csv(out / "events" / f"{item['id']}.csv")
        shown = tested_events(every, [(Path(item["folder"]) / "reference.yaml").read_text(), *item["configs"]])
        cols = [c if c in shown.columns else None for c in ("time", "code", "numeric_value", "text_value")]
        events = [tuple(r.get(c) if c else None for c in cols) for r in shown.iter_rows(named=True)]
        lines += [f"Patient {item['subject_id']}: a MIMIC-IV demo patient. Shown: {len(events)} of its "
                  f"{every.height} events, the static ones and those whose code a predicate of either labelling's "
                  f"configs tests. Every event: `events/{item['id']}.csv`.", ""]
    lines += _table(events)
    for letter in ("A", "B"):
        lines += ["", f"Labelling {letter}:", *_shown_labelling(item["rows"][letter])]
    return lines + [""]


def write_items(out: Path, items: list[dict], meta: dict) -> None:
    out.mkdir(parents=True, exist_ok=True)
    n_tasks = len({i["task_id"] for i in items})
    md = ["# Which labelling follows the task's definition?", "",
          f"{len(items)} item(s) from {n_tasks} task(s). For each item, open the task's `hidden_spec.yaml` and decide "
          "which of the two labellings of the patient follows it. Write \"A\", \"B\" or \"unsure\" for the item in "
          "`answers.json`, next to this file. Do not open `key.json`.", ""]
    for item in items:
        md += item_markdown(item, out)
    (out / "items.md").write_text("\n".join(md))
    (out / "answers.json").write_text(json.dumps({i["id"]: None for i in items}, indent=1) + "\n")
    tasks: dict[str, dict] = {}
    for i in items:
        t = tasks.setdefault(i["task_id"], {"folder": i["folder"], "labels": []})
        t["labels"] += [x for x in i["labels"] if x not in t["labels"]]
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


def corrections(key: dict, answers: dict[str, str | None]) -> list[dict]:
    """The items on which the judge picked the systems' labelling, with the rows the patient should get."""
    out = []
    for item in key["items"]:
        a = answers.get(item["id"])
        if a == _other(item["reference"]):
            out.append({"item": item["id"], "task_id": item["task_id"], "subject_id": item["subject_id"],
                        "source": item["source"], "rows": item["rows"][a]})
    return out


def apply(answers_path: Path, task_root: Path) -> int:
    key_path = answers_path.parent / "key.json"
    if not key_path.is_file():
        raise CheckError(f"no key.json next to {answers_path}")
    root = task_root.resolve()
    if any(root == f.resolve() for f in FROZEN):
        raise CheckError(f"{task_root} is a frozen task set: corrections go into a copy of it")
    key = json.loads(key_path.read_text())
    answers = read_answers(answers_path, key)
    fixes = corrections(key, answers)
    missing = sorted({c["task_id"] for c in fixes if not (task_root / c["task_id"]).is_dir()})
    if missing:
        raise CheckError(f"{len(missing)} task(s) to correct are not in {task_root}")
    n_ref = sum(1 for i in key["items"] if answers.get(i["id"]) == i["reference"])
    n = len(key["items"])
    print(f"{len(fixes)} correction{'' if len(fixes) == 1 else 's'} of {n} item(s): {n_ref} kept the reference's "
          f"labelling, {n - len(fixes) - n_ref} unsure or unanswered.")
    for c in fixes:
        rows = ", ".join(f"{t} {'true' if lab else 'false'}" for t, lab in c["rows"]) or "no row"
        folder = task_root / c["task_id"]
        if c["source"] == "hidden":
            print(f"- {c['task_id']} patient {c['subject_id']} (hidden): in {folder / 'timelines.yaml'}, set the "
                  f"patient's expected rows to: {rows}")
        else:
            print(f"- {c['task_id']} patient {c['subject_id']} (demo): change {folder / 'reference.yaml'}, and the "
                  f"same decision in {folder / 'alternatives'}/, so that the patient gets: {rows}")
    if fixes:
        print("Then run check_task on every corrected folder, and rescore with --task-root "
              f"{task_root} for S3 (analysis plan §8).")
    (answers_path.parent / "corrections.json").write_text(json.dumps(fixes, indent=1) + "\n")
    print(f"wrote {answers_path.parent / 'corrections.json'}")
    return 0


# ------------------------------------------------------------------------------------------------ main


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python scripts/reference_check.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("batch", nargs="?", help="a batch folder, e.g. results/eval/heldout")
    ap.add_argument("--out", help="a new or empty folder for items.md, answers.json and key.json")
    ap.add_argument("--runs", type=int, default=0, help="the run index whose final configs are compared (default 0)")
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED, help=f"the seed of the A/B order (default {DEFAULT_SEED})")
    ap.add_argument("--task-root", help="take every task folder from DIR/<task_id> (with --apply: the copy to correct)")
    ap.add_argument("--apply", metavar="ANSWERS", help="list the corrections the judge's answers.json calls for")
    args = ap.parse_args(argv)
    if args.apply:
        if not args.task_root:
            ap.error("--apply needs --task-root COPY: the copy of the task set to correct")
        try:
            return apply(Path(args.apply), Path(args.task_root))
        except CheckError as e:
            ap.error(str(e))
    if not args.batch or not args.out:
        ap.error("give a batch folder and --out DIR (or --apply ANSWERS --task-root COPY)")
    batch, out = Path(args.batch), Path(args.out)
    if not (batch / "scores.jsonl").is_file():
        ap.error(f"no scores.jsonl in {batch}")
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        ap.error(f"--out {out} exists and is not empty; give a new folder")
    rows = load_rows(batch)
    root, excluded = scored_against(batch)
    if args.task_root:
        root = Path(args.task_root)
    try:
        with library_messages_silenced(True):
            cases, counts = select(rows, args.runs, root, excluded)
            items = make_items(cases, args.seed)
            write_items(out, items, {"batch": str(batch), "run_index": args.runs, "seed": args.seed,
                                     "excluded_demo_subjects": sorted(excluded)})
    except Exception as e:
        if not is_heldout(rows, batch):
            raise
        print(f"error: the check failed ({type(e).__name__}); details are not shown for a held-out batch",
              file=sys.stderr)
        return 1
    print(f"tasks looked at: {len({c.task_id for c in cases})} of {counts['tasks']} with run-{args.runs} rows; "
          f"items written: {len(items)}")
    if counts["no_state"]:
        print(f"runs without a saved state: {counts['no_state']} (no config, so they agree with nothing)")
    print(f"wrote {out / 'items.md'}, {out / 'answers.json'} and {out / 'key.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
