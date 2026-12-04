"""The lock of the confirmatory data (docs/analysis_plan.md §2, §9): when a batch may be locked, what R is, and what
the lock writes. Every batch here is a small folder in tmp_path; no system runs."""

import json
import os
import fcntl
from datetime import datetime

import pytest
import yaml

from clinforma.eval import failures, lock

SYSTEMS = ("single", "fixed", "adaptive")
TASKS = ("secret_a", "secret_b")
EARLY = "2026-12-08T10:00"                  # before the reference check closes by itself
AFTER_CHECK = "2026-12-10T00:00"            # Dec 9, 23:59 has passed
AFTER_DEADLINE = "2026-12-13T00:00"         # Dec 12, 23:59 has passed


def make_batch(tmp_path, name="heldout", tasks=TASKS, sessions=(1, 3)):
    root = tmp_path / "tasks" / "heldout"
    for t in tasks:
        (root / t).mkdir(parents=True)
        (root / t / "request.md").write_text("Predict something.\n")
    batch = tmp_path / "eval" / name
    batch.mkdir(parents=True)
    config = {"name": name, "task_set": str(root), "runs": sessions[0], "systems": list(SYSTEMS),
              "sessions": [{"runs": r} for r in sessions]}
    (batch / "config.resolved.yaml").write_text(yaml.safe_dump(config, sort_keys=False))
    return batch


def cells(runs=3, tasks=TASKS):
    return [(lab, t, i) for i in range(runs) for t in tasks for lab in SYSTEMS]


def write(batch, rows=(), attempts=()):
    root = yaml.safe_load((batch / "config.resolved.yaml").read_text())["task_set"]
    (batch / "scores.jsonl").write_text("".join(
        json.dumps({"label": c[0], "system": c[0], "task_id": c[1], "run_index": c[2], "status": "correct",
                    "correct": True, "task_set": root}) + "\n" for c in rows))
    (batch / "attempts.jsonl").write_text("".join(json.dumps(a) + "\n" for a in attempts))


def attempt(c, cls="complete", n=1, **kw):
    return {"label": c[0], "system": c[0], "task_id": c[1], "run_index": c[2], "attempt": n, "class": cls,
            "started": f"2026-12-06T10:0{n}:00", "seconds": 5.0, "calls": 4, "calls_cached": 0, **kw}


def settled_batch(tmp_path, **kw):
    """Every cell below run index 3 settled: scored, one system crash, one cell out of attempts."""
    batch = make_batch(tmp_path, **kw)
    crash, out_of_attempts = ("fixed", "secret_b", 1), ("adaptive", "secret_a", 2)
    rows = [c for c in cells() if c not in (crash, out_of_attempts)]
    write(batch, rows, [attempt(c) for c in rows] + [attempt(crash, "crash_system")]
          + [attempt(out_of_attempts, "infra", n) for n in (1, 2, 3)])
    return batch


def reference_check(tmp_path, answers, items=("item-001", "item-002")):
    folder = tmp_path / "refcheck"
    folder.mkdir(exist_ok=True)
    (folder / "key.json").write_text(json.dumps({"tasks": {}, "items": [{"id": i, "task_id": "secret_a"} for i in items]}))
    (folder / "answers.json").write_text(json.dumps(answers))
    return folder


def run(capsys, *argv):
    code = lock.main([str(a) for a in argv])
    out = capsys.readouterr()
    assert not [t for t in TASKS if t in out.out + out.err]          # counts only, whatever the batch
    return code, out.out + out.err


def log(batch):
    return [json.loads(x) for x in (batch / "attempts.jsonl").read_text().splitlines() if x.strip()]


# --- condition (i): every cell settled and the reference check closed -----------------------------------------

def test_a_batch_whose_cells_are_settled_is_locked_once_the_reference_check_is_closed(tmp_path, capsys):
    batch = settled_batch(tmp_path)
    ref = reference_check(tmp_path, {"item-001": "A", "item-002": " unsure "})
    before = log(batch)
    code, out = run(capsys, batch, "--reference-check", ref, "--now", EARLY)
    assert code == 0 and "locked" in out and "R = 3" in out
    info = json.loads((batch / lock.LOCK).read_text())
    assert info["condition"] == "settled" and info["R"] == 3
    assert info["locked_at"] == "2026-12-08T10:00:00-05:00"          # a time without a zone is New York's
    assert info["reference_check"]["closed"] is True and info["reference_check"]["items"] == 2
    assert info["cells"]["settled"] == 18 and info["cells"]["not_settled"] == 0
    assert info["cells"]["by_run_index"]["1"]["crash_system"] == 1 and info["cells"]["unresolved"] == 1
    note = log(batch)[-1]
    assert log(batch)[:-1] == before and note["kind"] == "lock" and note["R"] == 3
    assert not failures.is_attempt(note) and failures.attempt_records(log(batch)) == before
    assert lock.read_lock(batch) == info and lock.locked(batch)


def test_nothing_is_written_while_a_cell_is_open(tmp_path, capsys):
    batch = make_batch(tmp_path)
    rows = cells()[:-1]                                               # one cell of run index 2 never ran
    write(batch, rows, [attempt(c) for c in rows])
    ref = reference_check(tmp_path, {"item-001": "B", "item-002": "A"})
    before = (batch / "attempts.jsonl").read_bytes()
    code, out = run(capsys, batch, "--reference-check", ref, "--now", EARLY)
    assert code == 1 and "settled 17, not settled 1" in out and "not locked" in out
    assert not (batch / lock.LOCK).exists() and (batch / "attempts.jsonl").read_bytes() == before


def test_an_unscored_cell_and_a_rerun_that_is_due_keep_the_batch_open(tmp_path, capsys):
    batch = make_batch(tmp_path)
    unscored, rerun = ("single", "secret_a", 0), ("fixed", "secret_b", 2)
    rows = [c for c in cells() if c not in (unscored, rerun)]
    write(batch, rows, [attempt(c) for c in rows] + [attempt(unscored, "unscored"), attempt(rerun, "infra")])
    code, out = run(capsys, batch, "--reference-check", reference_check(tmp_path, {"item-001": "A", "item-002": "A"}),
                    "--now", EARLY)
    assert code == 1 and "not settled 2" in out and "--score-unscored" in out
    assert not (batch / lock.LOCK).exists()


def test_the_reference_check_closes_with_every_answer_with_no_item_or_after_dec_9(tmp_path, capsys):
    batch = settled_batch(tmp_path)
    ref = reference_check(tmp_path, {"item-001": "A", "item-002": None})
    code, out = run(capsys, batch, "--reference-check", ref, "--now", EARLY)
    assert code == 1 and "1 of 2 items" in out and not (batch / lock.LOCK).exists()
    code, out = run(capsys, batch, "--now", EARLY)                     # no folder given, before Dec 9, 23:59
    assert code == 1 and "--reference-check" in out and not (batch / lock.LOCK).exists()
    reference_check(tmp_path, {"item-001": "A", "item-002": "maybe"})       # not an answer
    assert run(capsys, batch, "--reference-check", ref, "--now", EARLY)[0] == 1
    assert run(capsys, batch, "--reference-check", ref, "--now", "2026-12-09T23:59")[0] == 1     # not yet passed
    code, out = run(capsys, batch, "--reference-check", ref, "--now", AFTER_CHECK)
    assert code == 0 and json.loads((batch / lock.LOCK).read_text())["reference_check"]["how"] == "Dec 9, 23:59 has passed"


def test_a_check_that_no_task_needed_is_closed(tmp_path, capsys):
    batch = settled_batch(tmp_path)
    ref = reference_check(tmp_path, {}, items=())
    code, _ = run(capsys, batch, "--reference-check", ref, "--now", EARLY)
    assert code == 0 and json.loads((batch / lock.LOCK).read_text())["reference_check"]["how"] == "no task needed it"


def test_a_folder_that_is_not_a_reference_check_is_refused(tmp_path, capsys):
    batch = settled_batch(tmp_path)
    code, out = run(capsys, batch, "--reference-check", tmp_path / "nothing", "--now", EARLY)
    assert code == 3 and "key.json" in out and not (batch / lock.LOCK).exists()


# --- condition (ii): Dec 12, 23:59 -----------------------------------------------------------------------------

@pytest.mark.parametrize("open_cell, cls, r", [
    (("fixed", "secret_b", 2), "infra", 3),         # a rerun outstanding at the lock: unresolved, settled (§9)
    (("fixed", "secret_b", 2), None, 2),            # never attempted: run index 2 is not used
    (("fixed", "secret_b", 1), None, 1),
    (("single", "secret_a", 0), "unscored", 1),     # run 0 not settled everywhere: R is 1, its open cell drops
])
def test_at_the_deadline_the_batch_is_locked_with_the_largest_settled_r(tmp_path, capsys, open_cell, cls, r):
    batch = make_batch(tmp_path)
    rows = [c for c in cells() if c != open_cell]
    write(batch, rows, [attempt(c) for c in rows] + ([attempt(open_cell, cls)] if cls else []))
    assert run(capsys, batch, "--now", "2026-12-12T23:59")[0] == 1    # not after 23:59 yet
    code, out = run(capsys, batch, "--now", AFTER_DEADLINE)
    info = json.loads((batch / lock.LOCK).read_text())
    assert code == 0 and info["condition"] == "deadline" and info["R"] == r and f"R = {r}" in out
    assert info["reference_check"]["closed"] is True                  # Dec 9 has passed as well
    assert info["cells"]["unresolved"] == (1 if cls == "infra" else 0)


def test_the_largest_settled_r(tmp_path):
    states = {c: "scored" for c in cells()}
    assert lock.largest_settled_r(states) == 3
    states[("single", "secret_a", 2)] = "rerun"
    assert lock.largest_settled_r(states) == 3
    states[("single", "secret_a", 2)] = "new"
    assert lock.largest_settled_r(states) == 2
    states[("single", "secret_a", 0)] = "unscored"
    assert lock.largest_settled_r(states) == 1


# --- what the lock refuses ------------------------------------------------------------------------------------

def test_a_locked_batch_is_left_as_it_is(tmp_path, capsys):
    batch = settled_batch(tmp_path)
    assert run(capsys, batch, "--now", AFTER_CHECK)[0] == 0
    before = {p.name: p.read_bytes() for p in batch.iterdir()}
    code, out = run(capsys, batch, "--now", AFTER_DEADLINE)
    assert code == 0 and "already locked" in out and {p.name: p.read_bytes() for p in batch.iterdir()} == before


def test_a_lock_whose_note_did_not_reach_the_log_gets_it(tmp_path, capsys):
    batch = settled_batch(tmp_path)
    assert run(capsys, batch, "--now", AFTER_CHECK)[0] == 0
    (batch / "attempts.jsonl").write_text("".join(json.dumps(a) + "\n" for a in log(batch)[:-1]))   # killed between
    assert run(capsys, batch, "--now", AFTER_DEADLINE)[0] == 0
    notes = [r for r in log(batch) if not failures.is_attempt(r)]
    assert len(notes) == 1 and notes[0]["at"] == json.loads((batch / lock.LOCK).read_text())["locked_at"]


def test_a_runner_at_work_on_the_folder_blocks_the_lock(tmp_path, capsys):
    batch = settled_batch(tmp_path)
    held = lock.BatchLock(batch)
    assert held.acquire()
    try:
        code, out = run(capsys, batch, "--now", AFTER_CHECK)
        assert code == 3 and "another runner" in out and not (batch / lock.LOCK).exists()
    finally:
        held.release()
    assert run(capsys, batch, "--now", AFTER_CHECK)[0] == 0 and not (batch / lock.RUNNER_LOCK).exists()


def test_a_folder_whose_grid_is_not_known_is_refused(tmp_path, capsys):
    assert run(capsys, tmp_path / "missing", "--now", AFTER_DEADLINE)[0] == 3
    batch = settled_batch(tmp_path)
    (batch / "config.resolved.yaml").unlink()
    code, out = run(capsys, batch, "--now", AFTER_DEADLINE)
    assert code == 3 and "config.resolved.yaml" in out and not (batch / lock.LOCK).exists()


def test_times_are_new_york_times(tmp_path):
    assert lock.parse_time("2026-12-12T23:59").utcoffset().total_seconds() == -5 * 3600
    assert lock.parse_time("2026-12-13T04:59:30+00:00") > lock.LATEST
    assert lock.parse_time("2026-12-13T04:58:00+00:00") < lock.LATEST
    with pytest.raises(ValueError):
        lock.parse_time("Dec 12")


# --- what needs the lock --------------------------------------------------------------------------------------

def test_later_run_indices_of_a_heldout_folder_need_the_lock(tmp_path):
    batch = make_batch(tmp_path)
    write(batch, [c for c in cells(1)], [attempt(c) for c in cells(1)])
    assert not lock.later_runs(batch) and not lock.needs_lock(batch, heldout=True)
    write(batch, [c for c in cells(1)], [attempt(c) for c in cells(1)] + [attempt(("single", "secret_a", 1), "crash_system")])
    assert lock.later_runs(batch) and lock.needs_lock(batch, heldout=True)       # an attempt of run index 1 is enough
    assert not lock.needs_lock(batch, heldout=False)                             # a development batch needs no lock
    (batch / lock.LOCK).write_text(json.dumps({"R": 3}))
    assert not lock.needs_lock(batch, heldout=True)
    assert "python -m clinforma.eval.lock" in lock.lock_first(batch)
