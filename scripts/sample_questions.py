"""Sample logged questions and the simulated user's answers for the hand spot-check (brief §5.5).

    python scripts/sample_questions.py results/eval/<batch> [--n 20] [--seed 20261203] [--runs N]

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

Which runs (plan §2, §13). The questions come from run index 0 by default: the spot-check of Dec 7 to 9 reads run
0. ``--runs N`` draws from the run indices below N instead. Once the batch is locked (``lock.json`` gives R), the rows
are those of the confirmatory data (``lock.confirmatory_rows``: run indices below R, and no attempt that ended after
the time of the lock). A draw that reaches what the lock keeps out is made all the same (Howie, Dec 4: a process
rule warns and stamps its output instead of refusing): run indices above 0 of a held-out batch that is not locked
yet, or run indices of R or more of a locked batch, come with a warning on stderr and a stamp as the first line of
the output (``PRELOCK_STAMP``, ``BEYOND_R_STAMP``).

A run whose saved state is gone is skipped with a warning, and the first line of the sample counts it: its
questions, and any "No preference" answer among them, are not in the pool.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from dataclasses import dataclass, field
from pathlib import Path

from clinforma.agents.questions import NO_PREFERENCE
from clinforma.eval import lock as data_lock
from clinforma.eval.rows import is_heldout, load_rows, rescore_info
from clinforma.paths import runs_dir

PRELOCK_STAMP = ("BEFORE THE LOCK: this sample draws from run indices above 0 of a held-out batch whose confirmatory "
                 "data are not locked yet (analysis plan §2); it is not the report's spot-check.")
BEYOND_R_STAMP = ("BEYOND THE LOCK: this sample draws from run indices {r} and above, which are not confirmatory data "
                  "(R = {r} of lock.json, analysis plan §2); it is not the report's spot-check.")


@dataclass
class Pool:
    """The questions a sample is drawn from, and how they were read (``read_pool``)."""

    questions: list[dict]
    runs: int = 0                    # the runs (score rows) read
    skipped: int = 0                 # ... without a saved state: their questions are not in the pool
    limit: int = 1                   # --runs: the run indices below it
    stamp: str | None = None         # the first line of the output, for a draw the lock keeps out
    warnings: list[str] = field(default_factory=list)


def read_pool(batch: Path, runs: int = 1) -> Pool:
    """Every logged question of the runs of run index below ``runs``, with its answer, in the order of the rows and
    of each run; once the batch is locked, of its confirmatory data (module docstring). A run whose saved state is
    gone is skipped and counted, with a warning: a "No preference" answer in it could not be put in."""
    rows = load_rows(batch)
    heldout = is_heldout(rows, batch) or bool((rescore_info(batch) or {}).get("heldout"))
    lock_r = data_lock.lock_r(batch)
    stamp, warnings = None, []
    if lock_r is None:
        if runs > 1 and data_lock.needs_lock(batch, heldout, rows):
            stamp = PRELOCK_STAMP
            warnings.append(data_lock.lock_first(batch) + f" --runs {runs} reads them all the same; the output is "
                            "stamped.")
    elif runs <= lock_r:
        rows, _ = data_lock.confirmatory_rows(batch, rows)
    else:
        stamp = BEYOND_R_STAMP.format(r=lock_r)
        warnings.append(f"--runs {runs} goes beyond R = {lock_r} of the lock ({data_lock.LOCK}): run indices {lock_r} "
                        "and above are not confirmatory data (analysis plan §2); they are read all the same, and the "
                        "output is stamped")
    rows = [x for x in rows if (x.get("run_index") or 0) < runs]
    states = [runs_dir() / str(x.get("run_id")) / "state.json" for x in rows]
    lost = sum(not st.is_file() for st in states)
    if lost:
        one = lost == 1
        warnings.append(f"{lost} of the {len(rows)} runs {'has' if one else 'have'} no saved state under {runs_dir()}; "
                        f"{'its' if one else 'their'} questions are not in the sample (a \"No preference\" answer "
                        "among them could not be put in)")
    out = []
    for r, state_file in zip(rows, states):
        if not state_file.is_file():
            continue
        state = json.loads(state_file.read_text())
        for q in state.get("questions", []):
            d = q.get("draft", q)
            out.append({"system": r.get("label") or r["system"], "task": r["task_id"], "run": r.get("run_index", 0),
                        "key": d.get("key"), "matched": (r.get("asked_matched") or {}).get(d.get("key")),
                        "question": d.get("question", ""), "answer": q.get("answer") or ""})
    return Pool(out, len(rows), lost, runs, stamp, warnings)


def questions(batch: Path, runs: int = 1) -> list[dict]:
    """The questions of ``read_pool``: every logged question of the runs below ``runs``, with its answer."""
    return read_pool(batch, runs).questions


def _which(runs: int) -> str:
    return "run index 0 (--runs 1)" if runs == 1 else f"run indices 0 to {runs - 1} (--runs {runs})"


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
    ap.add_argument("--runs", type=int, default=1, metavar="N",
                    help="draw from the run indices below N (default 1: run index 0, the spot-check's data)")
    args = ap.parse_args(argv)
    if args.runs < 1:
        ap.error(f"--runs {args.runs}: give 1 or more (the run indices below it are drawn from)")
    if not (Path(args.batch) / "scores.jsonl").is_file():
        ap.error(f"no scores.jsonl in {args.batch}")
    pool = read_pool(Path(args.batch), args.runs)
    for w in pool.warnings:
        print(f"warning: {w}", file=sys.stderr)
    qs = pool.questions
    picked = sample(qs, args.n, args.seed)
    kept = sum(no_preference(q) for q in picked)
    first = (f'all {kept} answered "{NO_PREFERENCE}" (rows 1 to {kept})' if kept
             else f'none was answered "{NO_PREFERENCE}"')
    skipped = (f"; {pool.skipped} run{'' if pool.skipped == 1 else 's'} without a saved state skipped"
               if pool.skipped else "")
    if pool.stamp:
        print(pool.stamp)
    print(f"{len(qs)} questions in {args.batch}, {_which(args.runs)}{skipped}; sample of {len(picked)}, seed "
          f"{args.seed}: {first}; {len(picked) - kept} drawn at random, stratified by system\n")
    print("| # | System | Task | Run | Key (matched) | Question | Answer | Verdict |\n|---|---|---|---|---|---|---|---|")
    for i, q in enumerate(picked, 1):
        cell = lambda s: s.replace("|", "/").replace("\n", " ")
        print(f"| {i} | {q['system']} | {q['task']} | {q['run']} | `{q['key']}` (`{q['matched']}`) | "
              f"{cell(q['question'])} | {cell(q['answer'])} | |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
