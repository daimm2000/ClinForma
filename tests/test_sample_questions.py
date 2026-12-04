import importlib.util
import json
import random
import sys

import pytest

from clinforma.agents.questions import NO_PREFERENCE
from clinforma.paths import REPO_ROOT

spec = importlib.util.spec_from_file_location("sample_questions", REPO_ROOT / "scripts" / "sample_questions.py")
sq = importlib.util.module_from_spec(spec)
sys.modules["sample_questions"] = sq
spec.loader.exec_module(sq)


def test_questions_and_stratified_sample(tmp_path, monkeypatch, capsys):
    runs = tmp_path / "runs"
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(runs))
    rows = []
    for i, system in enumerate(["single", "fixed", "adaptive"] * 2):
        run_id = f"r{i}"
        (runs / run_id).mkdir(parents=True)
        qs = [{"draft": {"key": "outcome.boundary", "question": f"Q{i}{j} | day 30?"}, "answer": f"A{i}{j}"}
              for j in range(3)]
        (runs / run_id / "state.json").write_text(json.dumps({"questions": qs}))
        rows.append({"run_id": run_id, "system": system, "task_id": "t", "task_set": "dev", "run_index": i // 3,
                     "asked_matched": {"outcome.boundary": "outcome.boundary"}})
    batch = tmp_path / "batch"
    batch.mkdir()
    (batch / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert len(sq.questions(batch)) == 9                           # run index 0 alone, by default (plan §2, §13)
    qs = sq.questions(batch, runs=2)
    assert len(qs) == 18 and qs[0]["matched"] == "outcome.boundary"
    picked = sq.sample(qs, 7, seed=1)
    assert [q["system"] for q in picked].count("adaptive") == 3 and len(picked) == 7
    assert picked == sq.sample(qs, 7, seed=1)
    assert sq.main([str(batch), "--n", "4"]) == 0
    out = capsys.readouterr().out
    assert out.count("| outcome.boundary") == 0 and out.count("`outcome.boundary` (`outcome.boundary`)") == 4
    assert "Q" in out and " / day 30?" in out


def _q(system, i, answer=None):
    return {"system": system, "task": "t", "run": 0, "key": f"k{i}", "matched": None if answer else f"k{i}",
            "question": f"{system} question {i}", "answer": answer or f"answer {i}"}


def _pool(per_system=6):
    return [_q(s, i) for s in ("single", "fixed", "adaptive") for i in range(per_system)]


def _stratified_only(qs, n, seed):
    """The sample as it was drawn before finding CL8: stratified by system, nothing forced in."""
    by = {}
    for q in qs:
        by.setdefault(q["system"], []).append(q)
    rng = random.Random(seed)
    systems = sorted(by)
    quota = {s: n // len(systems) + (1 if i < n % len(systems) else 0) for i, s in enumerate(systems)}
    return [q for s in systems for q in rng.sample(by[s], min(quota[s], len(by[s])))]


def test_no_preference_tells_the_answer_of_an_unmatched_question():
    assert sq.no_preference(_q("single", 0, NO_PREFERENCE)) and sq.no_preference(_q("single", 0, f" {NO_PREFERENCE}\n"))
    assert not sq.no_preference(_q("single", 0)) and not sq.no_preference(_q("single", 0, "No preference for item 50824."))


def test_fill_quotas_spread_the_slots_evenly_and_pass_on_what_a_system_cannot_use():
    assert sq.fill_quotas({"adaptive": 6, "fixed": 6, "single": 6}, 7) == {"adaptive": 3, "fixed": 2, "single": 2}
    assert sq.fill_quotas({"adaptive": 1, "fixed": 6, "single": 6}, 7) == {"adaptive": 1, "fixed": 3, "single": 3}
    assert sq.fill_quotas({"adaptive": 0, "fixed": 2, "single": 9}, 8) == {"adaptive": 0, "fixed": 2, "single": 6}
    assert sq.fill_quotas({"adaptive": 2, "fixed": 1}, 9) == {"adaptive": 2, "fixed": 1}       # fewer questions than slots
    assert sq.fill_quotas({"adaptive": 2, "fixed": 1}, 0) == {"adaptive": 0, "fixed": 0} and sq.fill_quotas({}, 5) == {}


def test_fill_quotas_stay_even_when_a_system_runs_out_of_questions():
    # what a system with few questions cannot use goes to the system that has the fewest so far, not the first by name
    assert sq.fill_quotas({"adaptive": 9, "fixed": 1, "single": 9}, 7) == {"adaptive": 3, "fixed": 1, "single": 3}
    assert sq.fill_quotas({"a": 8, "b": 1, "c": 5, "d": 6}, 10) == {"a": 3, "b": 1, "c": 3, "d": 3}
    assert sq.fill_quotas({"a": 7, "b": 5, "c": 3, "d": 11, "e": 5}, 22) == {"a": 5, "b": 5, "c": 3, "d": 5, "e": 4}
    rng = random.Random(7)
    for _ in range(500):
        available = {f"s{i}": rng.randint(0, 12) for i in range(rng.randint(1, 5))}
        slots = rng.randint(0, 30)
        quota = sq.fill_quotas(available, slots)
        assert sum(quota.values()) == min(slots, sum(available.values()))
        assert all(0 <= quota[s] <= available[s] for s in available)
        left = [quota[s] for s in sorted(available) if quota[s] < available[s]]   # systems with a question left
        if left:
            assert max(quota.values()) <= min(left) + 1           # no system is two ahead of one that could take more
            assert left == sorted(left, reverse=True)             # odd slots go to the first by name


def test_every_no_preference_answer_is_in_the_sample_before_the_random_fill():
    # finding CL8: a random 20 of 72 missed every question the simulated user could not match
    unmatched = [_q("single", 90, NO_PREFERENCE), _q("single", 91, NO_PREFERENCE), _q("fixed", 92, NO_PREFERENCE),
                 _q("single", 93, NO_PREFERENCE + " ")]
    pool = _pool()
    qs = pool[:5] + unmatched[:2] + pool[5:11] + unmatched[2:] + pool[11:]
    for seed in range(20):
        picked = sq.sample(qs, 10, seed)
        assert picked[:4] == unmatched                                # all of them, first, in file order
        fill = picked[4:]
        assert len(fill) == 6 and all(q in pool for q in fill) and len({id(q) for q in picked}) == 10
        assert sorted(q["system"] for q in fill) == ["adaptive"] * 2 + ["fixed"] * 2 + ["single"] * 2
        assert picked == sq.sample(qs, 10, seed)
    assert sq.sample(qs, 10, seed=1) != sq.sample(qs, 10, seed=2)


def test_the_sample_grows_when_there_are_more_no_preference_answers_than_asked_for():
    unmatched = [_q("single", 90 + i, NO_PREFERENCE) for i in range(5)]
    qs = _pool() + unmatched
    assert sq.sample(qs, 3, seed=1) == unmatched and sq.sample(qs, 5, seed=1) == unmatched
    assert sq.sample(unmatched, 2, seed=1) == unmatched               # the no-answers ablation: every answer is one
    assert sq.sample([], 20, seed=1) == []


def test_the_fill_reaches_the_asked_size_when_one_system_has_few_questions():
    qs = [_q("adaptive", 0)] + [_q("fixed", i) for i in range(8)] + [_q("single", i) for i in range(8)]
    picked = sq.sample(qs, 9, seed=3)
    assert len(picked) == 9 and [q["system"] for q in picked].count("adaptive") == 1
    assert len(sq.sample(qs, 40, seed=3)) == 17                       # never more than there are


def test_without_no_preference_answers_the_sample_is_the_earlier_stratified_one():
    qs = _pool(per_system=9)
    for n, seed in ((7, 1), (20, 20261203), (27, 5)):
        assert sq.sample(qs, n, seed) == _stratified_only(qs, n, seed)


def _batch(tmp_path, monkeypatch, runs_questions, rows):
    runs = tmp_path / "runs"
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(runs))
    for run_id, qs in runs_questions.items():
        (runs / run_id).mkdir(parents=True)
        (runs / run_id / "state.json").write_text(json.dumps({"questions": qs}))
    batch = tmp_path / "batch"
    batch.mkdir()
    (batch / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    return batch


def test_main_says_how_the_sample_is_made_up(tmp_path, monkeypatch, capsys):
    asked = [{"draft": {"key": "outcome.boundary", "question": f"Q{j}"}, "answer": f"A{j}"} for j in range(5)]
    odd = {"draft": {"key": "cohort.exclusion.early_exit", "question": "An unmatched one"}, "answer": NO_PREFERENCE}
    matched = {"outcome.boundary": "outcome.boundary", "cohort.exclusion.early_exit": None}
    batch = _batch(tmp_path, monkeypatch, {"r0": asked, "r1": asked[:2] + [odd] + asked[2:]}, [
        {"run_id": "r0", "system": "fixed", "task_id": "t", "run_index": 0, "asked_matched": matched},
        {"run_id": "r1", "system": "single", "task_id": "t", "run_index": 0, "asked_matched": matched}])
    assert sq.main([str(batch), "--n", "5"]) == 0
    out = capsys.readouterr().out
    assert "11 questions" in out and "sample of 5" in out and "all 1 answered" in out and "4 drawn at random" in out
    lines = [line for line in out.splitlines() if line.startswith("| ")]
    assert lines[1].startswith("| 1 | single | t | 0 | `cohort.exclusion.early_exit` (`None`) | An unmatched one | "
                               + NO_PREFERENCE)
    assert len(lines) == 1 + 5


def test_questions_come_from_the_last_attempt_of_each_run(tmp_path, monkeypatch, capsys):
    first = [{"draft": {"key": "k", "question": "from the attempt that was redone"}, "answer": NO_PREFERENCE}]
    last = [{"draft": {"key": "k", "question": "from the attempt that counts"}, "answer": "A"}]
    row = {"system": "single", "task_id": "t", "run_index": 0, "asked_matched": {"k": "k"}}
    batch = _batch(tmp_path, monkeypatch, {"r0": first, "r1": last}, [dict(row, run_id="r0"), dict(row, run_id="r1")])
    assert [q["question"] for q in sq.questions(batch)] == ["from the attempt that counts"]
    assert "1 duplicate" in capsys.readouterr().err


def test_a_run_without_a_saved_state_is_skipped_with_a_warning(tmp_path, monkeypatch, capsys):
    # Howie, Dec 4: no rigid rules; the sample is drawn from the runs that have a state, and the output says so
    asked = [{"draft": {"key": "k", "question": "Kept?"}, "answer": "A"}]
    row = {"system": "single", "task_id": "t", "task_set": "dev", "run_index": 0, "asked_matched": {"k": "k"}}
    batch = _batch(tmp_path, monkeypatch, {"r0": asked},
                   [dict(row, run_id="r0"), dict(row, run_id="gone", system="fixed")])
    pool = sq.read_pool(batch)
    assert [q["question"] for q in pool.questions] == ["Kept?"] and (pool.runs, pool.skipped) == (2, 1)
    assert sq.main([str(batch)]) == 0
    printed = capsys.readouterr()
    assert "warning: 1 of the 2 runs has no saved state under" in printed.err and "gone" not in printed.err
    assert "1 run without a saved state skipped" in printed.out and "| 1 | single | t | 0 |" in printed.out
    with pytest.raises(SystemExit):
        sq.main([str(tmp_path / "no-such-batch")])


def _two_runs(tmp_path, monkeypatch, name, task_set=None):
    """A batch of run indices 0 and 1, one run of each per system, each run with one question that names it."""
    rows, states = [], {}
    for i in (0, 1):
        for system in ("single", "fixed", "adaptive"):
            run_id = f"{system}-{i}"
            states[run_id] = [{"draft": {"key": "k", "question": f"{system} run {i}"}, "answer": "A"}]
            rows.append({"run_id": run_id, "system": system, "task_id": "t", "run_index": i,
                         "asked_matched": {"k": "k"}, **({"task_set": task_set} if task_set else {})})
    batch = _batch(tmp_path, monkeypatch, states, rows)
    return batch.rename(batch.parent / name)


def test_the_sample_is_drawn_from_run_0_unless_runs_widens_it(tmp_path, monkeypatch, capsys):
    # plan §2 and §13: the spot-check of Dec 7 to 9 reads run 0
    batch = _two_runs(tmp_path, monkeypatch, "dev-x", task_set="dev")
    assert sq.main([str(batch)]) == 0
    printed = capsys.readouterr()
    assert "3 questions in" in printed.out and "run index 0 (--runs 1)" in printed.out
    assert " run 1 |" not in printed.out and printed.err == ""
    assert sq.main([str(batch), "--runs", "2"]) == 0
    printed = capsys.readouterr()
    assert "6 questions in" in printed.out and "run indices 0 to 1 (--runs 2)" in printed.out
    assert " run 1 |" in printed.out and printed.err == "" and sq.PRELOCK_STAMP not in printed.out
    with pytest.raises(SystemExit):
        sq.main([str(batch), "--runs", "0"])


def test_a_wider_draw_from_a_heldout_batch_before_the_lock_warns_and_is_stamped(tmp_path, monkeypatch, capsys):
    # plan §2: run index 1 and 2 of a held-out batch are not read before the lock; Howie, Dec 4: a process rule warns
    # and stamps its output instead of refusing
    batch = _two_runs(tmp_path, monkeypatch, "heldout-x")
    assert sq.main([str(batch)]) == 0                                # run 0: nothing of run index 1 is read
    printed = capsys.readouterr()
    assert " run 1 |" not in printed.out and printed.err == "" and sq.PRELOCK_STAMP not in printed.out
    assert sq.main([str(batch), "--runs", "2"]) == 0
    printed = capsys.readouterr()
    assert printed.out.startswith(sq.PRELOCK_STAMP + "\n") and " run 1 |" in printed.out
    assert "warning: " in printed.err and "not locked yet" in printed.err
    assert "python -m clinforma.eval.lock" in printed.err
    # once locked, the draw keeps the run indices below R; a wider one is stamped as beyond R
    (batch / "lock.json").write_text(json.dumps({"locked_at": "2026-12-10T08:00:00-05:00", "R": 2}))
    assert sq.main([str(batch), "--runs", "2"]) == 0
    printed = capsys.readouterr()
    assert "6 questions in" in printed.out and printed.err == ""
    assert sq.PRELOCK_STAMP not in printed.out and "BEYOND THE LOCK" not in printed.out
    (batch / "lock.json").write_text(json.dumps({"locked_at": "2026-12-10T08:00:00-05:00", "R": 1}))
    assert sq.main([str(batch)]) == 0 and capsys.readouterr().err == ""
    assert sq.main([str(batch), "--runs", "2"]) == 0
    printed = capsys.readouterr()
    assert printed.out.startswith(sq.BEYOND_R_STAMP.format(r=1) + "\n") and " run 1 |" in printed.out
    assert "warning: --runs 2 goes beyond R = 1 of the lock" in printed.err
