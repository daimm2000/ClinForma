"""Sample logged questions and the simulated user's answers for the hand spot-check (brief §5.5).

    python scripts/sample_questions.py results/eval/<batch> [--n 20] [--seed 20261203]

The sample always holds every question that was answered "No preference; use the usual definition.". The simulated
user gives that answer when the key on a question matches nothing in the hidden spec, whatever the question is
about, so these are the answers most likely to have left a question open, and a random 20 can miss all of them.
The rest of the sample, up to ``--n`` questions in total, is drawn at random with the fixed seed from the other
questions, stratified by system. When there are more "No preference" answers than ``--n``, the sample is all of
them and nothing else.

Prints one Markdown row per sampled question (system, task, run, key the agent gave, hidden-spec key it matched,
question, answer): the "No preference" answers first, then the random ones by system. The verdict column is filled
in by hand. Questions come from one row per run, the last attempt of each (``eval/rows.py``). On a held-out batch
the output shows task content: run it only after the formal run, for the report's spot-check.
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

from clinforma.agents.questions import NO_PREFERENCE
from clinforma.eval.rows import load_rows
from clinforma.paths import runs_dir


def questions(batch: Path) -> list[dict]:
    """Every logged question of the batch with its answer, in the order of the rows and of each run.

    Stops when a run's saved state is gone: the sample must be drawn from all questions, and a "No preference"
    answer in that run could not be put in.
    """
    rows = load_rows(batch)
    states = [runs_dir() / str(r.get("run_id")) / "state.json" for r in rows]
    lost = sum(not s.is_file() for s in states)
    if lost:
        raise SystemExit(f"{lost} of the {len(rows)} runs have no saved state under {runs_dir()}; "
                         "the sample needs the questions of every run")
    out = []
    for r, state_file in zip(rows, states):
        state = json.loads(state_file.read_text())
        for q in state.get("questions", []):
            d = q.get("draft", q)
            out.append({"system": r.get("label") or r["system"], "task": r["task_id"], "run": r.get("run_index", 0),
                        "key": d.get("key"), "matched": (r.get("asked_matched") or {}).get(d.get("key")),
                        "question": d.get("question", ""), "answer": q.get("answer") or ""})
    return out


def no_preference(q: dict) -> bool:
    """True when the simulated user gave the question no answer of its own (its key matched nothing, or the run's
    user withheld every answer)."""
    return q["answer"].strip() == NO_PREFERENCE


def fill_quotas(available: dict[str, int], slots: int) -> dict[str, int]:
    """How many of the ``slots`` each system gets, as evenly as the questions it has available allow.

    The slots are handed out one at a time, each to the system that has the fewest so far among those with a
    question left (the first by name on a tie). So odd slots go to the systems that come first by name, what a
    system cannot use is shared by the others, two systems that could both take more never differ by more than
    one, and the slots are all used whenever there are enough questions.
    """
    quota = dict.fromkeys(available, 0)
    for _ in range(max(slots, 0)):
        unfilled = [s for s in sorted(available) if quota[s] < available[s]]
        if not unfilled:
            break
        quota[min(unfilled, key=quota.__getitem__)] += 1          # min keeps the first by name on a tie
    return quota


def sample(qs: list[dict], n: int, seed: int) -> list[dict]:
    """Every "No preference" answer, in file order, then a random fill up to ``n`` questions in total.

    The fill is drawn with the fixed seed from the other questions, the same number from each system as far as
    they have them. Without a "No preference" answer this is the plain sample stratified by system.
    """
    kept = [q for q in qs if no_preference(q)]
    by: dict[str, list[dict]] = {}
    for q in qs:
        if not no_preference(q):
            by.setdefault(q["system"], []).append(q)
    quota = fill_quotas({s: len(v) for s, v in by.items()}, n - len(kept))
    rng = random.Random(seed)
    return kept + [q for s in sorted(by) for q in rng.sample(by[s], quota[s])]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("batch")
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--seed", type=int, default=20261203)
    args = ap.parse_args(argv)
    if not (Path(args.batch) / "scores.jsonl").is_file():
        ap.error(f"no scores.jsonl in {args.batch}")
    qs = questions(Path(args.batch))
    picked = sample(qs, args.n, args.seed)
    kept = sum(no_preference(q) for q in picked)
    first = (f'all {kept} answered "{NO_PREFERENCE}" (rows 1 to {kept})' if kept
             else f'none was answered "{NO_PREFERENCE}"')
    print(f"{len(qs)} questions in {args.batch}; sample of {len(picked)}, seed {args.seed}: {first}; "
          f"{len(picked) - kept} drawn at random, stratified by system\n")
    print("| # | System | Task | Run | Key (matched) | Question | Answer | Verdict |\n|---|---|---|---|---|---|---|---|")
    for i, q in enumerate(picked, 1):
        cell = lambda s: s.replace("|", "/").replace("\n", " ")
        print(f"| {i} | {q['system']} | {q['task']} | {q['run']} | `{q['key']}` (`{q['matched']}`) | "
              f"{cell(q['question'])} | {cell(q['answer'])} | |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
