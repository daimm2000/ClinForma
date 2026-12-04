"""The confirmatory analysis of a batch (docs/analysis_plan.md §2-§9, §14): per-task values, the runs that are
used, the verdicts, the estimates, the sensitivity analyses and the wording, on small hand-built row lists."""

import json
import math
import re
from fractions import Fraction as F

import pytest

from clinforma.eval import analysis as an
from clinforma.eval import confirm as cf
from clinforma.eval import fulldata
from clinforma.eval.rows import FOR_HOWIE, FOR_HOWIE_KEY

S, X, A = "single", "fixed", "adaptive"


def row(label, task, ri=0, correct=False, status=None, *, recall=None, must_ask=None, tokens=100_000,
        audited=True, pre=None, failure_class=None, **kw):
    """A score row. ``pre`` defaults to the final status (an audited run whose config the audit left as it was)."""
    status = status or ("correct" if correct else "runs_but_wrong")
    return {"label": label, "system": label, "task_id": task, "run_index": ri, "status": status,
            "correct": correct, "runs": status != "failed", "recall": recall,
            "must_ask": must_ask if must_ask is not None else (["k1", "k2", "k3"] if recall is not None else []),
            "tokens_spent": tokens, "audited": audited, "pre_audit_status": pre if pre is not None else status,
            "failure_class": failure_class, "task_set": "dev", "usd_list": (tokens or 0) / 1e6, **kw}


def batch(pattern, ri=0, **kw):
    """Rows for {task: (single correct, fixed correct, adaptive correct)}."""
    return [row(lab, t, ri, c, **kw) for t, cs in pattern.items() for lab, c in zip((S, X, A), cs)]


def tasks(n, prefix="t"):
    return [f"{prefix}{i:02d}" for i in range(n)]


# --- the runs that are used ---------------------------------------------------------------------------------

def test_default_runs_is_the_largest_r_whose_cells_are_all_settled():
    rows = batch({"a": (1, 1, 1), "b": (0, 1, 1)}, 0) + batch({"a": (1, 1, 1), "b": (0, 1, 1)}, 1)
    assert cf.choose_runs(rows) == 2
    third = [r for r in batch({"a": (1, 1, 1), "b": (0, 1, 1)}, 2) if not (r["label"] == X and r["task_id"] == "b")]
    assert cf.choose_runs(rows + third) == 2                     # one cell of run index 2 is not settled
    # an unresolved cell (attempted, no row) is settled (plan §2): R = 3, and the cell is dropped later
    assert cf.choose_runs(rows + third, settled=[(X, "b", 2)]) == 3
    assert cf.choose_runs(batch({"a": (1, 1, 1)}, 0)[:2]) == 1       # run 0 not settled: R = 1, its cells drop


def test_a_task_and_run_index_without_all_three_cells_is_dropped_for_all_three():
    rows = batch({"a": (0, 1, 1), "b": (0, 1, 1)}, 0) + batch({"a": (1, 1, 1), "b": (0, 1, 1)}, 1)
    rows = [r for r in rows if not (r["label"] == A and r["task_id"] == "a" and r["run_index"] == 1)]
    sel = cf.select(rows, runs=2)
    assert sel.tasks == ["a", "b"]
    assert sel.dropped == [("a", 1, (A,))]
    assert [len(sel.cells[("a", lab)]) for lab in (S, X, A)] == [1, 1, 1]        # run index 1 gone for all three
    assert cf.shares(sel, S) == [F(0), F(0)]                     # single's run-1 success on "a" is not used


def test_a_task_that_keeps_no_run_index_leaves_every_analysis():
    rows = batch({"a": (0, 1, 1)}, 0) + [row(S, "b"), row(X, "b")]
    sel = cf.select(rows, runs=1)
    assert sel.tasks == ["a"] and sel.left_out == ["b"]


def test_runs_beyond_r_are_not_read():
    rows = batch({"a": (0, 1, 1)}, 0) + batch({"a": (1, 0, 0)}, 1)
    sel = cf.select(rows, runs=1)
    assert cf.shares(sel, S) == [F(0)] and cf.shares(sel, A) == [F(1)]


def test_s4_puts_back_unresolved_cells_as_incorrect():
    rows = batch({"a": (1, 1, 1), "b": (1, 1, 1)}, 0)
    rows = [r for r in rows if not (r["label"] == S and r["task_id"] == "b")]
    plain = cf.select(rows, runs=1, unresolved=[(S, "b", 0)])
    assert plain.tasks == ["a"] and plain.dropped == [("b", 0, (S,))]
    s4 = cf.select(rows, runs=1, unresolved=[(S, "b", 0)], put_back=True)
    assert s4.tasks == ["a", "b"] and s4.put_back == [("b", 0)]
    assert cf.shares(s4, S) == [F(1), F(0)] and cf.shares(s4, A) == [F(1), F(1)]
    # a missing cell that nobody named unresolved stays dropped in S4 too
    assert cf.select(rows, runs=1, put_back=True).dropped == [("b", 0, (S,))]


def test_attempts_give_crashed_and_unresolved_cells():
    rows = batch({"a": (1, 1, 1)})
    attempts = [{"label": S, "task_id": "b", "run_index": 0, "attempt": 1, "class": "infra"},
                {"label": S, "task_id": "b", "run_index": 0, "attempt": 2, "class": "crash_system"},
                {"label": X, "task_id": "b", "run_index": 0, "attempt": 1, "class": "infra"},
                {"label": A, "task_id": "b", "run_index": 0, "attempt": 1, "class": "unscored"},
                {"label": A, "task_id": "a", "run_index": 0, "attempt": 1, "class": "complete"}]
    crashed, unresolved, unscored = cf.attempt_cells(attempts, rows)
    assert crashed == {(S, "b", 0)}
    assert unresolved == {(X, "b", 0), (A, "b", 0)}
    assert unscored == {(A, "b", 0)}


def test_a_crashed_cell_is_an_incorrect_run_not_a_dropped_one():
    rows = batch({"a": (1, 1, 1), "b": (0, 1, 1)})
    rows = [r for r in rows if not (r["label"] == A and r["task_id"] == "b")]
    sel = cf.select(rows, runs=1, crashed=[(A, "b", 0)])
    assert sel.tasks == ["a", "b"] and not sel.dropped
    crash = sel.cells[("b", A)][0]
    assert crash.system_failure and not crash.correct and crash.status == "failed" and crash.tokens is None


def test_a_crashed_cell_with_a_saved_state_is_scored_from_it_and_still_counts_as_failed(tmp_path, monkeypatch):
    """Plan §3, §9: a crash_system cell whose saved state exists keeps the recall and the status before the audit
    that the state gives, and stays an incorrect, failed run (a system failure); a crashed cell whose state is gone
    is failed before and after the audit and has no recall, as before."""
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    rows = [r for r in _six_up() if not (r["label"] == X and r["task_id"] in ("t00", "t01"))]
    attempts = [{"label": X, "system": X, "task_id": t, "run_index": 0, "attempt": 1, "class": "crash_system",
                 "run_id": f"crash-{t}"} for t in ("t00", "t01")]
    b = _write(tmp_path / "dev-x", rows, attempts=attempts)
    (tmp_path / "runs" / "crash-t00").mkdir(parents=True)
    (tmp_path / "runs" / "crash-t00" / "state.json").write_text("{}")          # t01's saved state is gone
    calls = []

    def scored(run_dir, task_dir, spans, before_audit):
        calls.append((run_dir.name, task_dir.name, before_audit))
        out = row(X, "t00", recall=0.5, pre="correct", status="failed", tokens=90_000)
        del out["label"], out["failure_class"]
        return out

    monkeypatch.setattr(cf, "score_crashed", scored)
    inputs = cf.read_batch(b)
    assert calls == [("crash-t00", "t00", True)]                    # a folder not scored on the full data
    assert inputs.crashed == {(X, "t01", 0)}
    crash = [r for r in inputs.rows if r.get(cf.CRASH_FROM_STATE)]
    assert [cf.cell(r) for r in crash] == [(X, "t00", 0)] and crash[0]["failure_class"] == "crash_system"
    sel = cf.select(inputs.rows, runs=1, crashed=inputs.crashed)
    t00, t01 = sel.cells[("t00", X)][0], sel.cells[("t01", X)][0]
    assert (t00.correct, t00.status, t00.system_failure, t00.recall, t00.before) == (False, "failed", True, F(1, 2),
                                                                                       "correct")
    assert (t01.correct, t01.status, t01.system_failure, t01.recall, t01.before) == (False, "failed", True, None,
                                                                                       "failed")
    res = cf.analyse(inputs.rows, runs=1, crashed=inputs.crashed)
    assert res["crashed_from_state"][X] == 1 and res["crashed_without_row"][X] == 1
    assert res["hypotheses"]["H2"]["left_out"] == ["t01"]          # t00 keeps its recall in H2
    assert res["hypotheses"]["H1"]["before"]["correct"] == res["hypotheses"]["H1"]["after"]["correct"] + 1
    assert cf.main([str(b)]) == 0
    md = (b / "confirm.md").read_text()
    assert "1 crashed cell was scored from its saved state" in md and "1 crashed cell has no saved state" in md


@pytest.mark.demo_data
def test_a_crashed_cell_is_scored_from_the_saved_state_the_orchestrator_left(tmp_path, monkeypatch):
    """The whole path on a development task: the state of the crashed attempt, its task folder, the scorer."""
    from clinforma.agents.questions import AskedQuestion
    from clinforma.agents.schemas import QuestionDraft
    from clinforma.eval.check_task import load_task
    from clinforma.paths import REPO_ROOT
    from clinforma.spec import TaskSpec
    from clinforma.state import RunState

    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    task = load_task(REPO_ROOT / "eval" / "tasks" / "dev" / "hf_readmission_30d")
    draft = QuestionDraft(key="outcome.boundary", question="?", alternatives=["a", "b"],
                          patient={"note": "n", "events": [{"time": "2170-01-01 00:00", "code": "MEDS_BIRTH"}]},
                          outcomes=["positive", "negative"])
    answer = task.hidden_spec.fields["outcome.boundary"].note
    RunState(run_id="crash-hf", system=X, request=task.request, task_id=task.task_id,
             spec=TaskSpec(request=task.request), final_config=None, status="failed", stopped="crash",
             error="KeyError: 'x'", pre_audit_config=task.reference_yaml,
             questions=[AskedQuestion(draft=draft, asked_by="planner", answer=answer)]).save(
        tmp_path / "runs" / "crash-hf")
    rows = [row(lab, task.task_id, recall=0.5, must_ask=["k"]) for lab in (S, A)]
    b = _write(tmp_path / "dev-x", rows, attempts=[{"label": X, "system": X, "task_id": task.task_id, "run_index": 0,
                                                    "attempt": 1, "class": "crash_system", "run_id": "crash-hf"}])
    inputs = cf.read_batch(b)
    assert not inputs.crashed and inputs.crash_not_scored == 0
    r = cf.select(inputs.rows, runs=1, crashed=inputs.crashed).cells[(task.task_id, X)][0]
    assert (r.correct, r.status, r.system_failure, r.before) == (False, "failed", True, "correct")
    assert r.recall == F(1, len(task.must_ask))


def test_a_crashed_cell_of_a_full_data_folder_is_not_scored_on_the_demo_data(tmp_path, monkeypatch):
    """A folder scored on the full data never takes a status from the demo data: the crashed run's status before the
    audit is not evaluated (``before_audit`` False), and counts as failed."""
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    rows = _full([r for r in _six_up() if not (r["label"] == X and r["task_id"] == "t00")])
    attempts = [{"label": X, "system": X, "task_id": "t00", "run_index": 0, "attempt": 1, "class": "crash_system",
                 "run_id": "crash-t00"}]
    b = _write(tmp_path / "dev-x-full", rows, attempts=attempts)
    (b / fulldata.PROVENANCE).write_text(json.dumps({"format": "clinforma-fullscore/1",
                                                     "scores": {"dataset": fulldata.FULL_BUILD}}))
    (tmp_path / "runs" / "crash-t00").mkdir(parents=True)
    (tmp_path / "runs" / "crash-t00" / "state.json").write_text("{}")
    seen = []

    def scored(run_dir, task_dir, spans, before_audit):
        seen.append(before_audit)
        out = row(X, "t00", recall=0.5, status="failed")
        out.update(pre_audit_status=None)
        return out

    monkeypatch.setattr(cf, "score_crashed", scored)
    inputs = cf.read_batch(b)
    assert seen == [False]
    assert fulldata.scored_on_full_data(b, [r for r in inputs.rows if not r.get(cf.CRASH_FROM_STATE)])
    t00 = cf.select(inputs.rows, runs=1, crashed=inputs.crashed).cells[("t00", X)][0]
    assert t00.before == "failed" and t00.recall == F(1, 2)
    res, _, _ = cf.confirm(b)                                      # still a full-data folder: no preview stamp
    assert "preview" not in res and fulldata.PREVIEW_STAMP not in (b / "confirm.md").read_text()
    assert res["crashed_from_state"][X] == 1 and res["crashed_before_unknown"][X] == 1


def test_counted_rows_are_the_cells_confirm_keeps_with_a_crashed_cell_as_a_failed_run(tmp_path, monkeypatch):
    """describe and errors count the runs confirm counts (plan §9): a dropped task and run index pair and a task
    that keeps no run index are out, a crashed cell is a failed run (failed before and after the audit when its
    saved state is gone), and how many were left out is recorded (counts only for a held-out batch)."""
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    rows = batch({"a": (1, 1, 1), "b": (0, 1, 1), "c": (1, 0, 1)})
    rows = [r for r in rows if (r["label"], r["task_id"]) not in ((A, "b"), (X, "c"))]
    attempts = [{"label": A, "task_id": "b", "run_index": 0, "attempt": 1, "class": "infra"},
                {"label": X, "task_id": "c", "run_index": 0, "attempt": 1, "class": "crash_system", "run_id": "gone"}]
    b = _write(tmp_path / "dev-x", rows, attempts=attempts)
    counted = cf.counted_rows(b)
    assert counted.computed and counted.runs == 1 and counted.dropped == [("b", 0, (A,))]
    assert counted.left_out == ["b"]
    assert sorted(cf.cell(r) for r in counted.rows) == sorted((lab, t, 0) for t in ("a", "c") for lab in (S, X, A))
    crash = next(r for r in counted.rows if r.get("no_row"))
    assert cf.cell(crash) == (X, "c", 0) and crash["system"] == X and crash["task_set"] == "dev"
    run = cf.run_from_row(crash)
    assert (run.correct, run.status, run.before, run.system_failure) == (False, "failed", "failed", True)
    assert (counted.rows_read, counted.rows_dropped, counted.rows_beyond_r) == (7, 2, 0)
    assert (counted.crash_from_state, counted.crash_without_state) == (0, 1)
    rec = counted.record(heldout=True)
    assert (rec["dropped_pairs"], rec["left_out_tasks"], rec["runs_counted"]) == (1, 1, 6)
    assert "dropped" not in rec and "left_out" not in rec                      # counts only: no task named
    assert counted.record(heldout=False)["left_out"] == ["b"]
    # one run index: run 0 alone is read
    later = batch({"a": (0, 0, 0), "b": (0, 0, 0), "c": (0, 0, 0)}, 1)
    b2 = _write(tmp_path / "dev-y", rows + later, attempts=attempts)
    two = cf.counted_rows(b2)
    assert two.runs == 2 and len(two.rows) == 15 and not two.left_out      # b keeps run index 1
    one = cf.counted_rows(b2, runs=1)
    assert len(one.rows) == 6 and all(cf.cell(r)[2] == 0 for r in one.rows) and one.left_out == ["b"]
    # a batch without one label per system: its rows as read, not selected
    ablation = _write(tmp_path / "dev-z", rows + [dict(r, label="adaptive-x") for r in rows if r["label"] == A])
    other = cf.counted_rows(ablation)
    assert not other.computed and other.reason == cf.NOT_ONE_LABEL and len(other.rows) == 9


def test_a_crashed_cell_in_a_dropped_pair_is_not_counted_and_is_named_apart(tmp_path, monkeypatch, capsys):
    """Plan §9: a crashed cell whose task and run index pair is dropped (another system has no usable cell there) is
    no run of the analysis. confirm.md counts the crashed cells the analysis keeps, as describe and errors do, and
    says how many fall in dropped pairs."""
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    out = {(A, "t00"), (S, "t00"), (X, "t01"), (S, "t01"), (X, "t02")}
    rows = [r for r in _six_up() if (r["label"], r["task_id"]) not in out]
    attempts = [{"label": A, "system": A, "task_id": "t00", "run_index": 0, "attempt": 1, "class": "crash_system",
                 "run_id": "gone-a"},
                {"label": S, "system": S, "task_id": "t00", "run_index": 0, "attempt": 1, "class": "infra"},
                {"label": X, "system": X, "task_id": "t01", "run_index": 0, "attempt": 1, "class": "crash_system",
                 "run_id": "crash-x"},
                {"label": S, "system": S, "task_id": "t01", "run_index": 0, "attempt": 1, "class": "infra"},
                {"label": X, "system": X, "task_id": "t02", "run_index": 0, "attempt": 1, "class": "crash_system",
                 "run_id": "gone-x"}]
    b = _write(tmp_path / "dev-x", rows, attempts=attempts)
    (tmp_path / "runs" / "crash-x").mkdir(parents=True)
    (tmp_path / "runs" / "crash-x" / "state.json").write_text("{}")

    def scored(run_dir, task_dir, spans, before_audit):
        r = row(X, "t01", recall=0.5, status="failed")
        del r["label"], r["failure_class"]
        return r

    monkeypatch.setattr(cf, "score_crashed", scored)
    res, _, _ = cf.confirm(b)
    assert res["dropped"] == [["t00", 0, [S]], ["t01", 0, [S]]]
    assert res["crashed_without_row"] == {S: 0, X: 1, A: 0} and res["crashed_from_state"] == {S: 0, X: 0, A: 0}
    assert res["crashed_dropped"] == {S: 0, X: 1, A: 1}
    assert res["system_failures"] == {S: 0, X: 1, A: 0}
    md = (b / "confirm.md").read_text()
    assert "1 crashed cell has no saved state" in md and "scored from" not in md
    assert "2 crashed cells fall in dropped task and run index pairs and are not counted" in md
    counted = cf.counted_rows(b)
    assert (counted.crash_from_state, counted.crash_without_state, counted.crash_dropped) == (0, 1, 2)
    note = cf.selection_note(counted.record(heldout=True))
    assert "2 task and run index pairs without a cell of every system dropped (2 rows, 2 crashed cells)" in note
    assert "1 crashed cell counted as a failed run" in note
    # a saved state that cannot be scored is counted only when its cell is kept
    attempts[2]["run_id"], attempts[4]["run_id"] = "bad-x1", "bad-x2"
    b2 = _write(tmp_path / "dev-y", rows, attempts=attempts)
    for run_id in ("bad-x1", "bad-x2"):
        (tmp_path / "runs" / run_id).mkdir(parents=True)
        (tmp_path / "runs" / run_id / "state.json").write_text("{}")

    def broken(run_dir, task_dir, spans, before_audit):
        raise ValueError("cannot be scored")

    monkeypatch.setattr(cf, "score_crashed", broken)
    res, _, _ = cf.confirm(b2)
    assert res["crashed_without_row"] == {S: 0, X: 1, A: 0} and res["crashed_dropped"] == {S: 0, X: 1, A: 1}
    assert res["crash_states_not_scored"] == 1
    assert "1 crashed cell has no saved state or one that could not be scored (1)" in (b2 / "confirm.md").read_text()


def _crashes(tmp_path, tasks_, run_index=0, with_state=None):
    """Attempts in which fixed crashed on ``tasks_`` (run id crash-<task>), and their saved states under runs/ for
    the tasks in ``with_state`` (all of them by default)."""
    for t in tasks_ if with_state is None else with_state:
        (tmp_path / "runs" / f"crash-{t}").mkdir(parents=True)
        (tmp_path / "runs" / f"crash-{t}" / "state.json").write_text("{}")
    return [{"label": X, "system": X, "task_id": t, "run_index": run_index, "attempt": 1, "class": "crash_system",
             "run_id": f"crash-{t}"} for t in tasks_]


def _crash_scorer(calls, **kw):
    """A stand-in for ``confirm.score_crashed`` that records the run folders it scores."""
    def scored(run_dir, task_dir, spans, before_audit):
        calls.append((run_dir.name, before_audit))
        out = row(X, task_dir.name, recall=0.5, pre="correct", status="failed", **kw)
        del out["label"], out["failure_class"]
        return out
    return scored


def test_a_crashed_cell_is_scored_from_its_state_once_and_later_reads_take_the_stored_row(tmp_path, monkeypatch,
                                                                                          capsys):
    """Plan §3, §9: a crashed cell's saved state is scored once. crash_scores.jsonl in the batch keeps the row, with
    what scored it and on what, and every later read takes that row, as every other row is fixed in scores.jsonl,
    whatever the scorer, the demo data and the saved states of the environment that reads the folder."""
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    rows = [r for r in _six_up() if not (r["label"] == X and r["task_id"] in ("t00", "t01"))]
    b = _write(tmp_path / "dev-x", rows, attempts=_crashes(tmp_path, ("t00", "t01")))
    calls = []
    monkeypatch.setattr(cf, "score_crashed", _crash_scorer(calls))
    first = cf.read_batch(b)
    assert sorted(calls) == [("crash-t00", True), ("crash-t01", True)]
    records = [json.loads(line) for line in (b / cf.CRASH_SCORES).read_text().splitlines()]
    assert sorted(r["run_id"] for r in records) == ["crash-t00", "crash-t01"]       # a development batch: no FOR_HOWIE
    rec = next(r for r in records if r["run_id"] == "crash-t00")
    assert rec["before_audit"] is True and rec["scored_at"] and rec["scorer"]["code"] and rec["scorer"]["es_aces"]
    assert rec["data"]["state"] and rec["data"]["task_folder"] == "eval/tasks/dev/t00"
    assert rec["data"]["excluded_demo_spans"] == [] and "demo_data" in rec["data"]
    assert rec["row"][cf.CRASH_FROM_STATE] is True and rec["row"]["failure_class"] == "crash_system"
    assert cf.cell(rec["row"]) == (X, "t00", 0) and rec["row"]["recall"] == 0.5

    # another environment: the saved states are not there, and a scorer would give something else
    (tmp_path / "runs").rename(tmp_path / "elsewhere")
    monkeypatch.setattr(cf, "score_crashed", lambda *a: pytest.fail("a stored crash row was scored again"))
    capsys.readouterr()
    again = cf.read_batch(b)

    def crash_rows(inputs):
        return sorted((cf.cell(r), r["recall"], r["pre_audit_status"]) for r in inputs.rows
                      if r.get(cf.CRASH_FROM_STATE))

    assert crash_rows(again) == crash_rows(first) and len(crash_rows(again)) == 2
    assert not again.crashed and not again.not_scored
    assert "warning" not in capsys.readouterr().err
    res, _, _ = cf.confirm(b)
    assert res["crashed_from_state"][X] == 2 and res["crashed_without_row"][X] == 0
    assert len((b / cf.CRASH_SCORES).read_text().splitlines()) == 2                 # nothing stored twice


def test_a_crashed_cell_at_or_beyond_r_is_neither_scored_nor_stored(tmp_path, monkeypatch):
    """Only cells below R are used (plan §2): a crashed cell of a later run index is not scored on any read that uses
    fewer run indices, and nothing of it is stored."""
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    rows = _six_up() + [dict(r, run_index=1) for r in _six_up() if not (r["label"] == X and r["task_id"] == "t00")]
    b = _write(tmp_path / "dev-x", rows, attempts=_crashes(tmp_path, ("t00",), run_index=1))
    calls = []
    monkeypatch.setattr(cf, "score_crashed", _crash_scorer(calls))
    assert cf.read_batch(b, interim=True).runs == 1
    assert cf.read_batch(b, runs=1).runs == 1
    assert cf.counted_rows(b, runs=1).runs == 1
    cf.confirm(b, interim=True)
    _lock(b, 1)
    assert cf.read_batch(b).runs == 1 and cf.counted_rows(b).runs == 1 and cf.counted_rows(b, runs=2).runs == 1
    cf.confirm(b)
    assert calls == [] and not (b / cf.CRASH_SCORES).exists()
    (b / "lock.json").unlink()                                                  # R = 2: the cell is below R
    inputs = cf.read_batch(b)
    assert inputs.runs == 2 and calls == [("crash-t00", True)] and (b / cf.CRASH_SCORES).is_file()


def test_a_crashed_cell_whose_state_cannot_be_scored_here_is_warned_of_by_counts(tmp_path, monkeypatch, capsys):
    """A crashed cell below R without a stored row whose saved state is not here, or cannot be scored here, counts as
    failed before and after the audit, without a recall; stderr says so once, by counts (CLAUDE.md hard rule 2). A
    held-out batch's crash_scores.jsonl names held-out tasks: its first line says whose eyes it is for."""
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    held = str(tmp_path / "heldout")              # a held-out task set outside eval/tasks/heldout (hard rule 2)
    out = {(X, "h00"), (X, "h01"), (X, "h02")}
    rows = [dict(r, task_set=held) for r in _six_up(prefix="h") if (r["label"], r["task_id"]) not in out]
    attempts = _crashes(tmp_path, ("h00", "h01", "h02"), with_state=("h00", "h01"))      # h02's state is not here
    b = _write(tmp_path / "heldout-x", rows, attempts=attempts)
    calls = []
    scorer = _crash_scorer(calls, task_set=held)

    def scored(run_dir, task_dir, spans, before_audit):
        if task_dir.name == "h01":
            raise ValueError("the state of h01 cannot be scored")
        return scorer(run_dir, task_dir, spans, before_audit)

    monkeypatch.setattr(cf, "score_crashed", scored)
    capsys.readouterr()
    inputs = cf.read_batch(b)
    assert inputs.crashed == {(X, "h01", 0), (X, "h02", 0)} and inputs.not_scored == {(X, "h01", 0)}
    err = capsys.readouterr().err
    assert "warning: " in err and "2 crashed cells have no stored row in crash_scores.jsonl" in err
    assert "(1 not found under " in err and ", 1 that could not be scored)" in err
    assert "failed before and after the audit, without a recall" in err
    assert not re.search(r"\bh0\d\b", err) and "crash-h0" not in err            # counts only
    cf.read_batch(b)
    assert "warning" not in capsys.readouterr().err                              # once in a process
    lines = (b / cf.CRASH_SCORES).read_text().splitlines()
    assert json.loads(lines[0]) == {FOR_HOWIE_KEY: FOR_HOWIE} and FOR_HOWIE in lines[0] and len(lines) == 2
    assert json.loads(lines[1])["run_id"] == "crash-h00"
    # a folder in which nothing can be written: the row is still used, and stderr says it is not stored
    plain = _write(tmp_path / "dev-ro", _six_up()[:-3] + [r for r in _six_up()[-3:] if r["label"] != X],
                   attempts=_crashes(tmp_path, ("t06",)))
    plain.chmod(0o555)
    try:
        assert any(r.get(cf.CRASH_FROM_STATE) for r in cf.read_batch(plain).rows)
    finally:
        plain.chmod(0o755)
    assert "crash_scores.jsonl could not be written" in capsys.readouterr().err
    assert not (plain / cf.CRASH_SCORES).exists()


def test_the_warning_of_a_crashed_cell_without_a_state_here_holds_for_a_cell_in_a_dropped_pair(tmp_path, monkeypatch,
                                                                                               capsys):
    """Every reader of the folder gives the warning as the folder is read, before any selection, so it does not say
    that the cell counts: a crashed cell in a dropped task and run index pair is not counted (confirm.md says so), and
    only where an analysis keeps such a cell (S4 may put its pair back) does it count as failed before and after the
    audit, without a recall."""
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    rows = [r for r in _six_up() if (r["label"], r["task_id"]) not in {(A, "t00"), (S, "t00")}]
    attempts = [{"label": A, "system": A, "task_id": "t00", "run_index": 0, "attempt": 1, "class": "crash_system",
                 "run_id": "gone-a"},                                          # its saved state is not here
                {"label": S, "system": S, "task_id": "t00", "run_index": 0, "attempt": 1, "class": "infra"}]
    b = _write(tmp_path / "dev-x", rows, attempts=attempts)
    capsys.readouterr()
    res, _, _ = cf.confirm(b)
    err = capsys.readouterr().err
    assert res["dropped"] == [["t00", 0, [S]]] and res["crashed_dropped"] == {S: 0, X: 0, A: 1}
    assert res["crashed_without_row"] == {S: 0, X: 0, A: 0} and res["system_failures"] == {S: 0, X: 0, A: 0}
    md = (b / "confirm.md").read_text()
    assert "1 crashed cell falls in a dropped task and run index pair and is not counted" in md
    assert "1 crashed cell has no stored row in crash_scores.jsonl" in err and "(1 not found under " in err
    assert "counted as failed" not in err                                   # true of a kept cell only
    assert ("Where the analysis keeps such a cell, it counts as failed before and after the audit, without a "
            "recall.") in err


def test_a_full_data_folder_never_takes_a_crash_row_scored_on_the_demo_data(tmp_path, monkeypatch):
    """A stored crash row is used only in a folder scored as it was: a folder scored on the full data never takes the
    status before the audit that the demo data gave (``before_audit``), as it never scores one on them."""
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    rows = _full([r for r in _six_up() if not (r["label"] == X and r["task_id"] == "t00")])
    b = _write(tmp_path / "dev-x-full", rows, attempts=_crashes(tmp_path, ("t00",), with_state=()))
    (b / fulldata.PROVENANCE).write_text(json.dumps({"format": "clinforma-fullscore/1",
                                                     "scores": {"dataset": fulldata.FULL_BUILD}}))
    demo = dict(row(X, "t00", recall=0.5, pre="correct", status="failed"), failure_class="crash_system",
                **{cf.CRASH_FROM_STATE: True})
    (b / cf.CRASH_SCORES).write_text(json.dumps({"run_id": "crash-t00", "before_audit": True, "row": demo}) + "\n")
    calls = []
    monkeypatch.setattr(cf, "score_crashed", _crash_scorer(calls))
    inputs = cf.read_batch(b)
    assert (X, "t00", 0) in inputs.crashed and not any(r.get(cf.CRASH_FROM_STATE) for r in inputs.rows)
    _crashes(tmp_path, ("t00",))                                                # the saved state is here now
    monkeypatch.setattr(cf, "score_crashed", lambda *a, **k: dict(_crash_scorer(calls)(*a, **k), pre_audit_status=None))
    for _ in range(2):
        crash = [r for r in cf.read_batch(b).rows if r.get(cf.CRASH_FROM_STATE)]
        assert [(cf.cell(r), r["pre_audit_status"]) for r in crash] == [((X, "t00", 0), None)]
    assert calls == [("crash-t00", False)]
    stored = [json.loads(line) for line in (b / cf.CRASH_SCORES).read_text().splitlines()]
    assert [s["before_audit"] for s in stored] == [True, False]


def test_git_ignores_the_crash_rows_of_every_batch():
    """crash_scores.jsonl of a held-out batch names held-out tasks, and a held-out batch is not always known by its
    folder's name: the file stays out of git in every batch folder (CLAUDE.md hard rule 2)."""
    from clinforma.paths import REPO_ROOT

    assert "results/eval/*/crash_scores.jsonl" in (REPO_ROOT / ".gitignore").read_text().splitlines()


def _listing(*folders):
    """The names in each folder, sorted."""
    return [sorted(p.name for p in f.iterdir()) for f in folders]


def test_a_refusal_for_the_lock_scores_no_crashed_state_and_leaves_nothing_behind(tmp_path, monkeypatch, capsys):
    """Plan §2: confirm decides the lock's refusals on the score rows and lock.json, before any crashed cell's saved
    state is scored or stored. A held-out batch without a lock that gives R, and --runs other than the lock's R, are
    refused (exit 3) before a saved state of run index 0 or 1 is scored (before the lock no run of index 1 or 2 is
    read), and with nothing written into the folder, crash_scores.jsonl included."""
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    held = str(tmp_path / "heldout")              # a held-out task set outside eval/tasks/heldout (hard rule 2)
    out = {(X, "h00", 0), (X, "h01", 1)}
    rows = [dict(r, run_index=i, task_set=held) for i in (0, 1) for r in _six_up(prefix="h")
            if (r["label"], r["task_id"], i) not in out]
    b = _write(tmp_path / "heldout-x", rows,
               attempts=_crashes(tmp_path, ("h00",)) + _crashes(tmp_path, ("h01",), run_index=1))
    calls = []
    monkeypatch.setattr(cf, "score_crashed", _crash_scorer(calls, task_set=held))
    before = _listing(b)

    def refused(*argv, says):
        capsys.readouterr()
        assert cf.main([str(b), *argv]) == cf.EXIT_REFUSED
        assert says in capsys.readouterr().err
        assert calls == [] and _listing(b) == before

    refused(says="has no lock.json")
    refused("--demo-preview", says="has no lock.json")
    _lock(b, 1)
    before = _listing(b)
    refused("--runs", "2", "--demo-preview", says="--runs 2 goes beyond R = 1 of the lock")
    _lock(b, 2)
    refused("--runs", "1", "--demo-preview", says="--runs 1 is not R = 2 of the lock")
    (b / "lock.json").write_text("{}")
    refused("--demo-preview", says="lock.json gives no R")
    _lock(b, 2)                                   # the analysis goes ahead: the saved states are scored now
    assert cf.main([str(b), "--demo-preview"]) == 0
    assert sorted(calls) == [("crash-h00", True), ("crash-h01", True)]
    assert json.loads((b / cf.CRASH_SCORES).read_text().splitlines()[0]) == {FOR_HOWIE_KEY: FOR_HOWIE}


def test_a_refusal_for_the_full_data_scores_no_crashed_state_and_leaves_nothing_behind(tmp_path, monkeypatch, capsys):
    """Plan §3: a held-out folder not scored on the full data, the batch's own or its --s1 or --s3 folder, is refused
    (exit 3) without --demo-preview. confirm decides it on the score rows of every folder before any crashed cell's
    saved state is scored or stored, so a refused analysis scores nothing and writes nothing into any folder."""
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    held = str(tmp_path / "heldout")
    calls = []
    monkeypatch.setattr(cf, "score_crashed", _crash_scorer(calls, task_set=held))
    h = _write(tmp_path / "heldout-y", [dict(r, task_set=held) for r in _six_up(prefix="h")
                                        if (r["label"], r["task_id"]) != (X, "h00")],
               attempts=_crashes(tmp_path, ("h00",)))
    dev = _write(tmp_path / "dev-x", [r for r in _six_up() if (r["label"], r["task_id"]) != (X, "t00")],
                 attempts=_crashes(tmp_path, ("t00",)))
    s1 = _write(tmp_path / "heldout-y-s1", [dict(r, task_set=held) for r in _six_up(prefix="h")
                                            if (r["label"], r["task_id"]) != (X, "h01")],
                attempts=_crashes(tmp_path, ("h01",)))
    before = _listing(h, dev, s1)
    for argv in ([str(h), "--interim"], [str(dev), "--s1", str(s1), "--interim"], [str(dev), "--s3", str(s1)]):
        capsys.readouterr()
        assert cf.main(argv) == cf.EXIT_REFUSED
        err = capsys.readouterr().err
        assert "holds correctness on the demo data only" in err and "--demo-preview" in err
        assert calls == [] and _listing(h, dev, s1) == before
    assert cf.main([str(h), "--interim", "--demo-preview"]) == 0     # the analysis goes ahead: scored now
    assert calls == [("crash-h00", True)] and (h / cf.CRASH_SCORES).is_file()


def test_counted_rows_never_count_a_run_index_at_or_above_the_r_of_the_lock(tmp_path, monkeypatch):
    """Plan §2: once lock.json gives R, cells with a run index of R or more are not used, whatever R a caller gives:
    the R counted is the given one, at most the lock's, and its rule says so."""
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    rows = batch({"a": (1, 1, 1), "b": (0, 1, 1)}) + batch({"a": (1, 1, 1), "b": (0, 1, 1)}, 1)
    b = _write(tmp_path / "dev-x", rows)
    assert cf.counted_rows(b, runs=2).runs == 2                          # no lock: the R given
    _lock(b, 1)
    capped = cf.counted_rows(b, runs=2)
    assert (capped.runs, capped.runs_rule) == (1, "given 2, at most the R of the lock")
    assert len(capped.rows) == 6 and all(cf.cell(r)[2] == 0 for r in capped.rows)
    assert (capped.rows_read, capped.rows_beyond_r, capped.rows_dropped) == (12, 6, 0)
    assert (cf.counted_rows(b, runs=1).runs, cf.counted_rows(b, runs=1).runs_rule) == (1, "given")
    assert (cf.counted_rows(b).runs, cf.counted_rows(b).runs_rule) == (1, "R of the lock")
    assert cf.given_runs(3, 2) == (2, "given 3, at most the R of the lock")
    assert cf.given_runs(None, None) == (None, None)


def test_a_system_error_row_is_failed_and_not_correct():
    r = cf.run_from_row(row(A, "a", correct=True, failure_class="system_error"))
    assert (r.correct, r.status, r.system_failure) == (False, "failed", True)


def test_the_list_price_leaves_out_the_replays_within_the_run_and_old_rows_keep_the_metered_price():
    """H3's list price reads ``usd_list_spent`` (without the replies the run's cache replayed), as the token measure
    reads ``tokens_spent``; a row scored before that field existed falls back to ``usd_list``."""
    assert cf.run_from_row(row(A, "a", usd_list=0.04, usd_list_spent=0.02)).usd == 0.02
    assert cf.run_from_row(row(A, "a", usd_list=0.04)).usd == 0.04
    assert cf.run_from_row(row(A, "a", usd_list=0.04, usd_list_spent=None)).usd == 0.04


# --- per-task values ----------------------------------------------------------------------------------------

def test_p_is_the_exact_share_of_correct_runs_adaptive_minus_single_with_two_runs():
    rows = batch({"a": (1, 1, 1), "b": (0, 1, 1)}, 0) + batch({"a": (0, 1, 1), "b": (0, 1, 0)}, 1)
    res = cf.analyse(rows, runs=2)
    p = res["hypotheses"]["P"]
    assert p["per_task"] == {"a": F(1, 2), "b": F(1, 2)}
    assert p["estimate"] == F(1, 2) and p["k"] == 2
    # (b): adaptive right in both runs of "a" only; single in neither
    assert p["majority_difference"] == F(1, 2) and p["split"] == (2, 0)


def test_h1_status_before_the_audit():
    assert cf.run_from_row(row(X, "a", pre="runs_but_wrong", correct=True)).before == "runs_but_wrong"
    assert cf.run_from_row(row(X, "a", audited=False, pre="failed")).before == "runs_but_wrong"   # never audited
    unsaved = row(X, "a", correct=True)
    unsaved["pre_audit_status"] = None
    assert cf.run_from_row(unsaved).before == "failed"           # audited, first audited config not saved
    old = row(X, "a")
    del old["audited"]
    assert cf.run_from_row(old).before is None                   # not recorded


def test_h1_values_counts_and_condition():
    rows = [
        # task a: fixed repaired (rbw -> correct), adaptive unchanged correct: (1 - 0) / 2
        row(S, "a"), row(X, "a", correct=True, pre="runs_but_wrong"), row(A, "a", correct=True),
        # task b: adaptive rbw -> failed, fixed rbw -> rbw: (2 - 1) / 2
        row(S, "b"), row(X, "b"), row(A, "b", status="failed", pre="runs_but_wrong"),
        # task c: nothing changes
        row(S, "c"), row(X, "c"), row(A, "c"),
    ]
    h1 = cf.analyse(rows, runs=1)["hypotheses"]["H1"]
    assert h1["per_task"] == {"a": F(1, 2), "b": F(1, 2), "c": F(0)}
    assert h1["k"] == 2 and h1["estimate"] == F(1, 3)
    assert h1["before"] == {"correct": 1, "runs_but_wrong": 5, "failed": 0}
    assert h1["after"] == {"correct": 2, "runs_but_wrong": 3, "failed": 1}
    assert h1["condition"] is False                              # one more failed config after the audit


def test_h1_is_not_computed_when_rows_do_not_record_the_audit():
    rows = batch({"a": (1, 1, 1)})
    for r in rows:
        del r["audited"]
    h1 = cf.analyse(rows, runs=1)["hypotheses"]["H1"]
    assert h1["computed"] is False and h1["verdict"] == "not computed"


def test_h2_uses_underspecified_tasks_larger_p_and_smaller_k():
    rows = []
    for t in tasks(7):                                           # fixed ahead of single on all 7, adaptive on 6
        rows += [row(S, t, recall=1 / 3), row(X, t, recall=1.0), row(A, t, recall=1.0 if t != "t06" else 1 / 3)]
    rows += batch({"full": (0, 1, 1)})                           # a fully specified task: not in H2
    h2 = cf.analyse(rows, runs=1)["hypotheses"]["H2"]
    assert h2["n_tasks"] == 7
    assert h2["comparisons"][X]["k"] == 7 and h2["comparisons"][A]["k"] == 6
    assert h2["comparisons"][X]["p"] == F(2, 128) and h2["comparisons"][A]["p"] == F(2, 64)
    assert h2["p"] == F(2, 64) and h2["k"] == 6
    assert h2["comparisons"][X]["per_task"]["t00"] == F(2, 3)        # exact: 1 - 1/3


def test_h3_leaves_out_system_failures_and_runs_without_tokens_and_lists_the_task():
    rows = [
        row(S, "a"), row(X, "a", tokens=200), row(A, "a", tokens=100),
        row(S, "b"), row(X, "b", tokens=400), row(A, "b", tokens=100),
        row(A, "b", 1, tokens=900_000, failure_class="system_error"), row(X, "b", 1, tokens=400), row(S, "b", 1),
        row(S, "a", 1), row(X, "a", 1, tokens=None), row(A, "a", 1, tokens=100),
        row(S, "c"), row(X, "c", tokens=None), row(A, "c", tokens=50),
        row(S, "c", 1), row(X, "c", 1, tokens=0), row(A, "c", 1, tokens=50),
    ]
    h3 = cf.analyse(rows, runs=2)["hypotheses"]["H3"]
    assert h3["left_out"] == ["c"]                               # fixed has no token value on c
    assert h3["per_task"]["a"] == pytest.approx(math.log(100) - math.log(200))
    assert h3["per_task"]["b"] == pytest.approx(math.log(100) - math.log(400))    # the failure's 900k is left out
    assert h3["system_failures"] == {S: 0, X: 0, A: 1}
    assert h3["ratio"] == pytest.approx(math.exp((math.log(.5) + math.log(.25)) / 2))


# --- verdicts -----------------------------------------------------------------------------------------------

def _six_up(n_tasks=7, recall=True, prefix="t"):
    """Adaptive right and single wrong on six tasks; fixed like adaptive; recall and tokens favour the claims."""
    rows = []
    for i, t in enumerate(tasks(n_tasks, prefix)):
        up = i < 6
        rows += [row(S, t, correct=not up, recall=.5 if recall else None, tokens=200_000),
                 row(X, t, correct=True, recall=1.0 if recall else None, tokens=150_000 + i),
                 row(A, t, correct=True, recall=1.0 if recall else None, tokens=50_000 + i)]
    return rows


def test_no_task_differs():
    rows = batch({t: (1, 1, 1) for t in tasks(8)})
    res = cf.analyse(rows, runs=1)
    p = res["hypotheses"]["P"]
    assert p["k"] == 0 and p["verdict"] == "not testable"
    assert "differed on 0 tasks; fewer than 6 cannot be tested" in p["sentence"]
    assert res["hypotheses"]["H3"]["non_inferior"] is True       # the same share on every task


def test_member_with_fewer_than_six_non_zero_tasks_is_not_testable_and_not_in_holm():
    rows = batch({**{t: (0, 1, 1) for t in tasks(5)}, **{t: (1, 1, 1) for t in tasks(3, "u")}})
    p = cf.analyse(rows, runs=1)["hypotheses"]["P"]
    assert (p["k"], p["verdict"], p["level"]) == (5, "not testable", None)
    assert p["p"] == F(2, 32)


def test_supported_p_and_h3_with_holm_levels():
    res = cf.analyse(_six_up(), runs=1, coverage=[
        {"label": lab, "task_id": t, "run_index": 0, "patient_recall_h2": 1.0 if lab != S else .5, "s2a": False,
         "s2b": False} for t in tasks(7) for lab in (S, X, A)])
    h = res["hypotheses"]
    assert h["P"]["p"] == F(2, 64) and h["P"]["verdict"] == "supported"
    assert h["H2"]["verdict"] == "supported" and h["H2"]["condition"]["holds"] is True
    assert h["H3"]["verdict"] == "supported" and h["H3"]["non_inferior"] is True
    assert h["H1"]["verdict"] == "not testable"
    # three testable members with p = 2/64, 2/64 and 2/128: Holm reads the smallest at .05/3
    assert h["H2"]["level"] == pytest.approx(.05 / 3)
    assert h["H3"]["level"] == pytest.approx(.025) and h["P"]["level"] == pytest.approx(.05)
    assert h["P"]["robust"] is True and h["H3"]["robust"] is True
    assert "the adaptive graph used" in h["H3"]["sentence"] and "not worse by 20 points" in h["H3"]["sentence"]


def test_a_rejection_in_the_unclaimed_direction_is_contradicted():
    rows = batch({**{t: (1, 0, 0) for t in tasks(7)}})
    p = cf.analyse(rows, runs=1)["hypotheses"]["P"]
    assert p["rejected"] and p["verdict"] == "contradicted"
    assert "the data contradict the claim" in p["sentence"] and "the single agent was correct more often" in p["sentence"]


def test_h1_condition_not_met_wording():
    rows = []
    for t in tasks(6):                       # every fixed and adaptive run goes from runs-but-wrong to failed
        rows += [row(S, t), row(X, t, status="failed", pre="runs_but_wrong"),
                 row(A, t, status="failed", pre="runs_but_wrong")]
    h1 = cf.analyse(rows, runs=1)["hypotheses"]["H1"]
    assert h1["verdict"] == "rejected, condition not met"
    assert "because configs stopped running, not because they were repaired" in h1["sentence"]


def test_h2_with_one_comparison_rejected():
    rows = []
    for i, t in enumerate(tasks(7)):        # fixed ahead on 7 tasks (p = 1/64); adaptive on 4 of 7 (not rejected)
        rows += [row(S, t, recall=.5), row(X, t, recall=1.0), row(A, t, recall=1.0 if i < 4 else .5)]
    rows += batch({t: (1, 1, 1) for t in tasks(1, "f")})
    h2 = cf.analyse(rows, runs=1)["hypotheses"]["H2"]
    assert h2["verdict"] == "not testable"                         # adaptive has k = 4
    rows = []
    for i, t in enumerate(tasks(8)):        # adaptive: 6 up, 2 down -> p = 74/256 > .05; fixed: 8 up -> 2/256
        rows += [row(S, t, recall=.5), row(X, t, recall=1.0), row(A, t, recall=1.0 if i < 6 else 0.0)]
    h2 = cf.analyse(rows, runs=1)["hypotheses"]["H2"]
    assert h2["verdict"] == "not rejected"
    assert h2["sentence"].startswith("H2 is not supported: fixed vs single")


def test_h2_condition_is_not_computed_without_coverage():
    h2 = cf.analyse(_six_up(), runs=1)["hypotheses"]["H2"]
    assert h2["condition"]["computed"] is False
    assert h2["verdict"] == "rejected, condition not computed"


def test_h2_condition_fails_on_patient_grounded_recall():
    cov = [{"label": lab, "task_id": t, "run_index": 0, "patient_recall_h2": .5, "s2a": False, "s2b": False}
           for t in tasks(7) for lab in (S, X, A)]
    h2 = cf.analyse(_six_up(), runs=1, coverage=cov)["hypotheses"]["H2"]
    assert h2["condition"]["holds"] is False and h2["verdict"] == "rejected, condition not met"
    assert "not confirmed when questions are matched by their example patient" in h2["sentence"]


def test_h3_token_test_rejected_but_non_inferiority_fails():
    rows = []
    for i, t in enumerate(tasks(8)):        # adaptive fewer tokens on all; fixed right and adaptive wrong on 3
        rows += [row(S, t, tokens=200_000), row(X, t, correct=True, tokens=200_000 + i),
                 row(A, t, correct=i >= 3, tokens=50_000 + i)]
    h3 = cf.analyse(rows, runs=1)["hypotheses"]["H3"]
    assert h3["rejected"] and h3["non_inferior"] is False
    assert h3["verdict"] == "rejected, condition not met"
    assert h3["sentence"].startswith("fewer tokens; its correctness relative to the fixed workflow is not established")
    assert "list price" in h3["sentence"]


def test_h3_split_counts_the_tasks_with_fewer_tokens_first(tmp_path):
    # plan §14: every comparison carries its split, the tasks that went the claimed way first; H3 claims that the
    # adaptive graph uses fewer tokens than the fixed workflow, so its split is (fewer, more), as confirm.md labels it
    rows = []
    for i, t in enumerate(tasks(8)):        # adaptive fewer tokens on 6 tasks, more on 2
        rows += [row(S, t), row(X, t, correct=True, tokens=100_000),
                 row(A, t, correct=True, tokens=50_000 if i < 6 else 200_000)]
    h3 = cf.analyse(rows, runs=1)["hypotheses"]["H3"]
    assert tuple(h3["split"]) == (6, 2)
    b = _write(tmp_path / "dev-x", rows)
    assert cf.main([str(b)]) == 0
    assert tuple(json.loads((b / "confirm.json").read_text())["hypotheses"]["H3"]["split"]) == (6, 2)
    assert "| 8; split 6-2 (fewer-more) |" in (b / "confirm.md").read_text()


def test_h3_token_test_not_rejected_wording():
    rows = batch({t: (1, 1, 1) for t in tasks(3)})
    h3 = cf.analyse(rows, runs=1)["hypotheses"]["H3"]
    assert h3["verdict"] == "not testable"
    assert "token use could not be distinguished" in h3["sentence"] or "not testable" in h3["sentence"]
    rows = []
    for i, t in enumerate(tasks(8)):        # tokens up on 4 tasks, down on 4: not rejected
        rows += [row(S, t), row(X, t, correct=True, tokens=100_000), row(A, t, correct=True,
                                                                         tokens=50_000 if i % 2 else 200_000)]
    h3 = cf.analyse(rows, runs=1)["hypotheses"]["H3"]
    assert h3["verdict"] == "not rejected"
    assert h3["sentence"].startswith("token use could not be distinguished")
    assert "non-inferiority in correctness shown" in h3["sentence"]


# --- interim ------------------------------------------------------------------------------------------------

def test_interim_labels_every_line_never_says_supported_and_gives_no_non_inferiority_verdict():
    rows = _six_up() + batch({t: (0, 0, 0) for t in tasks(7)}, ri=1)
    res = cf.analyse(rows, interim=True)
    assert res["runs"] == 1
    h = res["hypotheses"]
    assert h["P"]["verdict"] == "rejected in the claimed direction"
    assert h["H3"]["non_inferior"] is None and h["H3"]["difference"]["estimate"] == 0
    assert h["H3"]["sentence"].endswith("the non-inferiority check is made on the confirmatory data")
    for name in ("P", "H1", "H2", "H3"):
        assert h[name]["sentence"].startswith("interim, run 1 of 3: ")
        assert h[name]["robust"] is None
    md = cf.markdown(res)
    assert "support" not in md.lower()
    with pytest.raises(ValueError):
        cf.analyse(rows, runs=2, interim=True)


# --- estimates ----------------------------------------------------------------------------------------------

def test_accuracy_differences_and_recall_estimates():
    rows = batch({"a": (1, 1, 1), "b": (0, 1, 1), "c": (0, 0, 1)}, recall=.5)
    sec = cf.analyse(rows, runs=1)["secondary"]
    acc = sec["accuracy"][A]
    assert acc["mean"] == 1 and acc["n_tasks"] == 3 and acc["solved"] == 3
    assert (acc["low"], acc["high"]) == pytest.approx(an.accuracy_interval([F(1)] * 3))
    d = sec["differences"]["adaptive vs single"]
    assert d["estimate"] == F(2, 3) and d["split"] == (2, 0) and d["table"] == (1, 2, 0, 0)
    assert sec["recall"]["systems"][S]["mean"] == F(1, 2)
    assert sec["recall"]["differences"]["fixed vs single"]["low"] is None     # all per-task differences equal


def test_clarification_is_the_per_task_mean_over_the_runs_of_h2():
    """Plan §6: the mean over underspecified tasks of the per-task mean; §5: unscorable questions in the same runs."""
    rec = {S: {"u1": (1.0, 0.0), "u2": (1.0, None)}, X: {"u1": (1.0, 1.0), "u2": (0.5, 0.5)},
           A: {"u1": (0.5, 1.0), "u2": (1.0, 1.0)}}
    rows = [row(lab, t, i, recall=r, must_ask=["k1", "k2"], recall_one_key=None if r is None else r / 2)
            for lab, by_task in rec.items() for t, rs in by_task.items() for i, r in enumerate(rs)]
    rows += [row(lab, "full", i) for lab in (S, X, A) for i in (0, 1)]          # fully specified: not in the measures
    cov = [{"label": cf.cell(r)[0], "task_id": r["task_id"], "run_index": r["run_index"], "n_unscorable": 1,
            "patient_recall": None if r["recall"] is None else 1 - r["recall"]} for r in rows
           if not (cf.cell(r)[0] == A and r["task_id"] == "u2")]                 # adaptive has none on u2
    sel = cf.select(rows, runs=2)
    out = cf.clarification(sel, {cf.cell(c): c for c in cov})
    s = out["systems"][S]
    assert out["rule"] == cf.CLARIFICATION_RULE and out["n_tasks"] == 2
    assert s["recall_any_key"] == {"mean": F(3, 4), "n_tasks": 2}       # (1/2 + 1) / 2; per run it would be 2/3
    assert s["recall_must_ask_key"] == {"mean": F(3, 8), "n_tasks": 2}
    assert s["patient_recall"] == {"mean": F(1, 2), "n_tasks": 1}       # u2 left out: adaptive has no record there
    assert (s["runs"], s["unscorable_questions"]) == (3, 3)             # not the run without a recall, nor "full"
    assert out["systems"][A]["unscorable_questions"] == 2               # the runs of H2 that have a record
    bare = cf.clarification(sel, None)["systems"][X]
    assert bare["patient_recall"] is None and bare["unscorable_questions"] is None and bare["runs"] == 4
    recall = cf.analyse(rows, runs=2, coverage=cov)["secondary"]["recall"]
    assert recall["systems"][S]["mean"] == F(3, 4) and recall["systems"][S]["unscorable_questions"] == 3
    assert recall["systems"][S]["must_ask_key"] == {"mean": F(3, 8), "n_tasks": 2}
    assert recall["rule"] == cf.CLARIFICATION_RULE


def test_the_unmatched_key_counts_are_taken_over_the_runs_of_h2_only():
    """Plan §14: the unmatched-key counts stand beside the key-matched recall, so they count the same runs: not a
    fully specified task's, not an underspecified task H2 leaves out, not a run without a recall."""
    rows = [row(lab, "u", recall=0.5, n_unmatched=1) for lab in (S, X, A)]                  # H2's task
    rows += [row(lab, "full", n_unmatched=2) for lab in (S, X, A)]                          # fully specified
    rows += [row(S, "gone", recall=0.5, n_unmatched=4), row(X, "gone", recall=0.5, n_unmatched=4),
             row(A, "gone", n_unmatched=4, must_ask=["k1"])]                               # adaptive has no recall
    rows += [row(lab, "u", 1, recall=0.5 if lab != S else None, n_unmatched=8, must_ask=["k1"]) for lab in (S, X, A)]
    sel = cf.select(rows, runs=2)
    clar = cf.clarification(sel, None)
    assert clar["n_tasks"] == 1
    # single: run 0 of "u" only (its run 1 has no recall); fixed and adaptive: both runs of "u"
    assert [clar["systems"][lab]["unmatched_questions"] for lab in (S, X, A)] == [1, 9, 9]
    assert [clar["systems"][lab]["runs_without_unmatched_count"] for lab in (S, X, A)] == [0, 0, 0]
    rec = cf.analyse(rows, runs=2)["secondary"]["recall"]["systems"]
    assert [rec[lab]["unmatched_questions"] for lab in (S, X, A)] == [1, 9, 9]
    no_count = [dict(r, n_unmatched=None) if r["task_id"] == "u" and r["run_index"] == 0 else r for r in rows]
    clar = cf.clarification(cf.select(no_count, runs=2), None)
    assert [clar["systems"][lab]["runs_without_unmatched_count"] for lab in (S, X, A)] == [1, 1, 1]


def test_tokens_medians_and_quartiles_per_run():
    rows = [row(S, "a", tokens=100), row(X, "a", tokens=200), row(A, "a", tokens=100),
            row(S, "a", 1, tokens=300), row(X, "a", 1, tokens=400), row(A, "a", 1, tokens=300)]
    tok = cf.analyse(rows, runs=2)["secondary"]["tokens"]["systems"][X]
    assert (tok["median"], tok["q1"], tok["q3"], tok["runs"]) == (300, 250, 350, 2)


# --- sensitivity --------------------------------------------------------------------------------------------

def test_s2_flips_correctness_from_coverage():
    rows = _six_up()
    cov = [{"label": lab, "task_id": t, "run_index": 0, "patient_recall_h2": 1.0,
            "s2a": lab == S and t in ("t00", "t01"), "s2b": lab == A and t == "t02"} for t in tasks(7) for lab in (S, X, A)]
    sens = cf.analyse(rows, runs=1, coverage=cov)["sensitivity"]
    assert sens["S2a"]["changed"] == {S: 2, X: 0, A: 0}
    assert sens["S2a"]["P"]["estimate"] == F(4, 7)
    assert sens["S2b"]["changed"] == {S: 0, X: 0, A: 1}
    assert sens["S2b"]["P"]["estimate"] == F(5, 7)
    assert sens["S2a+S2b"]["P"]["estimate"] == F(3, 7)


def test_missing_coverage_leaves_s2_not_computed():
    res = cf.analyse(_six_up(), runs=1)
    assert res["sensitivity"]["S2a"]["run"] is False
    assert res["sensitivity"]["S2a"]["reason"].startswith("not computed")
    p = res["hypotheses"]["P"]
    assert p["verdict"] == "supported" and p["robust_over"] == []
    assert p["robust"] is None and p["changed_by"] == []          # nothing was run: robustness not assessed
    assert "Robustness not assessed: no sensitivity analysis was run." in p["sentence"]
    md = cf.markdown(res)
    assert "P: Robustness not assessed" in md and "Robust: it holds" not in md
    assert "; robust: not assessed" in cf.summary_lines(res)[1]


def test_robust_names_the_analysis_that_changes_p():
    rows = _six_up()
    cov = [{"label": lab, "task_id": t, "run_index": 0, "patient_recall_h2": 1.0 if lab != S else 0.0,
            "s2a": False, "s2b": lab == A and t in tasks(6)} for t in tasks(7) for lab in (S, X, A)]
    p = cf.analyse(rows, runs=1, coverage=cov)["hypotheses"]["P"]
    assert p["verdict"] == "supported" and p["robust"] is False
    assert p["changed_by"] == ["S2b", "S2a+S2b"]
    assert "not shown when answers that were not asked for are discounted" in p["sentence"]


def test_s1_and_s3_from_other_batches_and_the_runs_they_change():
    rows = _six_up()
    s1 = [dict(r, correct=False, status="runs_but_wrong") if r["label"] == A and r["task_id"] == "t00" else r
          for r in rows]
    res = cf.analyse(rows, runs=1, s1_rows=s1, s3_rows=rows)
    assert res["sensitivity"]["S1"]["changed"] == {S: 0, X: 0, A: 1}
    assert res["sensitivity"]["S1"]["changed_runs"] == [[A, "t00", 0]]
    assert res["sensitivity"]["S1"]["P"]["estimate"] == F(5, 7)
    assert res["sensitivity"]["S3"]["changed"] == {S: 0, X: 0, A: 0}
    assert res["sensitivity"]["S4"]["run"] is False


# --- files and the command line -----------------------------------------------------------------------------

def _write(folder, rows, coverage=None, attempts=None):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    if coverage is not None:
        (folder / "coverage.jsonl").write_text("".join(json.dumps(r) + "\n" for r in coverage))
    if attempts is not None:
        (folder / "attempts.jsonl").write_text("".join(json.dumps(r) + "\n" for r in attempts))
    return folder


def test_cli_writes_json_and_markdown(tmp_path, capsys):
    b = _write(tmp_path / "dev-x", _six_up())
    assert cf.main([str(b)]) == 0
    data = json.loads((b / "confirm.json").read_text())
    assert data["hypotheses"]["P"]["p"] == pytest.approx(2 / 64) and data["hypotheses"]["P"]["p_exact"] == "1/32"
    md = (b / "confirm.md").read_text()
    for name in ("| P |", "| H1 |", "| H2 |", "| H3 |", "## Secondary comparisons", "## Sensitivity analyses"):
        assert name in md
    assert "t00" in md                                            # a dev batch lists its tasks
    out = capsys.readouterr().out
    assert "P: supported" in out


def test_cli_interim_writes_its_own_files_and_reads_run_zero_only(tmp_path):
    b = _write(tmp_path / "dev-x", _six_up() + batch({t: (0, 0, 0) for t in tasks(7)}, ri=1))
    assert cf.main([str(b), "--interim", "--out", str(tmp_path / "o")]) == 0
    data = json.loads((tmp_path / "o" / "confirm_interim.json").read_text())
    assert data["runs"] == 1 and data["interim"] is True
    assert not (tmp_path / "o" / "confirm.json").exists()


def test_cli_heldout_batch_shows_counts_only(tmp_path, capsys):
    rows = [dict(r, task_set="heldout") for r in _six_up(prefix="secret")]
    rows = [r for r in rows if not (r["label"] == S and r["task_id"] == "secret06")]
    b = _write(tmp_path / "heldout", rows, attempts=[
        {"label": S, "task_id": "secret06", "run_index": 0, "attempt": 1, "class": "infra"}])
    assert cf.main([str(b), "--out", str(tmp_path / "o"), "--demo-preview"]) == 3     # not locked yet
    refusal = capsys.readouterr()
    assert "python -m clinforma.eval.lock" in refusal.err and "--interim" in refusal.err and "secret" not in refusal.err
    assert not (tmp_path / "o").exists()
    _lock(b, 1)
    assert cf.main([str(b), "--out", str(tmp_path / "o"), "--demo-preview"]) == 0
    text = capsys.readouterr().out + (tmp_path / "o" / "confirm.md").read_text() + \
        (tmp_path / "o" / "confirm.json").read_text()
    assert "secret" not in text                                   # no task id anywhere
    data = json.loads((tmp_path / "o" / "confirm.json").read_text())
    assert data["n_dropped"] == 1 and "dropped" not in data
    assert data["sensitivity"]["S4"]["run"] is True               # the unresolved cell is put back in S4
    assert data["runs"] == 1 and data["lock"] == {"locked_at": "2026-12-10T00:00:00-05:00", "condition": "settled", "R": 1}


def test_list_on_a_heldout_batch_writes_files_for_howie_s_eyes(tmp_path, capsys):
    """--list writes the task lists of a held-out batch into the files, never to stdout; such a file says in its
    first line that it is for Howie's eyes only (and, in confirm.json, in its first key)."""
    from clinforma.eval.rows import FOR_HOWIE, FOR_HOWIE_KEY
    rows = [dict(r, task_set="heldout") for r in _six_up(prefix="secret")]
    b = _write(tmp_path / "heldout", rows)
    _lock(b, 1)
    assert cf.main([str(b), "--demo-preview"]) == 0
    aggregate = (b / "confirm.md").read_text()
    assert "secret" not in aggregate + capsys.readouterr().out and FOR_HOWIE not in aggregate
    assert cf.main([str(b), "--demo-preview", "--list"]) == 0
    assert "secret" not in capsys.readouterr().out
    md = (b / "confirm.md").read_text()
    assert md.splitlines()[:3] == [FOR_HOWIE, "", fulldata.PREVIEW_STAMP] and "secret00" in md
    data = json.loads((b / "confirm.json").read_text())
    assert list(data)[:2] == [FOR_HOWIE_KEY, "preview"] and data[FOR_HOWIE_KEY] == FOR_HOWIE and "tasks" in data
    dev = _write(tmp_path / "dev-x", _six_up())                   # a development batch: nothing to mark
    assert cf.main([str(dev), "--list"]) == 0 and FOR_HOWIE not in (dev / "confirm.md").read_text()


def _lock(folder, r, condition="settled"):
    """lock.json as ``python -m clinforma.eval.lock`` writes it (the fields that confirm reads)."""
    (folder / "lock.json").write_text(json.dumps({"locked_at": "2026-12-10T00:00:00-05:00", "condition": condition,
                                                  "R": r}))


def test_a_locked_batch_is_analysed_with_the_r_of_the_lock(tmp_path, capsys):
    rows = _six_up() + [dict(r, run_index=1) for r in _six_up()]
    b = _write(tmp_path / "dev-x", rows)
    assert cf.main([str(b)]) == 0 and json.loads((b / "confirm.json").read_text())["runs"] == 2     # no lock: rows
    _lock(b, 1, "deadline")
    assert cf.main([str(b)]) == 0
    data = json.loads((b / "confirm.json").read_text())
    assert data["runs"] == 1 and "R of the lock" in data["runs_rule"] and "2026-12-10" in data["runs_rule"]
    assert "R of the lock" in (b / "confirm.md").read_text()
    capsys.readouterr()
    assert cf.main([str(b), "--runs", "2"]) == 3                  # cells at or above R are not used (plan §2)
    assert "goes beyond R = 1" in capsys.readouterr().err
    assert cf.main([str(b), "--runs", "1"]) == 0                  # R itself, given: the lock's rule all the same
    assert "R of the lock" in json.loads((b / "confirm.json").read_text())["runs_rule"]
    _lock(b, 2)
    assert cf.main([str(b)]) == 0
    before = (b / "confirm.json").read_bytes()
    capsys.readouterr()
    for out in ((), ("--out", str(tmp_path / "o"))):              # fewer run indices than R: not the analysis
        assert cf.main([str(b), "--runs", "1", *out]) == 3
        err = capsys.readouterr().err
        assert "--runs 1 is not R = 2 of the lock" in err and "--interim" in err
    assert (b / "confirm.json").read_bytes() == before and not (tmp_path / "o").exists()
    assert cf.main([str(b), "--interim"]) == 0                    # an interim reads run 0, lock or no lock
    (b / "lock.json").write_text("{}")
    assert cf.main([str(b)]) == 3 and "gives no R" in capsys.readouterr().err


def test_unscored_cells_name_the_command_that_scores_them_until_the_lock(tmp_path):
    rows = [r for r in _six_up() if not (r["label"] == S and r["task_id"] == "t06")]
    b = _write(tmp_path / "dev-x", rows, attempts=[{"label": S, "task_id": "t06", "run_index": 0, "attempt": 1,
                                                     "class": "unscored"}])
    assert cf.main([str(b)]) == 0
    md = (b / "confirm.md").read_text()
    command = f"python experiments/evaluate.py --score-unscored {b}"
    assert f"1 cells ended unscored and have no row: score them from their saved state: {command}." in md
    assert json.loads((b / "confirm.json").read_text())["score_unscored"] == command
    copy = _write(tmp_path / "dev-x-full", rows, attempts=[{"label": S, "task_id": "t06", "run_index": 0,
                                                            "attempt": 1, "class": "unscored"}])
    (copy / "fullscore.json").write_text("{}")                   # a copy: the runner's folder is where they are scored
    assert cf.main([str(copy)]) == 0
    assert "--score-unscored results/eval/<the batch the runner wrote>" in (copy / "confirm.md").read_text()
    _lock(b, 1, "deadline")                                       # nothing is scored after the lock
    assert cf.main([str(b)]) == 0
    md = (b / "confirm.md").read_text()
    assert "--score-unscored" not in md and "locked before they were scored, so they count as unresolved" in md
    assert "score_unscored" not in json.loads((b / "confirm.json").read_text())


def test_the_lock_note_in_the_attempt_log_is_no_attempt(tmp_path):
    rows = [r for r in _six_up() if not (r["label"] == S and r["task_id"] == "t06")]
    attempts = [{"label": S, "task_id": "t06", "run_index": 0, "attempt": 1, "class": "crash_system", "session": "s1",
                 "started": "2026-12-06T10:00:00"}]
    note = {"kind": "lock", "at": "2026-12-10T00:00:00-05:00", "condition": "settled", "R": 1}
    one = cf.read_batch(_write(tmp_path / "a", rows, attempts=attempts))
    two = cf.read_batch(_write(tmp_path / "b", rows, attempts=attempts + [note]))
    assert (two.crashed, two.unresolved, two.unscored, two.sessions) == (one.crashed, one.unresolved, one.unscored,
                                                                         one.sessions)
    assert one.crashed == {(S, "t06", 0)} and not one.unresolved and len(two.sessions) == 1
    # the functions that count crashed cells and attempts skip a note themselves, whatever cell or class it names
    named = [dict(note, label=S, task_id="t06", run_index=0), dict(note, label=X, task_id="t06", run_index=0,
                                                                     **{"class": "crash_system"})]
    assert cf.attempt_cells(attempts + named, rows) == ({(S, "t06", 0)}, set(), set())
    assert [s["attempts"] for s in cf.attempt_sessions(attempts + named + [note])] == [1]


def test_an_attempt_that_ended_after_the_lock_and_its_row_are_not_read(tmp_path):
    """A lock made after Dec 12, 23:59 is recorded then; a rerun that ended later is outside the confirmatory data
    (lock.after_lock), with its row: its cell had a rerun outstanding at the lock, so it is unresolved (plan §9)."""
    rows = [r for r in _six_up() if not (r["label"] == S and r["task_id"] == "t06")]
    late_row = dict(next(r for r in _six_up() if r["label"] == S and r["task_id"] == "t06"), attempt=2)
    attempts = [{"label": S, "task_id": "t06", "run_index": 0, "attempt": 1, "class": "infra",
                 "started": "2026-12-06T10:00:00-05:00", "seconds": 5.0},
                {"label": S, "task_id": "t06", "run_index": 0, "attempt": 2, "class": "complete",
                 "started": "2026-12-12T23:50:00-05:00", "seconds": 1200.0}]
    b = _write(tmp_path / "dev-x", rows + [late_row], attempts=attempts)
    assert (S, "t06", 0) in {cf.cell(r) for r in cf.read_batch(b).rows}       # no lock: every row
    (b / "lock.json").write_text(json.dumps({"locked_at": "2026-12-12T23:59:00-05:00", "condition": "deadline",
                                             "R": 1}))
    inputs = cf.read_batch(b)
    assert (S, "t06", 0) not in {cf.cell(r) for r in inputs.rows} and inputs.unresolved == {(S, "t06", 0)}
    assert [s["attempts"] for s in inputs.sessions] == [1]


def test_a_cut_short_line_of_the_attempt_log_is_passed_over_and_counted(tmp_path):
    """A killed runner can cut the last line of attempts.jsonl short: it is passed over, as the batch runner passes it
    over (``lock.read_log``), and the files say how many lines were."""
    rows = [r for r in _six_up() if not (r["label"] == S and r["task_id"] == "t06")]
    attempts = [{"label": S, "task_id": "t06", "run_index": 0, "attempt": 1, "class": "crash_system"}]
    b = _write(tmp_path / "dev-x", rows, attempts=attempts)
    with open(b / "attempts.jsonl", "a") as f:
        f.write('{"label": "' + S + '", "task_id": "t0')
    inputs = cf.read_batch(b)
    assert inputs.crashed == {(S, "t06", 0)} and inputs.attempt_lines_skipped == 1
    assert cf.main([str(b)]) == 0
    assert json.loads((b / "confirm.json").read_text())["attempt_log_lines_skipped"] == 1
    assert "1 line of attempts.jsonl is not a JSON object" in (b / "confirm.md").read_text()
    whole = _write(tmp_path / "dev-y", rows, attempts=attempts)
    assert cf.main([str(whole)]) == 0
    assert json.loads((whole / "confirm.json").read_text())["attempt_log_lines_skipped"] == 0
    assert "attempts.jsonl is not a JSON object" not in (whole / "confirm.md").read_text()


def test_cli_reads_unresolved_cells_from_the_command_line(tmp_path):
    rows = [r for r in _six_up() if not (r["label"] == S and r["task_id"] == "t06")]
    b = _write(tmp_path / "dev-x", rows)
    assert cf.main([str(b), "--unresolved", f"{S}:t06:0", "--out", str(tmp_path / "o")]) == 0
    data = json.loads((tmp_path / "o" / "confirm.json").read_text())
    assert data["sensitivity"]["S4"]["run"] is True and data["n_dropped"] == 1


def test_attempt_sessions_give_counts_per_invocation_only():
    attempts = [{"label": S, "task_id": "a", "run_index": 0, "class": "complete", "session": "s1",
                 "started": "2026-12-06T10:00:00"},
                {"label": X, "task_id": "a", "run_index": 0, "class": "infra", "session": "s1",
                 "started": "2026-12-06T11:00:00"},
                {"label": X, "task_id": "a", "run_index": 0, "class": "complete", "session": "s2",
                 "started": "2026-12-07T08:00:00"}]
    got = cf.attempt_sessions(attempts)
    assert [(s["session"], s["first"], s["last"], s["attempts"], s["classes"]) for s in got] == [
        ("s1", "2026-12-06T10:00:00", "2026-12-06T11:00:00", 2, {"complete": 1, "infra": 1}),
        ("s2", "2026-12-07T08:00:00", "2026-12-07T08:00:00", 1, {"complete": 1})]
    assert "task" not in json.dumps(got)


def test_r_below_three_shows_run_zero_beside_and_the_attempt_log(tmp_path):
    rows = _six_up() + [dict(r, run_index=1) for r in _six_up()]
    attempts = [{"label": S, "task_id": "t00", "run_index": 0, "class": "complete", "session": "s1",
                 "started": "2026-12-06T10:00:00"}]
    b = _write(tmp_path / "dev-x", rows, attempts=attempts)
    assert cf.main([str(b)]) == 0
    data = json.loads((b / "confirm.json").read_text())
    assert data["runs"] == 2 and data["run0"]["P"]["k"] == 6
    md = (b / "confirm.md").read_text()
    assert "### Run 0 alone" in md and "2026-12-06T10:00:00" in md
    # plan §14: run 0 alone is not the confirmatory data; it gets the interim words and no non-inferiority verdict
    assert data["hypotheses"]["P"]["verdict"] == "supported"                 # R = 2: the confirmatory analysis
    assert data["run0"]["P"]["verdict"] == "rejected in the claimed direction"
    assert data["run0"]["H3"]["non_inferior"] is None and data["run0"]["H3"]["verdict"] != "supported"
    assert all(data["run0"][m]["sentence"].startswith(cf.INTERIM) for m in cf.MEMBERS)
    run0 = md.split("### Run 0 alone", 1)[1].split("\n### ", 1)[0]
    assert "not confirmatory" in run0 and "Verdict (interim, run 1 of 3)" in run0
    assert "supported" not in run0


def test_s3_gives_every_table_on_the_corrected_references(tmp_path):
    rows = _six_up()
    corrected = [dict(r, correct=True, status="correct") if r["label"] == S and r["task_id"] == "t00" else r
                 for r in rows]
    b, s3 = _write(tmp_path / "dev-x", rows), _write(tmp_path / "dev-x-s3", corrected)
    assert cf.main([str(b), "--s3", str(s3)]) == 0
    data = json.loads((b / "confirm.json").read_text())
    tables = data["sensitivity"]["S3"]["tables"]
    assert tables["hypotheses"]["P"]["k"] == 5 and tables["secondary"]["accuracy"][S]["mean"] == pytest.approx(2 / 7)
    assert data["hypotheses"]["P"]["k"] == 6                     # the verdicts stay on the frozen references
    assert "### S3: the tables on the corrected references" in (b / "confirm.md").read_text()


def _coverage(recall_single, s2a=()):
    return [{"label": lab, "task_id": t, "run_index": 0, "patient_recall_h2": 1.0 if lab != S else recall_single,
             "patient_recall": 1.0 if lab != S else recall_single, "s2a": (lab, t) in s2a, "s2b": False}
            for t in tasks(7) for lab in (S, X, A)]


def test_s3_takes_the_recall_measures_and_s2_flags_over_from_the_frozen_batch(tmp_path):
    rows = _six_up()
    b = _write(tmp_path / "dev-x", rows, coverage=_coverage(.5))
    s3 = _write(tmp_path / "dev-x-s3", rows)                     # the corrected copy has no coverage.jsonl
    assert cf.main([str(b), "--s3", str(s3)]) == 0
    data = json.loads((b / "confirm.json").read_text())
    s3_h2 = data["sensitivity"]["S3"]["tables"]["hypotheses"]["H2"]
    assert s3_h2["condition"]["computed"] is True and s3_h2["condition"]["holds"] is True
    assert s3_h2["condition"] == data["hypotheses"]["H2"]["condition"]
    for lab in (S, X, A):
        assert data["sensitivity"]["S3"]["tables"]["secondary"]["recall"]["systems"][lab]["patient_grounded"] == \
            data["secondary"]["recall"]["systems"][lab]["patient_grounded"]
    assert data["sensitivity"]["S3"]["coverage"] == "the frozen batch's"


def test_s3_does_not_use_coverage_computed_on_the_corrected_references(tmp_path):
    rows = _six_up()
    b = _write(tmp_path / "dev-x", rows, coverage=_coverage(.5))
    s3 = _write(tmp_path / "dev-x-s3", rows, coverage=_coverage(1.0))    # would fail the H2 condition
    assert cf.main([str(b), "--s3", str(s3)]) == 0
    data = json.loads((b / "confirm.json").read_text())
    assert data["sensitivity"]["S3"]["tables"]["hypotheses"]["H2"]["condition"]["holds"] is True
    assert data["sensitivity"]["S3"]["coverage"] == "the frozen batch's; the S3 batch's own coverage.jsonl is not used"


def test_s3_without_any_coverage_leaves_the_h2_condition_not_computed(tmp_path):
    rows = _six_up()
    b, s3 = _write(tmp_path / "dev-x", rows), _write(tmp_path / "dev-x-s3", rows, coverage=_coverage(.5))
    assert cf.main([str(b), "--s3", str(s3)]) == 0
    data = json.loads((b / "confirm.json").read_text())
    assert data["sensitivity"]["S3"]["tables"]["hypotheses"]["H2"]["condition"]["computed"] is False


def test_cli_refuses_bad_cells_and_interim_with_more_runs(tmp_path):
    b = _write(tmp_path / "dev-x", _six_up())
    for argv in ([str(b), "--unresolved", "single:t06"], [str(b), "--unresolved", "single:t06:x"],
                 [str(b), "--interim", "--runs", "2"]):
        with pytest.raises(SystemExit) as e:
            cf.main(argv)
        assert e.value.code == 2


def test_an_underspecified_task_where_a_system_has_no_recall_leaves_h2_and_is_listed():
    rows = _six_up()
    rows = [r for r in rows if not (r["label"] == A and r["task_id"] == "t06")]
    res = cf.analyse(rows, runs=1, crashed=[(A, "t06", 0)])      # a crash has no recall
    assert res["hypotheses"]["H2"]["left_out"] == ["t06"] and res["hypotheses"]["H2"]["n_tasks"] == 6
    assert res["hypotheses"]["P"]["n_tasks"] == 7                 # it stays in P, as an incorrect run
    assert "H2 leaves out (a system has no recall on them): t06" in cf.markdown(res)


# --- demo preview or full data (fulldata.check) --------------------------------------------------------------

def _full(rows):
    """Rows as ``fullscore apply`` writes them: every row has ``full_equal``."""
    return [dict(r, full_equal=r["correct"], demo_status=r["status"], demo_correct=r["correct"]) for r in rows]


def test_s2_flags_of_a_full_data_folder_come_from_coverage_computed_on_its_rows(tmp_path):
    """fullscore apply copies coverage.jsonl from the preview folder: S2a and S2b there read demo-based statuses."""
    rows = _full(_six_up())
    copied = _coverage(1.0, s2a={(S, "t00")})                     # records without s2a_data, as before the field
    b = _write(tmp_path / "dev-x-full", rows, coverage=copied)
    (b / fulldata.PROVENANCE).write_text(json.dumps({"scores": {"dataset": fulldata.FULL_BUILD}}))
    assert cf.main([str(b)]) == 0
    sens = json.loads((b / "confirm.json").read_text())["sensitivity"]
    assert sens["S2a"]["run"] is False and sens["S2b"]["run"] is False and sens["S2a+S2b"]["run"] is False
    assert f"python -m clinforma.eval.coverage {b}" in sens["S2a"]["reason"] and "demo-based" in sens["S2a"]["reason"]
    data = json.loads((b / "confirm.json").read_text())
    assert data["hypotheses"]["H2"]["computed"] is True           # the recall measures do not read the status
    for marker, run in (("demo", False), ("full", True), ("full_s1", True)):
        _write(b, rows, coverage=[dict(c, s2a_data=marker) for c in copied])
        assert cf.main([str(b)]) == 0
        assert json.loads((b / "confirm.json").read_text())["sensitivity"]["S2a"]["run"] is run
    preview = _write(tmp_path / "dev-x-r", _six_up(), coverage=copied)      # a preview: its records fit its rows
    assert cf.main([str(preview)]) == 0
    assert json.loads((preview / "confirm.json").read_text())["sensitivity"]["S2a"]["run"] is True


def test_a_development_batch_is_a_preview_and_says_so_first_everywhere(tmp_path, capsys):
    b = _write(tmp_path / "dev-x", _six_up())
    assert cf.main([str(b)]) == 0
    out = capsys.readouterr().out
    assert out.startswith(fulldata.PREVIEW_STAMP)
    assert (b / "confirm.md").read_text().startswith(fulldata.PREVIEW_STAMP)
    data = json.loads((b / "confirm.json").read_text())
    assert list(data)[0] == "preview" and data["preview"] == fulldata.PREVIEW_STAMP
    assert data["hypotheses"]["P"]["p_exact"] == "1/32"          # the analysis itself is the same


def test_a_folder_scored_on_the_full_data_carries_no_stamp(tmp_path, capsys):
    b = _write(tmp_path / "dev-x-full", _full(_six_up()))
    (b / fulldata.PROVENANCE).write_text(json.dumps({"scores": {"dataset": fulldata.FULL_BUILD}}))
    assert cf.main([str(b)]) == 0
    out = capsys.readouterr().out
    assert fulldata.PREVIEW_STAMP not in out + (b / "confirm.md").read_text()
    assert "preview" not in json.loads((b / "confirm.json").read_text())


def test_a_heldout_batch_without_full_data_scores_is_refused_unless_previewed(tmp_path, capsys):
    rows = [dict(r, task_set="heldout") for r in _six_up(prefix="secret")]
    b = _write(tmp_path / "heldout", rows)
    assert cf.main([str(b), "--interim"]) == 3
    printed = capsys.readouterr()
    assert "fullscore export" in printed.err and "--demo-preview" in printed.err and "secret" not in printed.err
    assert not (b / "confirm_interim.json").exists() and not (b / "confirm_interim.md").exists()
    assert cf.main([str(b), "--interim", "--demo-preview"]) == 0
    assert capsys.readouterr().out.startswith(fulldata.PREVIEW_STAMP)
    assert (b / "confirm_interim.md").read_text().startswith(fulldata.PREVIEW_STAMP)


def test_an_s1_or_s3_batch_on_the_demo_data_makes_the_analysis_a_preview(tmp_path, capsys):
    b = _write(tmp_path / "dev-x-full", _full(_six_up()))
    (b / fulldata.PROVENANCE).write_text(json.dumps({"scores": {"dataset": fulldata.FULL_BUILD}}))
    s1 = _write(tmp_path / "dev-x-s1", _six_up())                 # rescored on the demo data, not applied
    assert cf.main([str(b), "--s1", str(s1)]) == 0
    assert capsys.readouterr().out.startswith(fulldata.PREVIEW_STAMP)
    held = _write(tmp_path / "heldout-s1", [dict(r, task_set="heldout") for r in _six_up()])
    assert cf.main([str(b), "--s1", str(held), "--interim"]) == 3   # a held-out S1 batch without full data
