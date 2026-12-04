"""The lock of the confirmatory data (docs/analysis_plan.md §2, §9): when a batch may be locked, what R is, and what
the lock writes. Every batch here is a small folder in tmp_path; no system runs."""

import json
import os
import fcntl
import time
from datetime import datetime

import pytest
import yaml

from clinforma.eval import failures, lock

SYSTEMS = ("single", "fixed", "adaptive")
TASKS = ("secret_a", "secret_b")
EARLY = "2026-12-08T10:00"                  # before the reference check closes by itself
AFTER_CHECK = "2026-12-10T00:00"            # Dec 9, 23:59 has passed
AFTER_DEADLINE = "2026-12-13T00:00"         # Dec 12, 23:59 has passed
CLOCK = "2026-12-14T09:00"                  # what the clock says in these tests: every time above has passed


@pytest.fixture(autouse=True)
def machine_in_new_york():
    """The runner records its times without a zone, as the machine's clock gives them; these tests' machine is in
    New York, whatever machine runs them."""
    old = os.environ.get("TZ")
    os.environ["TZ"] = "America/New_York"
    time.tzset()
    yield
    if old is None:
        os.environ.pop("TZ", None)
    else:
        os.environ["TZ"] = old
    time.tzset()


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    """The clock of the lock, set to CLOCK; a test moves it with ``clock.set(ISO-TIME)``."""
    class Clock:
        now = lock.parse_time(CLOCK)

        def set(self, text):
            self.now = lock.parse_time(text)

    c = Clock()
    monkeypatch.setattr(lock, "clock", lambda: c.now)
    return c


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


def write(batch, rows=(), attempts=(), attempt_of=None):
    """Score rows of the cells ``rows`` (each from attempt 1, or the attempt ``attempt_of`` gives the cell, as the
    runner records it in the row) and the attempt log."""
    root = yaml.safe_load((batch / "config.resolved.yaml").read_text())["task_set"]
    (batch / "scores.jsonl").write_text("".join(
        json.dumps({"label": c[0], "system": c[0], "task_id": c[1], "run_index": c[2], "status": "correct",
                    "correct": True, "task_set": root, "attempt": (attempt_of or {}).get(c, 1)}) + "\n"
        for c in rows))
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


def reference_check(tmp_path, answers, items=("item-001", "item-002"), *, batch=None, heldout=True, task_set=None,
                    modified="2026-12-07T12:00"):
    """The --out folder of scripts/reference_check.py as it writes it: key.json names the batch it was built from,
    whether it is held-out, and the folder of its tasks. ``modified`` is the time of the two files: after every
    attempt of these batches and before EARLY, whatever day the tests run on."""
    folder = tmp_path / "refcheck"
    folder.mkdir(exist_ok=True)
    key = {"batch": str(batch if batch is not None else tmp_path / "eval" / "heldout"), "run_index": 0, "seed": 1,
           "heldout": heldout, "task_set": str(task_set or (tmp_path / "tasks" / "heldout").resolve()),
           "tasks": {}, "items": [{"id": i, "task_id": "secret_a"} for i in items]}
    (folder / "key.json").write_text(json.dumps(key))
    (folder / "answers.json").write_text(json.dumps(answers))
    if modified is not None:
        t = lock.parse_time(modified).timestamp()
        for name in ("key.json", "answers.json"):
            os.utime(folder / name, (t, t))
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
    (("single", "secret_a", 0), None, 1),           # run 0 not settled everywhere: R is 1, its open cell drops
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
    if r < lock.MAX_RUNS:                         # why R is below 3, in counts: the first run index left open
        k = open_cell[2]
        assert f"R = {r}: at run index {k} not every cell was settled at the lock (never attempted 1)" in out
        assert ("R is 1 at the least" in out) is (k == 0)


def test_at_the_deadline_cells_that_ended_unscored_are_scored_first(tmp_path, capsys):
    """A run that ended unscored is scored from its saved state, which runs nothing (plan §9): at the deadline the
    lock waits for that scoring instead of losing the run index; a cell that cannot be scored is left explicitly."""
    batch = make_batch(tmp_path)
    unscored = ("single", "secret_a", 2)
    rows = [c for c in cells() if c != unscored]
    write(batch, rows, [attempt(c) for c in rows] + [attempt(unscored, "unscored")])
    before = (batch / "attempts.jsonl").read_bytes()
    code, out = run(capsys, batch, "--now", AFTER_DEADLINE)
    assert code == 1 and not (batch / lock.LOCK).exists() and (batch / "attempts.jsonl").read_bytes() == before
    assert f"python experiments/evaluate.py --score-unscored {lock.show(batch)}" in out
    assert "1 cell ended unscored" in out and "--leave-unscored" in out
    code, out = run(capsys, batch, "--now", AFTER_DEADLINE, "--leave-unscored")
    info = json.loads((batch / lock.LOCK).read_text())
    assert code == 0 and info["R"] == 2 and info["unscored_left"] == 1 and info["condition"] == "deadline"
    assert "1 cell that ended unscored was left (--leave-unscored): it is not settled" in out
    assert "R = 2: at run index 2 not every cell was settled at the lock (ended unscored 1)" in out


def test_a_batch_whose_cells_are_settled_needs_no_leave_unscored(tmp_path, capsys):
    batch = settled_batch(tmp_path)
    code, out = run(capsys, batch, "--now", AFTER_DEADLINE, "--leave-unscored")
    info = json.loads((batch / lock.LOCK).read_text())
    assert code == 0 and info["R"] == 3 and info["unscored_left"] == 0 and "left (--leave-unscored)" not in out


def test_the_largest_settled_r(tmp_path):
    states = {c: "scored" for c in cells()}
    assert lock.largest_settled_r(states) == 3
    states[("single", "secret_a", 2)] = "rerun"
    assert lock.largest_settled_r(states) == 3
    states[("single", "secret_a", 2)] = "new"
    assert lock.largest_settled_r(states) == 2
    states[("single", "secret_a", 0)] = "unscored"
    assert lock.largest_settled_r(states) == 1


# --- the time of the lock (plan §2: the attempt log records it) ------------------------------------------------

def test_a_lock_time_later_than_the_clock_is_refused(tmp_path, capsys, clock):
    batch = settled_batch(tmp_path)
    before = (batch / "attempts.jsonl").read_bytes()
    clock.set("2026-12-08T09:00")
    code, out = run(capsys, batch, "--now", AFTER_DEADLINE)
    assert code == 3 and "later than the clock" in out and "2026-12-08T09:00" in out
    assert not (batch / lock.LOCK).exists() and (batch / "attempts.jsonl").read_bytes() == before
    clock.set("2026-12-13T00:00")                                     # the clock itself may lock
    code, out = run(capsys, batch)
    info = json.loads((batch / lock.LOCK).read_text())
    assert code == 0 and info["locked_at"] == LATEST and info["time_given"] is False      # Dec 12, 23:59 at the latest
    assert info["written_at"] == "2026-12-13T00:00:00-05:00"


@pytest.mark.parametrize("given, refused", [
    ("2026-12-06T09:59", True),         # before every attempt of the batch
    ("2026-12-06T10:03:02", True),      # after the last start (10:03), before that attempt ended (5 s later)
    ("2026-12-06T10:03:06", False),
])
def test_a_lock_time_before_the_last_attempt_ended_is_refused(tmp_path, capsys, given, refused):
    batch = make_batch(tmp_path)
    out_of_attempts = ("adaptive", "secret_a", 2)
    rows = [c for c in cells() if c != out_of_attempts]
    write(batch, rows, [attempt(c) for c in rows] + [attempt(out_of_attempts, "infra", n) for n in (1, 2, 3)])
    ref = reference_check(tmp_path, {}, items=(), modified="2026-12-06T08:00")
    code, out = run(capsys, batch, "--reference-check", ref, "--now", given)
    assert (code == 3) is refused and (batch / lock.LOCK).exists() is not refused
    if refused:
        assert "before the last attempt of the batch ended (2026-12-06T10:03:05-05:00)" in out


def test_a_lock_time_before_a_row_was_scored_later_is_refused(tmp_path, capsys):
    batch = settled_batch(tmp_path)
    rows = [json.loads(x) for x in (batch / "scores.jsonl").read_text().splitlines()]
    rows[0]["scored_later"] = "2026-12-07T09:00:00"                   # --score-unscored scored this cell then
    (batch / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    ref = reference_check(tmp_path, {"item-001": "A", "item-002": "B"})
    code, out = run(capsys, batch, "--reference-check", ref, "--now", "2026-12-07T08:00")
    assert code == 3 and "2026-12-07T09:00:00-05:00" in out and not (batch / lock.LOCK).exists()
    assert run(capsys, batch, "--reference-check", ref, "--now", EARLY)[0] == 0


def test_a_lock_time_before_the_reference_check_closed_is_refused(tmp_path, capsys):
    batch = settled_batch(tmp_path)
    ref = reference_check(tmp_path, {"item-001": "A", "item-002": "B"}, modified="2026-12-08T12:00")
    code, out = run(capsys, batch, "--reference-check", ref, "--now", EARLY)      # answered at 12:00, not by 10:00
    assert code == 3 and "before the reference check closed (2026-12-08T12:00:00-05:00)" in out
    assert not (batch / lock.LOCK).exists()
    code, _ = run(capsys, batch, "--reference-check", ref, "--now", "2026-12-08T12:30")
    info = json.loads((batch / lock.LOCK).read_text())
    assert code == 0 and info["reference_check"]["closed_at"] == "2026-12-08T12:00:00-05:00"


def test_a_lock_at_the_deadline_needs_no_closed_check_at_the_time_given(tmp_path, capsys):
    batch = make_batch(tmp_path)
    rows = cells()[:-1]
    write(batch, rows, [attempt(c) for c in rows])
    ref = reference_check(tmp_path, {"item-001": "A", "item-002": None}, modified="2026-12-13T08:00")   # still open
    code, out = run(capsys, batch, "--reference-check", ref, "--now", "2026-12-13T00:30")
    assert code == 0 and json.loads((batch / lock.LOCK).read_text())["condition"] == "deadline"


# --- a lock made after Dec 12, 23:59 (plan §2: locked "on Dec 12, 23:59 at the latest") ----------------------

LATEST = "2026-12-12T23:59:00-05:00"
LATE = {"started": "2026-12-12T23:50:00", "seconds": 1200.0}        # started before Dec 12, 23:59, ended after it


def test_a_lock_made_after_dec_12_2359_is_recorded_at_dec_12_2359(tmp_path, capsys, clock):
    """The confirmatory data are locked on Dec 12, 23:59 at the latest (plan §2): a lock made later, by the clock or
    with --now, is recorded at that moment, in lock.json and in the attempt log's note."""
    batch = settled_batch(tmp_path)
    code, out = run(capsys, batch)                                   # the clock: Dec 14, 09:00
    info = json.loads((batch / lock.LOCK).read_text())
    assert code == 0 and info["locked_at"] == LATEST and info["after_latest"] is True
    assert (info["condition"], info["R"], info["attempts_after_lock"]) == ("settled", 3, 0)
    assert info["written_at"] == "2026-12-14T09:00:00-05:00" and log(batch)[-1]["at"] == LATEST
    assert f"at {LATEST}" in out and "made after Dec 12, 23:59" in out
    given = settled_batch(tmp_path / "given")
    assert run(capsys, given, "--now", "2026-12-13T08:00")[0] == 0
    assert json.loads((given / lock.LOCK).read_text())["locked_at"] == LATEST
    clock.set("2026-12-12T23:00")                                    # before it: the time of the clock, as before
    early = settled_batch(tmp_path / "early")
    code, out = run(capsys, early)
    info = json.loads((early / lock.LOCK).read_text())
    assert code == 0 and info["locked_at"] == "2026-12-12T23:00:00-05:00" and info["after_latest"] is False
    assert "made after Dec 12, 23:59" not in out


def test_an_attempt_that_ended_after_dec_12_2359_is_outside_the_confirmatory_data(tmp_path, capsys):
    """A lock made after Dec 12, 23:59 takes the cells as they stood then. A rerun that ended later leaves its cell
    with a rerun outstanding at the lock (unresolved, plan §9) and its row unused; a first attempt that ended later
    leaves its cell never attempted, so R stays below its run index."""
    batch = make_batch(tmp_path)
    rerun, first = ("fixed", "secret_b", 1), ("single", "secret_a", 2)
    rows = [c for c in cells() if c != first]
    attempts = ([attempt(c) for c in rows if c != rerun] + [attempt(rerun, "infra"), attempt(rerun, n=2, **LATE)]
                + [attempt(first, "crash_system", **LATE)])
    write(batch, rows, attempts, attempt_of={rerun: 2})
    code, out = run(capsys, batch, "--now", "2026-12-12T23:00")      # before it: no attempt may end after the lock
    assert code == 3 and "before the last attempt of the batch ended (2026-12-13T00:10:00-05:00)" in out
    code, out = run(capsys, batch)                                   # the clock: Dec 14
    info = json.loads((batch / lock.LOCK).read_text())
    assert code == 0 and info["locked_at"] == LATEST and info["condition"] == "deadline" and info["R"] == 2
    assert info["attempts_after_lock"] == 2 and info["cells"]["unresolved"] == 1
    assert info["cells"]["by_run_index"]["2"]["new"] == 1 and info["cells"]["by_run_index"]["1"]["rerun"] == 1
    assert "2 attempts ended after the time of the lock: outside the confirmatory data" in out
    assert lock.after_lock(batch) == {(*rerun, 2), (*first, 1)}
    every = [json.loads(x) for x in (batch / "scores.jsonl").read_text().splitlines()]
    kept, r = lock.confirmatory_rows(batch, every)
    assert r == 2 and len(kept) == 11                                # run indices 0 and 1, without the row of
    assert rerun not in {failures.record_cell(x) for x in kept}      # the rerun that ended late
    at_r = sum(x["run_index"] >= 2 for x in every) + sum(a["run_index"] >= 2 for a in attempts)
    assert lock.beyond_lock(batch) == (2, at_r + 2)                  # and the table counts it as a row to leave out
    assert lock.without_after_lock(batch, attempts) == [a for a in attempts if a.get("started") != LATE["started"]]


# --- the reference check of this batch (key.json names it) ---------------------------------------------------

def test_a_reference_check_written_for_another_batch_is_refused(tmp_path, capsys):
    batch = settled_batch(tmp_path)
    answers = {"item-001": "A", "item-002": "A"}
    for kw, words in (({"heldout": False}, "development batch"),
                      ({"task_set": tmp_path / "tasks" / "dev"}, "task folder"),
                      ({"batch": "results/eval/somewhere-else"}, None)):
        ref = reference_check(tmp_path, answers, **kw)
        code, out = run(capsys, batch, "--reference-check", ref, "--now", EARLY)
        if words is None:                                             # a batch folder that is not there: not checked
            assert code == 0
            (batch / lock.LOCK).unlink()
            log = (batch / "attempts.jsonl").read_text().splitlines()
            (batch / "attempts.jsonl").write_text("".join(x + "\n" for x in log[:-1]))
            continue
        assert code == 3 and words in out and "key.json" in out and not (batch / lock.LOCK).exists()
    other = make_batch(tmp_path / "o", name="dev-x")                  # a batch folder with another name
    ref = reference_check(tmp_path, answers, batch=other)
    code, out = run(capsys, batch, "--reference-check", ref, "--now", EARLY)
    assert code == 3 and "dev-x" in out and not (batch / lock.LOCK).exists()
    copy = tmp_path / "eval" / "heldout-full"                         # a copy of this batch (fullscore apply)
    copy.mkdir()
    (copy / "config.resolved.yaml").write_text((batch / "config.resolved.yaml").read_text())
    ref = reference_check(tmp_path, answers, batch=copy)
    assert run(capsys, batch, "--reference-check", ref, "--now", EARLY)[0] == 0


def test_a_key_json_that_does_not_say_whether_its_batch_is_heldout_is_refused(tmp_path, capsys):
    batch = settled_batch(tmp_path)
    ref = reference_check(tmp_path, {"item-001": "A", "item-002": "A"})
    key = json.loads((ref / "key.json").read_text())
    del key["heldout"]
    (ref / "key.json").write_text(json.dumps(key))
    code, out = run(capsys, batch, "--reference-check", ref, "--now", EARLY)
    assert code == 3 and "held-out" in out and not (batch / lock.LOCK).exists()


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


@pytest.mark.parametrize("made_by", ["rescore.json", "fullscore.json"])
def test_a_copy_that_rescore_or_fullscore_apply_wrote_is_not_locked(tmp_path, capsys, made_by):
    batch = settled_batch(tmp_path)
    (batch / made_by).write_text("{}")
    before = (batch / "attempts.jsonl").read_bytes()
    code, out = run(capsys, batch, "--now", AFTER_DEADLINE)
    assert code == 3 and "a copy that rescore or fullscore apply wrote" in out
    assert not (batch / lock.LOCK).exists() and (batch / "attempts.jsonl").read_bytes() == before


def test_an_unreadable_lock_is_rebuilt_from_the_note_in_the_attempt_log(tmp_path, capsys):
    batch = settled_batch(tmp_path)
    assert run(capsys, batch, "--now", AFTER_CHECK)[0] == 0
    good = json.loads((batch / lock.LOCK).read_text())
    for broken in ('{"locked_at": "2026-12-1', "{}", json.dumps({**good, "R": 0}), "[3]"):
        (batch / lock.LOCK).write_text(broken)
        assert lock.locked(batch) and lock.lock_r(batch) is None      # runs stay refused; R is not known
        code, out = run(capsys, batch, "--now", AFTER_DEADLINE)
        info = json.loads((batch / lock.LOCK).read_text())
        assert code == 0 and "rebuilt from the lock's note in the attempt log" in out and "already locked" not in out
        assert (info["locked_at"], info["condition"], info["R"]) == (good["locked_at"], "settled", 3)
        assert info["rebuilt_from_note"] == "2026-12-14T09:00:00-05:00" and lock.lock_r(batch) == 3
        assert len([r for r in log(batch) if not failures.is_attempt(r)]) == 1     # no second note


def test_an_unreadable_lock_without_a_note_is_refused(tmp_path, capsys):
    batch = settled_batch(tmp_path)
    (batch / lock.LOCK).write_text("{}")
    code, out = run(capsys, batch, "--now", AFTER_DEADLINE)
    assert code == 3 and "cannot be read or gives no R" in out and "no lock note" in out
    assert (batch / lock.LOCK).read_text() == "{}"


def test_lock_r_is_one_two_or_three(tmp_path):
    for r, expected in ((0, None), (1, 1), (3, 3), (4, None), ("3", None), (True, None)):
        (tmp_path / lock.LOCK).write_text(json.dumps({"R": r}))
        assert lock.lock_r(tmp_path) == expected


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


@pytest.mark.parametrize("content", ['{"locked_at": "2026-12-1', "{}", '{"R": 0}', '{"R": null}'])
def test_a_lock_json_without_a_valid_r_opens_no_gate(tmp_path, content):
    batch = make_batch(tmp_path)
    write(batch, cells(2), [attempt(c) for c in cells(2)])
    (batch / lock.LOCK).write_text(content)
    assert lock.locked(batch)                                     # what the lock forbids stays forbidden
    assert lock.needs_lock(batch, heldout=True)                   # what waits for the lock still waits
    first = lock.lock_first(batch)
    assert "cannot be read or gives no R" in first and "python -m clinforma.eval.lock" in first


def test_the_confirmatory_rows_are_those_below_the_r_of_the_lock(tmp_path):
    batch = make_batch(tmp_path)
    rows = [{"label": c[0], "system": c[0], "task_id": c[1], "run_index": c[2]} for c in cells(3)]
    assert lock.confirmatory_rows(batch, rows) == (rows, None)            # no lock: every row
    (batch / lock.LOCK).write_text(json.dumps({"R": 1}))
    kept, r = lock.confirmatory_rows(batch, rows)
    assert r == 1 and kept == [x for x in rows if x["run_index"] == 0]
    write(batch, cells(1), [attempt(c) for c in cells(1)] + [attempt(("single", "secret_a", 1), "crash_system")])
    assert lock.beyond_lock(batch) == (1, 1)                              # an attempt at run index 1
    write(batch, cells(1), [attempt(c) for c in cells(1)])
    assert lock.beyond_lock(batch) == (1, 0)
    (batch / lock.LOCK).unlink()
    assert lock.beyond_lock(batch) == (None, 0)


def test_rows_and_attempts_stamped_after_lock_are_outside_the_confirmatory_data(tmp_path):
    """A row that --score-unscored adds once the folder is locked is of a run that ended before the lock, but the
    lock's R and counts were taken without it: like the row of an attempt that ended after the time of the lock, it is
    left out of every table and counted in beyond_lock (review finding 1). So is an attempt that the runner made in the
    locked folder (stamped after_lock), with its row, whatever the machine's clock said when it started."""
    batch = make_batch(tmp_path)
    write(batch, cells(1), [attempt(c) for c in cells(1)])
    rows = [json.loads(x) for x in (batch / "scores.jsonl").read_text().splitlines()]
    late = {**rows[0], "after_lock": True, "scored_later": "2026-12-14T10:00:00"}       # scored after the lock
    every = [late, *rows[1:]]
    made = attempt(("single", "secret_b", 0), n=2, after_lock=True)            # started on Dec 6 by its record
    of_made = {**rows[3], "attempt": 2}                                         # the row that attempt wrote
    note = {"kind": "lock", "at": LATEST, "R": 1}
    assert lock.without_after_lock(batch, every + [made, note]) == every + [made, note]   # no lock: nothing after it
    assert lock.after_lock(batch, [made]) == set()
    assert lock.confirmatory_rows(batch, every) == (every, None) and lock.beyond_lock(batch, every) == (None, 0)
    (batch / lock.LOCK).write_text(json.dumps({"R": 1, "locked_at": LATEST}))
    assert lock.without_after_lock(batch, every) == rows[1:]
    assert lock.confirmatory_rows(batch, every) == (rows[1:], 1)
    assert lock.beyond_lock(batch, every) == (1, 1) and lock.beyond_lock(batch, rows) == (1, 0)
    assert lock.after_lock(batch, [made, note]) == {("single", "secret_b", 0, 2)}
    assert lock.without_after_lock(batch, [made, note, of_made], [made]) == [note]       # a note of the log stays
    write(batch, cells(1), [attempt(c) for c in cells(1)] + [made, note])
    assert lock.beyond_lock(batch, rows) == (1, 1) and lock.beyond_lock(batch, rows + [of_made]) == (1, 2)
    assert lock.confirmatory_rows(batch, rows + [of_made]) == (rows, 1)


def test_the_attempt_log_is_read_as_the_runner_reads_it(tmp_path):
    batch = make_batch(tmp_path)
    a = attempt(("single", "secret_a", 0))
    (batch / "attempts.jsonl").write_text(json.dumps(a) + "\n" + '{"label": "fixed", "task_id"' + "\n\n[1, 2]\n"
                                          + json.dumps({"kind": "lock", "R": 3}) + "\n")
    records, skipped = lock.read_log(batch)
    assert records == [a, {"kind": "lock", "R": 3}] and skipped == 2       # a line cut short, and a list
    assert lock.log_records(batch) == records
