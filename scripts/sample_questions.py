"""Sample logged questions and the simulated user's answers for the hand spot-check (brief §5.5).

    python scripts/sample_questions.py results/eval/<batch> [--n 20] [--seed 20261203]

Prints one Markdown row per sampled question (system, task, run, key the agent gave, hidden-spec key it matched,
question, answer), stratified by system. The verdict column is filled in by hand. On a held-out batch the output
shows task content: run it only after the formal run, for the report's spot-check.
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

from clinforma.paths import runs_dir


def questions(batch: Path) -> list[dict]:
    out = []
    for line in (batch / "scores.jsonl").read_text().splitlines():
        r = json.loads(line)
        state = json.loads((runs_dir() / r["run_id"] / "state.json").read_text())
        for q in state.get("questions", []):
            d = q.get("draft", q)
            out.append({"system": r.get("label") or r["system"], "task": r["task_id"], "run": r.get("run_index", 0),
                        "key": d.get("key"), "matched": (r.get("asked_matched") or {}).get(d.get("key")),
                        "question": d.get("question", ""), "answer": q.get("answer") or ""})
    return out


def sample(qs: list[dict], n: int, seed: int) -> list[dict]:
    by: dict[str, list[dict]] = {}
    for q in qs:
        by.setdefault(q["system"], []).append(q)
    rng = random.Random(seed)
    systems = sorted(by)
    quota = {s: n // len(systems) + (1 if i < n % len(systems) else 0) for i, s in enumerate(systems)}
    return [q for s in systems for q in rng.sample(by[s], min(quota[s], len(by[s])))]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("batch")
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--seed", type=int, default=20261203)
    args = ap.parse_args(argv)
    qs = questions(Path(args.batch))
    print(f"{len(qs)} questions in {args.batch}; sample of {args.n}, seed {args.seed}\n")
    print("| # | System | Task | Run | Key (matched) | Question | Answer | Verdict |\n|---|---|---|---|---|---|---|---|")
    for i, q in enumerate(sample(qs, args.n, args.seed), 1):
        cell = lambda s: s.replace("|", "/").replace("\n", " ")
        print(f"| {i} | {q['system']} | {q['task']} | {q['run']} | `{q['key']}` (`{q['matched']}`) | "
              f"{cell(q['question'])} | {cell(q['answer'])} | |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
