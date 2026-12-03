"""Error analysis: one category for every wrong run, from the hidden patients its final config fails.

Every hidden patient is tagged with the decision points it probes (``probes`` in ``timelines.yaml``), so a
failing patient points at decision points. Each failing key gets one cause:

- ``missed_question``: the request leaves the decision open (``must_ask``) and the system did not ask about it,
  so the config uses a value the user did not choose;
- ``answer_not_applied``: the system asked about it (the simulated user answers every key from the hidden spec)
  and the config still gets it wrong;
- ``answer_withheld``: the system asked, but the run's simulated user withheld every answer (the no-answers
  ablation, ``user: no-answers`` in the score row), so the config could only use the usual definition;
- ``settled_wrong``: the system did not ask, and the request settled the decision or the usual definition was
  intended, yet the config gets it wrong.

A patient that probes several decision points implicates all of them only if none of them is already implicated
by a failing patient that probes it alone; otherwise that key explains the patient. Keys implicated only through
such shared patients are listed as ``shared``.

A wrong run's category is the first that applies: ``failed`` (no config, or one that does not run),
``missed_question``, ``answer_not_applied``, ``answer_withheld``, ``settled_wrong``, ``demo_only`` (every hidden patient passes but
the demo rows differ from the reference's: a code set or criterion the hidden patients do not probe), ``other``.

    python -m clinforma.eval.errors results/eval/<name> [--per-run]

writes ``errors.jsonl`` (one line per wrong run) and ``errors.md`` next to the batch's ``scores.jsonl``. For a
held-out batch it prints and writes only the counts unless ``--per-run`` is given (CLAUDE.md hard rule 2).
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from clinforma.eval.check_task import TaskFolder, load_task
from clinforma.eval.scorer import evaluate_config, prepare
from clinforma.paths import REPO_ROOT, runs_dir

CATEGORIES = ("failed", "missed_question", "answer_not_applied", "answer_withheld", "settled_wrong", "demo_only",
              "other")
CAUSES = ("missed_question", "answer_not_applied", "answer_withheld", "settled_wrong")

DESCRIPTIONS = {
    "failed": "no config, or a config that does not run",
    "missed_question": "a decision the request left open was not asked about",
    "answer_not_applied": "the system asked, but the config does not follow the answer",
    "answer_withheld": "the system asked, but the simulated user gave no answer (no-answers ablation)",
    "settled_wrong": "a decision the request settled (or the usual one) is wrong in the config",
    "demo_only": "every hidden patient passes, but the demo rows differ (code sets or criteria)",
    "other": "hidden rows differ outside the tagged patients",
}


def key_causes(failing_keys: set[str], must_ask: set[str], asked: set[str], answered: bool = True) -> dict[str, str]:
    """The cause of each failing key; ``asked`` holds hidden-spec keys (the scorer's matches).

    ``answered`` is False for a run whose simulated user withheld every answer (the no-answers ablation).
    """
    out = {}
    for k in sorted(failing_keys):
        if k in asked:
            out[k] = "answer_not_applied" if answered else "answer_withheld"
        elif k in must_ask:
            out[k] = "missed_question"
        else:
            out[k] = "settled_wrong"
    return out


def implicated_keys(failing: list[int], probes: dict[int, set[str]]) -> tuple[set[str], set[str]]:
    """Decision points behind the failing patients, and those implicated only through multi-key patients."""
    alone = {k for sid in failing if len(probes.get(sid, ())) == 1 for k in probes[sid]}
    keys, shared = set(alone), set()
    for sid in failing:
        ks = probes.get(sid, set())
        if len(ks) > 1 and not ks & alone:
            keys |= ks
            shared |= ks - alone
    return keys, shared


def run_category(runs: bool, causes: dict[str, str], hidden_equal: bool | None, demo_equal: bool | None) -> str:
    if not runs:
        return "failed"
    for c in CAUSES:
        if c in causes.values():
            return c
    if hidden_equal and demo_equal is False:
        return "demo_only"
    return "other"


def analyse_run(row: dict, task: TaskFolder, final_config: str | None) -> dict:
    """One wrong run: its category, and the cause of each decision point its failing patients probe."""
    ev = evaluate_config(prepare(task), final_config)
    probes = {p.subject_id: set(p.probes) for p in task.timelines.patients}
    failing, shared = implicated_keys([int(sid) for sid in ev.hidden_diffs], probes) if ev.runs else (set(), set())
    asked = {v for v in (row.get("asked_matched") or {}).values() if v}
    answered = row.get("user", "hidden-spec") == "hidden-spec"
    causes = key_causes(failing, {m.key for m in task.must_ask}, asked, answered) if ev.runs else {}
    return {
        "run_id": row["run_id"], "system": row.get("label") or row["system"], "task_id": row["task_id"],
        "task_set": row.get("task_set"), "run_index": row.get("run_index", 0), "status": row["status"],
        "category": run_category(ev.runs, causes, ev.hidden_equal, ev.demo_equal),
        "causes": causes, "shared": sorted(shared), "hidden_failed": ev.hidden_failed, "demo_equal": ev.demo_equal,
    }


def task_folder(task_set: str | None, task_id: str) -> Path:
    if task_set in (None, "dev", "heldout"):
        return REPO_ROOT / "eval" / "tasks" / (task_set or "heldout") / task_id
    return Path(task_set) / task_id


def analyse_batch(batch_dir: str | Path) -> list[dict]:
    rows = [json.loads(line) for line in (Path(batch_dir) / "scores.jsonl").read_text().splitlines() if line.strip()]
    tasks: dict[tuple, TaskFolder] = {}
    out = []
    for r in rows:
        if r["status"] == "correct":
            continue
        tk = (r.get("task_set"), r["task_id"])
        if tk not in tasks:
            tasks[tk] = load_task(task_folder(*tk))
        state = json.loads((runs_dir() / r["run_id"] / "state.json").read_text())
        out.append(analyse_run(r, tasks[tk], state.get("final_config")))
    return out


def counts(records: list[dict]) -> dict[str, Counter]:
    by: dict[str, Counter] = {}
    for rec in records:
        by.setdefault(rec["system"], Counter())[rec["category"]] += 1
    return by


def markdown(records: list[dict], title: str, per_run: bool) -> str:
    by = counts(records)
    used = [c for c in CATEGORIES if any(c in cnt for cnt in by.values())]
    lines = [f"## Errors: {title}", "",
             "One category per wrong run, from the decision points its failing hidden patients probe "
             "(`python -m clinforma.eval.errors`).", "",
             "| System | Wrong runs | " + " | ".join(used) + " |",
             "|---|---|" + "---|" * len(used)]
    for system in sorted(by):
        cnt = by[system]
        lines.append(f"| {system} | {sum(cnt.values())} | " + " | ".join(str(cnt.get(c, 0)) for c in used) + " |")
    lines += [""] + [f"- `{c}`: {DESCRIPTIONS[c]}" for c in used]
    keys = Counter((k, cause) for rec in records for k, cause in rec["causes"].items())
    if keys:
        lines += ["", "Failing decision points (runs in which a hidden patient probing the key fails):", "",
                  "| Decision point | Cause | Runs |", "|---|---|---|"]
        lines += [f"| `{k}` | {cause} | {n} |" for (k, cause), n in sorted(keys.items(), key=lambda kv: (-kv[1], kv[0]))]
    if per_run:
        lines += ["", "| System | Task | Run | Category | Failing decision points |", "|---|---|---|---|---|"]
        for rec in sorted(records, key=lambda r: (r["system"], r["task_id"], r["run_index"])):
            ks = ", ".join(f"`{k}` ({c}{', shared' if k in rec.get('shared', ()) else ''})"
                           for k, c in rec["causes"].items()) or "-"
            lines.append(f"| {rec['system']} | {rec['task_id']} | {rec['run_index']} | {rec['category']} | {ks} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m clinforma.eval.errors", description=__doc__.split("\n\n")[0])
    ap.add_argument("batch", help="a batch folder, e.g. results/eval/heldout")
    ap.add_argument("--per-run", action="store_true",
                    help="list every wrong run (default for dev batches; held-out batches give counts only)")
    args = ap.parse_args(argv)
    batch = Path(args.batch)
    records = analyse_batch(batch)
    heldout = any(r.get("task_set") == "heldout" for r in records) or "heldout" in batch.name
    per_run = args.per_run or not heldout
    (batch / "errors.jsonl").write_text("".join(json.dumps(r) + "\n" for r in records))
    md = markdown(records, batch.name, per_run)
    (batch / "errors.md").write_text(md)
    if per_run:
        print(md, end="")
    else:
        for system, cnt in sorted(counts(records).items()):
            print(system, dict(cnt))
    print(f"wrote {batch / 'errors.md'} and {batch / 'errors.jsonl'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
