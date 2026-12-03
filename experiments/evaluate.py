"""Batch evaluation: every system x task x run index, then the results table (brief §5.6).

    python experiments/evaluate.py --config experiments/config.yaml
    python experiments/evaluate.py --config experiments/config.yaml --name heldout --task-set heldout
    python experiments/evaluate.py --table results/eval/dev          # rebuild the table only

Each run is its own process (``python -m clinforma.run``), so a crash in one run cannot take down the batch.
Scored runs are appended to ``results/eval/<name>/scores.jsonl``; re-running resumes and skips them.
For held-out tasks, stdout shows progress counts and aggregate scores only (CLAUDE.md hard rule 2).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from clinforma.eval.report import load_rows, markdown, write_report  # noqa: E402
from clinforma.eval.simulated_user import USER_MODES  # noqa: E402
from clinforma.state import SYSTEMS  # noqa: E402

TASK_SETS = {"dev": ROOT / "eval" / "tasks" / "dev", "heldout": ROOT / "eval" / "tasks" / "heldout"}


@dataclass
class SystemEntry:
    label: str
    system: str
    llm: dict = field(default_factory=dict)
    caps: dict = field(default_factory=dict)
    user: str | None = None          # None: the run's default (hidden-spec); "no-answers" for the ablation


@dataclass
class Job:
    entry: SystemEntry
    task_dir: Path
    task_id: str
    run_index: int


def parse_systems(items: list) -> list[SystemEntry]:
    out = []
    for it in items:
        e = SystemEntry(label=it, system=it) if isinstance(it, str) else SystemEntry(
            label=it.get("label") or it["system"], system=it["system"], llm=it.get("llm") or {}, caps=it.get("caps") or {},
            user=it.get("user"))
        if e.system not in SYSTEMS:
            raise SystemExit(f"unknown system {e.system!r}; use one of {SYSTEMS}")
        if e.user is not None and e.user not in USER_MODES:
            raise SystemExit(f"unknown user mode {e.user!r}; use one of {USER_MODES}")
        out.append(e)
    labels = [e.label for e in out]
    if len(labels) != len(set(labels)):
        raise SystemExit(f"system labels must be unique: {labels}")
    return out


def split_after(jobs: list[Job], paired_rows: list[dict]) -> tuple[list[Job], list[Job]]:
    """Jobs whose paired run (same system, task and run index) is already scored, and the rest.

    An ablation entry runs the same system as a formal batch, so its response-cache keys match that batch's
    until the first difference. Running it only after the paired run makes it replay the formal run, never
    the other way round (config key ``after``).
    """
    scored = {(r["system"], r["task_id"], r.get("run_index", 0)) for r in paired_rows}
    ready = [j for j in jobs if (j.entry.system, j.task_id, j.run_index) in scored]
    return ready, [j for j in jobs if j not in ready]


def task_dirs(task_set: str) -> list[Path]:
    base = TASK_SETS.get(task_set, Path(task_set))
    base = base if base.is_absolute() else ROOT / base
    if not base.is_dir():
        raise SystemExit(f"no task folder {base}")
    return sorted(p for p in base.iterdir() if p.is_dir() and (p / "request.md").exists())


def is_heldout(path: Path) -> bool:
    return "heldout" in path.resolve().parts


def command(job: Job, cfg: dict, score_out: Path) -> list[str]:
    llm = {**(cfg.get("llm") or {}), **job.entry.llm}
    caps = {**(cfg.get("caps") or {}), **job.entry.caps}
    cmd = [sys.executable, "-m", "clinforma.run", "--system", job.entry.system, "--task", str(job.task_dir),
           "--run-index", str(job.run_index), "--quiet", "--score-out", str(score_out),
           "--tools", cfg.get("tools") or "mcp"]
    for k in ("provider", "model", "effort"):
        if llm.get(k):
            cmd += [f"--{k}", str(llm[k])]
    if caps.get("token_cap"):
        cmd += ["--token-cap", str(caps["token_cap"])]
    if caps.get("max_questions") is not None:
        cmd += ["--max-questions", str(caps["max_questions"])]
    if caps.get("max_repair_rounds") is not None:
        cmd += ["--max-repair-rounds", str(caps["max_repair_rounds"])]
    if job.entry.user:
        cmd += ["--user", job.entry.user]
    return cmd


class Runner:
    def __init__(self, cfg: dict, out: Path, heldout: bool):
        self.cfg, self.out, self.heldout = cfg, out, heldout
        self.lock = threading.Lock()
        self.done = 0
        self.total = 0
        self.crashed = 0
        self.stop = threading.Event()

    def run(self, job: Job) -> None:
        if self.stop.is_set():
            return
        name = f"{job.entry.label}__{job.task_id}__r{job.run_index}"
        score_out = self.out / "scores" / f"{name}.json"
        log = self.out / "logs" / f"{name}.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        score_out.unlink(missing_ok=True)
        env = {**os.environ, "PYTHONPATH": str(ROOT / "src") + os.pathsep + os.environ.get("PYTHONPATH", "")}
        t0 = time.time()
        with open(log, "w") as lf:
            rc = subprocess.call(command(job, self.cfg, score_out), cwd=ROOT, env=env, stdout=lf, stderr=subprocess.STDOUT)
        secs = time.time() - t0
        with self.lock:
            self.done += 1
            head = f"[{self.done}/{self.total}]"
            if score_out.exists():
                row = json.loads(score_out.read_text())
                row.update(label=job.entry.label, task_set=self.cfg["task_set"], returncode=rc)
                if job.entry.user:
                    row["user"] = job.entry.user
                with open(self.out / "scores.jsonl", "a") as f:
                    f.write(json.dumps(row) + "\n")
                if self.heldout:
                    print(f"{head} scored", flush=True)
                else:
                    print(f"{head} {job.entry.label} {job.task_id} r{job.run_index}: {row['status']} "
                          f"(q {row['n_questions']}, {row['tokens'] // 1000}k tok, {row['calls']} calls, "
                          f"{row['seconds']:.0f}s, stopped {row['stopped']})", flush=True)
            else:
                self.crashed += 1
                text = log.read_text(errors="replace")
                err = {"label": job.entry.label, "task_id": job.task_id, "run_index": job.run_index, "returncode": rc,
                       "seconds": round(secs, 1), "log": str(log.relative_to(ROOT)), "at": datetime.now().isoformat()}
                with open(self.out / "errors.jsonl", "a") as f:
                    f.write(json.dumps(err) + "\n")
                if "SpendCapReached" in text:
                    self.stop.set()
                    print(f"{head} MAX_USD reached: stopping the batch (no new runs start).", flush=True)
                elif self.heldout:
                    print(f"{head} a run crashed (see {self.out.relative_to(ROOT)}/errors.jsonl)", flush=True)
                else:
                    print(f"{head} {job.entry.label} {job.task_id} r{job.run_index}: CRASH rc={rc} (log {err['log']})",
                          flush=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--config", default=str(ROOT / "experiments" / "config.yaml"))
    ap.add_argument("--name", help="results/eval/<name> (default: the config's name)")
    ap.add_argument("--task-set", help="dev | heldout | a folder of task folders")
    ap.add_argument("--runs", type=int)
    ap.add_argument("--workers", type=int)
    ap.add_argument("--only-systems", nargs="+", help="run only these system labels")
    ap.add_argument("--only-tasks", nargs="+", help="run only these task ids")
    ap.add_argument("--force", action="store_true", help="redo runs that are already scored")
    ap.add_argument("--dry-run", action="store_true", help="list the jobs (counts only for held-out tasks)")
    ap.add_argument("--per-task", action="store_true",
                    help="add the task x system matrix to table.md (always on for dev tasks)")
    ap.add_argument("--table", help="rebuild table.md / summary.json for this results folder and exit")
    a = ap.parse_args(argv)

    if a.table:
        d = Path(a.table)
        rows = load_rows(d)
        heldout = any(r.get("task_set") == "heldout" for r in rows)
        summary = write_report(d, per_task=a.per_task or not heldout)
        print(markdown(summary, d.name))
        return 0

    cfg = yaml.safe_load(Path(a.config).read_text())
    for k, v in (("name", a.name), ("task_set", a.task_set), ("runs", a.runs), ("workers", a.workers)):
        if v is not None:
            cfg[k] = v
    entries = parse_systems(cfg["systems"])
    if a.only_systems:
        entries = [e for e in entries if e.label in a.only_systems]
    tasks = task_dirs(cfg["task_set"])
    heldout = any(is_heldout(t) for t in tasks)
    if a.only_tasks:
        tasks = [t for t in tasks if t.name in a.only_tasks]
    out = ROOT / "results" / "eval" / cfg["name"]
    out.mkdir(parents=True, exist_ok=True)

    done = set()
    if not a.force:
        done = {(r.get("label") or r["system"], r["task_id"], r.get("run_index", 0)) for r in load_rows(out)}
    jobs = [Job(e, t, t.name, i) for i in range(int(cfg.get("runs", 1))) for t in tasks for e in entries
            if (e.label, t.name, i) not in done]
    if cfg.get("after"):
        jobs, waiting = split_after(jobs, load_rows(ROOT / "results" / "eval" / cfg["after"]))
        if waiting:
            print(f"{len(waiting)} runs wait: their paired run is not yet scored in results/eval/{cfg['after']} "
                  "(config key 'after'); run that batch first", flush=True)
    print(f"{len(jobs)} runs to do ({len(done)} already scored) -> {out.relative_to(ROOT)}", flush=True)
    if a.dry_run:
        if not heldout:
            for j in jobs:
                print(f"  {j.entry.label} {j.task_id} r{j.run_index}")
        return 0

    (out / "config.resolved.yaml").write_text(yaml.safe_dump({**cfg, "started": datetime.now().isoformat()},
                                                              sort_keys=False))
    runner = Runner(cfg, out, heldout)
    runner.total = len(jobs)
    with ThreadPoolExecutor(max_workers=max(1, int(cfg.get("workers", 1)))) as ex:
        list(ex.map(runner.run, jobs))

    summary = write_report(out, order=[e.label for e in parse_systems(cfg["systems"])], per_task=a.per_task or not heldout)
    print("\n" + markdown(summary, cfg["name"]))
    if runner.crashed:
        print(f"{runner.crashed} run(s) crashed: see {(out / 'errors.jsonl').relative_to(ROOT)}; re-run to retry them.")
    return 1 if runner.crashed or runner.stop.is_set() else 0


if __name__ == "__main__":
    sys.exit(main())
