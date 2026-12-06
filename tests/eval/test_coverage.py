import json
import shutil
from datetime import datetime

import pytest
import yaml

from clinforma.agents.questions import NO_PREFERENCE
from clinforma.eval import coverage, fulldata
from clinforma.eval.check_task import load_task
from clinforma.eval.scorer import Span
from clinforma.paths import REPO_ROOT

DEV = REPO_ROOT / "eval" / "tasks" / "dev"
HF = DEV / "hf_readmission_30d"          # must-ask: codes.heart_failure (non-default), outcome.boundary (default),
MUST = ["codes.heart_failure", "outcome.boundary", "outcome.censoring"]   # outcome.censoring (non-default)


def _events(task_folder, subject_id):
    """A hidden patient's events, in the shape of a question's example patient."""
    task = load_task(task_folder)
    p = next(p for p in task.timelines.patients if p.subject_id == subject_id)
    return [{"time": e.time, "code": e.code, "value": e.value} for e in p.events]


DAY30 = _events(HF, 9000101)        # readmitted exactly 30 days after discharge: only outcome.boundary changes it
DIES = _events(HF, 9000107)         # dies 20 days after discharge: only outcome.censoring changes it
NOBODY = [{"time": "2080-01-01 00:00", "code": "MEDS_BIRTH", "value": None}]   # no admission: no row from any config
UNKNOWN = [{"time": "2150-01-01 00:00", "code": "NOT//A//CODE", "value": None}]


def _note(key, folder=HF):
    return load_task(folder).hidden_spec.fields[key].note


def _q(key, events, answer=None):
    return {"draft": {"key": key, "question": "?", "alternatives": ["a", "b"], "patient": {"note": "n", "events": events},
                      "outcomes": []}, "asked_by": "x", "answer": answer if answer is not None else NO_PREFERENCE}


def _row(system="fixed", status="correct", run_id="r1", task_id=HF.name, **kw):
    return {"task_id": task_id, "system": system, "run_id": run_id, "run_index": 0, "status": status,
            "task_set": "dev", **kw}


def _state(questions, final_config=None, system="fixed"):
    return {"system": system, "questions": questions, "final_config": final_config}


@pytest.fixture
def hf():
    return coverage.task_coverage(HF)


@pytest.fixture
def tasks(tmp_path):
    """A copy of the dev task set (with its tasks.yaml) that a test may change."""
    root = tmp_path / "tasks"
    shutil.copytree(DEV, root)
    return root


@pytest.mark.demo_data
def test_a_question_covers_the_decisions_whose_alternative_changes_its_patient(hf):
    assert hf.must == MUST and hf.left_out == {}
    day30 = coverage.patient_coverage(hf, DAY30)
    assert day30.built and day30.ran and day30.has_row and not day30.unscorable
    assert day30.covers == {"outcome.boundary"}
    assert coverage.patient_coverage(hf, DIES).covers == {"outcome.censoring"}


@pytest.mark.demo_data
def test_every_hidden_patient_covers_the_decisions_it_shows(hf):
    task = hf.task
    for p in task.timelines.patients:
        events = [{"time": e.time, "code": e.code, "value": e.value} for e in p.events]
        assert coverage.patient_coverage(hf, events).covers == hf.shows.get(p.subject_id, set()), p.subject_id
    assert 9000101 in hf.shows and "outcome.boundary" in hf.shows[9000101]
    # demo patients show decisions too (the boundary and the censoring change demo rows)
    assert any(sid >= 10_000_000 for sid in hf.shows)


@pytest.mark.demo_data
def test_a_patient_without_a_row_is_unscorable_and_one_that_cannot_be_built_covers_nothing(hf):
    nobody = coverage.patient_coverage(hf, NOBODY)
    assert nobody.built and nobody.ran and not nobody.has_row and nobody.unscorable and nobody.covers == set()
    bad = coverage.patient_coverage(hf, UNKNOWN)
    assert not bad.built and not bad.ran and bad.unscorable and bad.covers == set()
    empty = coverage.patient_coverage(hf, [])
    assert not empty.built and empty.covers == set()


@pytest.mark.demo_data
def test_patient_recall_counts_the_decisions_covered_by_any_question(hf):
    rec = coverage.run_coverage(_row(), hf, _state([_q("outcome.boundary", DAY30, _note("outcome.boundary")),
                                                    _q("cohort.sampling", DIES)]))
    assert rec["covered"] == ["outcome.boundary", "outcome.censoring"]
    assert rec["patient_recall"] == pytest.approx(2 / 3) and rec["patient_recall_h2"] == pytest.approx(2 / 3)
    assert rec["n_questions"] == 2 and rec["n_unscorable"] == 0 and rec["n_filed_not_covering"] == 0
    assert rec["received"] == ["outcome.boundary"]
    for k in ("label", "system", "task_id", "run_index", "run_id", "lost", "won", "s2a", "s2b"):
        assert k in rec


@pytest.mark.demo_data
def test_a_question_filed_under_a_decision_whose_patient_does_not_cover_it(hf):
    # filed under the boundary, but its patient only shows the censoring decision
    rec = coverage.run_coverage(_row(), hf, _state([_q("outcome.boundary", DIES, _note("outcome.boundary"))]))
    assert rec["covered"] == ["outcome.censoring"] and rec["n_filed_not_covering"] == 1
    # an unscorable question is not counted there: its patient has no row
    rec = coverage.run_coverage(_row(), hf, _state([_q("outcome.boundary", NOBODY, _note("outcome.boundary"))]))
    assert rec["n_filed_not_covering"] == 0 and rec["n_unscorable"] == 1


@pytest.mark.demo_data
def test_unscorable_questions_count_for_the_single_agent_only_in_the_h2_variant(hf):
    qs = [_q("outcome.boundary", NOBODY, _note("outcome.boundary")), _q("outcome.window", NOBODY),
          _q("codes.heart_failure", UNKNOWN, _note("codes.heart_failure"))]
    single = coverage.run_coverage(_row(system="single"), hf, _state(qs, system="single"))
    fixed = coverage.run_coverage(_row(system="fixed"), hf, _state(qs))
    for rec in (single, fixed):
        assert rec["covered"] == [] and rec["patient_recall"] == 0 and rec["n_unscorable"] == 3
        assert rec["n_unbuilt"] == 1
    # the single agent's unscorable questions cover the decisions their keys carry (outcome.window carries none)
    assert single["covered_h2"] == ["codes.heart_failure", "outcome.boundary"]
    assert single["patient_recall_h2"] == pytest.approx(2 / 3)
    assert fixed["covered_h2"] == [] and fixed["patient_recall_h2"] == 0
    # an ablation label of the single agent follows the system's rule
    abl = coverage.run_coverage(_row(system="single", label="single-x"), hf, _state(qs, system="single"))
    assert abl["label"] == "single-x" and abl["patient_recall_h2"] == pytest.approx(2 / 3)
    # the single agent's ablation system `single-aligned` is a single agent too
    aligned = coverage.run_coverage(_row(system="single-aligned"), hf, _state(qs, system="single-aligned"))
    assert aligned["covered_h2"] == single["covered_h2"] and aligned["label"] == "single-aligned"


@pytest.mark.demo_data
def test_received_is_read_from_the_logged_answers(tasks):
    spec_file = tasks / HF.name / "hidden_spec.yaml"
    spec = yaml.safe_load(spec_file.read_text())
    # the boundary's sentence also filed under another key, as authors are asked to do
    spec["fields"]["outcome.window"]["note"] += " " + spec["fields"]["outcome.boundary"]["note"]
    spec_file.write_text(yaml.safe_dump(spec, sort_keys=False))
    tc = coverage.task_coverage(tasks / HF.name)
    window_answer = spec["fields"]["outcome.window"]["note"]
    rec = coverage.run_coverage(_row(), tc, _state([_q("outcome.window", DAY30, window_answer)]))
    assert rec["received"] == ["outcome.boundary"] and rec["covered"] == ["outcome.boundary"] and rec["lost"] == []
    assert rec["questions"][0]["carries"] == ["outcome.boundary"]
    # the answer decides, not the key: a withheld answer (no-answers ablation) delivers nothing
    rec = coverage.run_coverage(_row(), tc, _state([_q("outcome.boundary", DAY30, NO_PREFERENCE)]))
    assert rec["received"] == [] and rec["lost"] == ["outcome.boundary"]
    # case and spacing do not matter, as in eval/decisions.py
    shouted = "  " + spec["fields"]["outcome.censoring"]["note"].upper()
    rec = coverage.run_coverage(_row(), tc, _state([_q("outcome.censoring", DIES, shouted)]))
    assert rec["received"] == ["outcome.censoring"]


@pytest.mark.demo_data
def test_lost_and_s2a(hf):
    alt = {k: (HF / "alternatives" / f"{k}.yaml").read_text() for k in MUST}
    asked_lost = [_q("outcome.day30", DAY30)]                  # an unmatched key: "No preference", boundary covered
    # wrong only where the boundary decides: every differing patient shows the lost decision
    rec = coverage.run_coverage(_row(status="runs_but_wrong"), hf, _state(asked_lost, alt["outcome.boundary"]))
    assert rec["lost"] == ["outcome.boundary"] and rec["s2a"] is True
    assert rec["n_patients_differing"] > 0 and rec["n_patients_differing"] == rec["n_patients_explained"]
    # wrong on the censoring, which was not lost
    rec = coverage.run_coverage(_row(status="runs_but_wrong"), hf, _state(asked_lost, alt["outcome.censoring"]))
    assert rec["lost"] == ["outcome.boundary"] and rec["s2a"] is False
    assert rec["n_patients_explained"] < rec["n_patients_differing"]
    # nothing lost: the answer came
    got = [_q("outcome.boundary", DAY30, _note("outcome.boundary"))]
    rec = coverage.run_coverage(_row(status="runs_but_wrong"), hf, _state(got, alt["outcome.boundary"]))
    assert rec["lost"] == [] and rec["s2a"] is False
    # a correct run is never s2a, and a failed run has no rows to explain
    rec = coverage.run_coverage(_row(status="correct"), hf, _state(asked_lost, hf.task.reference_yaml))
    assert rec["lost"] == ["outcome.boundary"] and rec["s2a"] is False
    rec = coverage.run_coverage(_row(status="failed"), hf, _state(asked_lost, None))
    assert rec["s2a"] is False


def test_the_full_data_condition_of_s2a_reads_the_variant_s_fields():
    lost = ["outcome.boundary"]
    assert coverage.full_data_condition({"full_equal": True}, lost) == "equal"
    row = {"full_equal": False, "full_equal_alternatives": ["outcome.censoring", "outcome.boundary"]}
    assert coverage.full_data_condition(row, lost) == "alternative"
    assert coverage.full_data_condition(row, ["codes.heart_failure"]) == "differs"      # not a lost decision
    assert coverage.full_data_condition({"full_equal": False, "full_equal_alternatives": []}, lost) == "differs"
    assert coverage.full_data_condition({"full_equal": False, "full_equal_alternatives": None}, lost) == "not_computed"
    assert coverage.full_data_condition({"full_equal": False}, lost) == "not_computed"
    assert coverage.full_data_condition({"full_equal": None}, lost) == "not_computed"
    s1 = {"full_equal": True, "full_equal_s1": False, "full_equal_alternatives": [],
          "full_equal_alternatives_s1": ["outcome.boundary"]}
    assert coverage.full_data_condition(s1, lost) == "equal"
    assert coverage.full_data_condition(s1, lost, "_s1") == "alternative"
    assert coverage.full_data_condition(dict(s1, full_equal_alternatives_s1=None), lost, "_s1") == "not_computed"


@pytest.mark.demo_data
def test_s2a_on_the_full_data_needs_the_whole_row_set_of_one_lost_alternative(hf):
    alt = {k: (HF / "alternatives" / f"{k}.yaml").read_text() for k in MUST}
    asked_lost = [_q("outcome.day30", DAY30)]                  # boundary covered, its sentence not received
    wrong = _row(status="runs_but_wrong", full_equal=False)

    def rec(row, config, full=""):
        return coverage.run_coverage(row, hf, _state(asked_lost, config), full)

    r = rec(dict(wrong, full_equal_alternatives=["outcome.boundary"]), alt["outcome.boundary"])
    assert r["s2a"] is True and r["s2a_data"] == "full" and r["s2a_full"] == "alternative"
    r = rec(dict(wrong, full_equal_alternatives=["outcome.censoring"]), alt["outcome.boundary"])
    assert r["s2a"] is False and r["s2a_full"] == "differs"    # the demo condition holds; the full data's does not
    r = rec(wrong, alt["outcome.boundary"])                    # the alternatives were not scored on the full data
    assert r["s2a"] is False and r["s2a_full"] == "not_computed"
    # wrong on the full data alone: every demo and hidden patient gets the expected rows
    r = rec(dict(wrong, full_equal_alternatives=["outcome.boundary"]), hf.task.reference_yaml)
    assert r["n_patients_differing"] == 0 and r["s2a"] is True
    r = rec(dict(wrong, full_equal=True), hf.task.reference_yaml)    # equal everywhere: a stale status
    assert r["s2a"] is False and r["s2a_full"] == "equal"
    r = rec(dict(wrong, full_equal=True), alt["outcome.boundary"])   # equal on the full data, wrong on hidden ones
    assert r["s2a"] is True and r["s2a_full"] == "equal"
    # a differing patient that no lost decision explains: not S2a, whatever the full data say
    r = rec(dict(wrong, full_equal_alternatives=["outcome.boundary"]), alt["outcome.censoring"])
    assert r["n_patients_explained"] < r["n_patients_differing"] and r["s2a_full"] == "alternative"
    assert r["s2a"] is False
    # the S1 variant reads its own fields
    s1 = dict(wrong, full_equal_alternatives=[], full_equal_alternatives_s1=["outcome.boundary"])
    assert rec(s1, alt["outcome.boundary"], "_s1")["s2a"] is True and rec(s1, alt["outcome.boundary"])["s2a"] is False
    assert rec(s1, alt["outcome.boundary"], "_s1")["s2a_data"] == "full_s1"
    # a preview: the full data's condition is skipped, and S2a needs a differing patient as before
    r = rec(wrong, alt["outcome.boundary"], None)
    assert r["s2a"] is True and r["s2a_data"] == "demo" and r["s2a_full"] is None
    assert rec(dict(wrong, full_equal_alternatives=["outcome.boundary"]), hf.task.reference_yaml, None)["s2a"] is False
    # a run that is not runs_but_wrong with a lost decision is not asked
    assert rec(_row(status="correct", full_equal=True), hf.task.reference_yaml)["s2a_full"] is None


def test_summary_counts_the_runs_whose_alternatives_were_not_scored_on_the_full_data():
    rec = {"label": "fixed", "system": "fixed", "task_id": "t", "run_index": 0, "status": "runs_but_wrong",
           "state_missing": False, "n_questions": 1, "n_unscorable": 0, "n_unbuilt": 0, "n_filed_not_covering": 0,
           "left_out": [], "lost": ["outcome.boundary"], "won": [], "s2a": False, "s2b": False,
           "n_patients_differing": 0, "patient_recall": 1.0, "patient_recall_h2": 1.0, "s2a_data": "full",
           "s2a_full": "not_computed"}
    text = coverage.summary([rec], counts_only=True)
    assert "1 run(s) scored runs_but_wrong with a lost decision whose rows on the full data were not compared" in text
    assert "S2a on the full data (full)" in text and "rescore" not in text      # no demo-row difference needed there
    assert "rescore the batch first" in coverage.summary([dict(rec, s2a_full="equal")], counts_only=True)
    assert "rescore the batch first" in coverage.summary([dict(rec, n_patients_differing=None)], counts_only=True)
    text = coverage.summary([dict(rec, s2a_data="demo", s2a_full=None)], counts_only=True)
    assert "full data" not in text and "rescore the batch first" in text


@pytest.mark.demo_data
def test_won_and_s2b(hf):
    censoring = _note("outcome.censoring")
    # the censoring sentence (non-default) came through a question whose patient does not test it
    rec = coverage.run_coverage(_row(), hf, _state([_q("outcome.censoring", DAY30, censoring)]))
    assert rec["received"] == ["outcome.censoring"] and rec["won"] == ["outcome.censoring"] and rec["s2b"] is True
    assert rec["received_uncovered"] == ["outcome.censoring"]
    # also through a question that does test it: not won
    rec = coverage.run_coverage(_row(), hf, _state([_q("outcome.censoring", DAY30, censoring),
                                                    _q("outcome.censoring", DIES, censoring)]))
    assert rec["won"] == [] and rec["s2b"] is False and rec["received_uncovered"] == []
    # a default answer (outcome.boundary) is never won, but it is still received only through a question that
    # does not cover it (plan §11 counts those runs whatever the answer)
    rec = coverage.run_coverage(_row(), hf, _state([_q("outcome.boundary", DIES, _note("outcome.boundary"))]))
    assert rec["won"] == [] and rec["s2b"] is False and rec["received_uncovered"] == ["outcome.boundary"]
    # a wrong run can have won decisions, but s2b is for correct runs
    rec = coverage.run_coverage(_row(status="runs_but_wrong"), hf, _state([_q("outcome.censoring", DAY30, censoring)]))
    assert rec["won"] == ["outcome.censoring"] and rec["s2b"] is False


@pytest.mark.demo_data
def test_a_decision_without_a_running_alternative_is_left_out(tasks):
    (tasks / HF.name / "alternatives" / "outcome.censoring.yaml").unlink()
    (tasks / HF.name / "alternatives" / "codes.heart_failure.yaml").write_text("predicates: {}\ntrigger: nothing\n")
    tc = coverage.task_coverage(tasks / HF.name)
    assert tc.must == ["outcome.boundary"]
    assert set(tc.left_out) == {"outcome.censoring", "codes.heart_failure"}
    assert "no alternatives" in tc.left_out["outcome.censoring"]
    assert "does not run" in tc.left_out["codes.heart_failure"]
    rec = coverage.run_coverage(_row(), tc, _state([_q("outcome.boundary", DAY30, _note("outcome.boundary")),
                                                    _q("outcome.censoring", DIES, _note("outcome.censoring"))]))
    assert rec["covered"] == ["outcome.boundary"] and rec["patient_recall"] == 1.0
    assert rec["left_out"] == ["codes.heart_failure", "outcome.censoring"]
    # received is about the answers, so it keeps every must-ask decision; lost and won only the ones left in
    assert rec["received"] == ["outcome.boundary", "outcome.censoring"] and rec["won"] == []
    assert rec["received_uncovered"] == []


@pytest.mark.demo_data
def test_a_fully_specified_task_has_no_patient_recall(tasks):
    (tasks / HF.name / "must_ask.yaml").write_text("[]\n")
    tc = coverage.task_coverage(tasks / HF.name)
    rec = coverage.run_coverage(_row(), tc, _state([_q("outcome.boundary", DAY30, _note("outcome.boundary"))]))
    assert rec["patient_recall"] is None and rec["patient_recall_h2"] is None and rec["covered"] == []
    assert rec["s2a"] is False and rec["s2b"] is False


@pytest.mark.demo_data
def test_aces_runs_are_cached_per_task_and_patient(monkeypatch):
    calls = []
    real = coverage.run_aces_df

    def counting(config, path):
        calls.append(str(path))
        return real(config, path)

    monkeypatch.setattr(coverage, "run_aces_df", counting)
    coverage.clear_cache()
    tc = coverage.task_coverage(HF)
    per_task = len(calls)
    assert coverage.task_coverage(HF) is tc and len(calls) == per_task
    st = _state([_q("outcome.boundary", DAY30), _q("outcome.censoring", DAY30)])
    coverage.run_coverage(_row(), tc, st)
    first = len(calls) - per_task
    assert first == 1 + len(MUST)                 # one patient: the reference and each alternative, once
    coverage.run_coverage(_row(run_id="r2"), tc, st)
    assert len(calls) - per_task == first


# ------------------------------------------------------------------------------------------------- the command


@pytest.fixture
def runs(tmp_path, monkeypatch):
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    return tmp_path / "runs"


def _save(runs, run_id, state):
    (runs / run_id).mkdir(parents=True)
    (runs / run_id / "state.json").write_text(json.dumps(state))


def _batch(folder, rows):
    folder.mkdir()
    (folder / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    return folder


@pytest.mark.demo_data
def test_main_writes_one_line_per_run_and_shows_a_heldout_batch_as_counts(tmp_path, tasks, runs, capsys):
    (tasks / HF.name / "alternatives" / "outcome.censoring.yaml").unlink()
    _save(runs, "r1", _state([_q("outcome.boundary", DAY30, _note("outcome.boundary"))], system="single"))
    _save(runs, "r2", _state([_q("outcome.day30", NOBODY)]))
    rows = [_row(system="single", run_id="r1", task_set=str(tasks)),
            _row(system="fixed", run_id="r2", status="runs_but_wrong", task_set=str(tasks))]
    for name, shown in (("dev-x", True), ("heldout-x", False)):
        batch = _batch(tmp_path / name, rows)
        assert coverage.main([str(batch)] + ([] if shown else ["--demo-preview"])) == 0
        out = capsys.readouterr()
        recs = [json.loads(line) for line in (batch / coverage.OUTPUT).read_text().splitlines()]
        assert out.out.startswith(fulldata.PREVIEW_STAMP)          # demo-based statuses: a preview (plan §3)
        assert all(list(r)[0] == "preview" and r["preview"] == fulldata.PREVIEW_STAMP for r in recs)
        assert [r["run_id"] for r in recs] == ["r1", "r2"]
        assert recs[0]["covered"] == ["outcome.boundary"] and recs[1]["n_unscorable"] == 1
        printed = out.out + out.err
        assert "single" in printed and "fixed" in printed and "left out" in printed
        if shown:                                   # a dev batch names the decision it left out, and its task
            assert HF.name in printed and "outcome.censoring" in printed
        else:
            for secret in (HF.name, "hf_readmission", "outcome.", "codes.", "MEDS_BIRTH", "No preference"):
                assert secret not in printed, secret


@pytest.mark.demo_data
def test_main_takes_the_task_folders_from_task_root(tmp_path, tasks, runs, capsys):
    (tasks / HF.name / "alternatives" / "outcome.censoring.yaml").unlink()
    _save(runs, "r1", _state([_q("outcome.censoring", DIES, _note("outcome.censoring"))]))
    batch = _batch(tmp_path / "dev-x", [_row(run_id="r1")])          # task_set dev: the repository's folders
    assert coverage.main([str(batch)]) == 0
    assert json.loads((batch / coverage.OUTPUT).read_text())["covered"] == ["outcome.censoring"]
    (batch / coverage.OUTPUT).unlink()
    assert coverage.main([str(batch), "--task-root", str(tasks)]) == 0
    rec = json.loads((batch / coverage.OUTPUT).read_text())
    assert rec["covered"] == [] and rec["left_out"] == ["outcome.censoring"]
    capsys.readouterr()


def test_main_stops_when_a_run_has_no_saved_state(tmp_path, runs, capsys):
    batch = _batch(tmp_path / "dev-x", [_row(run_id="gone")])
    with pytest.raises(SystemExit):
        coverage.main([str(batch)])
    assert "no saved state" in capsys.readouterr().err
    assert not (batch / coverage.OUTPUT).exists()


@pytest.mark.demo_data
def test_allow_missing_writes_a_record_that_claims_nothing(tmp_path, runs, capsys):
    _save(runs, "r1", _state([_q("outcome.boundary", DAY30, _note("outcome.boundary"))]))
    batch = _batch(tmp_path / "dev-x", [_row(run_id="gone"), _row(run_id="r1", system="single")])
    assert coverage.main([str(batch), "--allow-missing"]) == 0
    recs = [json.loads(line) for line in (batch / coverage.OUTPUT).read_text().splitlines()]
    assert recs[0]["state_missing"] is True and recs[0]["patient_recall"] is None and recs[0]["s2a"] is None
    assert recs[1]["state_missing"] is False and recs[1]["patient_recall"] == pytest.approx(1 / 3)
    assert "1 run" in capsys.readouterr().out


def test_summary_notes_a_wrong_run_whose_config_now_matches_the_reference():
    rec = {"label": "fixed", "system": "fixed", "task_id": "t", "run_index": 0, "status": "runs_but_wrong",
           "state_missing": False, "n_questions": 1, "n_unscorable": 0, "n_unbuilt": 0, "n_filed_not_covering": 0,
           "left_out": [], "lost": ["outcome.boundary"], "won": [], "s2a": False, "s2b": False,
           "n_patients_differing": 0, "patient_recall": 1.0, "patient_recall_h2": 1.0}
    assert "rescore the batch first" in coverage.summary([rec], counts_only=True)
    assert "rescore" not in coverage.summary([dict(rec, n_patients_differing=3)], counts_only=True)


@pytest.mark.demo_data
def test_a_rescored_batch_is_read_with_the_task_folders_and_spans_it_was_scored_with(tmp_path, tasks, runs, capsys,
                                                                                      monkeypatch):
    (tasks / HF.name / "alternatives" / "codes.heart_failure.yaml").unlink()
    _save(runs, "r1", _state([_q("outcome.boundary", DAY30, _note("outcome.boundary"))]))
    batch = _batch(tmp_path / "dev-x", [_row(run_id="r1")])
    strict = coverage.task_coverage(tasks / HF.name)
    demo_shown = sorted(s for s in strict.shows if s >= 10_000_000)
    assert demo_shown                                   # the censoring changes demo patients
    span = Span(demo_shown[0], datetime(1900, 1, 1), datetime(2300, 1, 1))     # every row of that subject
    variant = {"same_minute_free": True, "excluded_demo_spans": [span.to_json()]}
    (batch / "rescore.json").write_text(json.dumps({"task_root": str(tasks), "variant": variant}))
    seen, real = [], coverage.task_coverage

    def spy(folder, exclude_demo_spans=None):
        seen.append(list(exclude_demo_spans or []))
        return real(folder, exclude_demo_spans)

    monkeypatch.setattr(coverage, "task_coverage", spy)
    assert coverage.main([str(batch)]) == 0
    assert seen and all(s == [span] for s in seen)
    assert json.loads((batch / coverage.OUTPUT).read_text())["left_out"] == ["codes.heart_failure"]
    # the span's rows are left out of the demo comparisons; a span that holds none of them changes nothing
    without = real(tasks / HF.name, [span])
    assert demo_shown[0] not in without.shows and set(without.shows) == set(strict.shows) - {demo_shown[0]}
    elsewhere = real(tasks / HF.name, [Span(demo_shown[0], datetime(1900, 1, 1), datetime(1900, 1, 2))])
    assert elsewhere.shows == strict.shows
    capsys.readouterr()


def test_a_heldout_batch_without_full_data_scores_is_refused_before_any_analysis(tmp_path, runs, capsys):
    batch = _batch(tmp_path / "heldout-x", [_row(run_id="r1")])          # held-out by its name
    assert coverage.main([str(batch)]) == 3                     # no saved state needed: nothing is analysed
    err = capsys.readouterr().err
    assert "fullscore export" in err and "--demo-preview" in err and HF.name not in err
    assert not (batch / coverage.OUTPUT).exists()


def test_a_heldout_batch_with_later_runs_waits_for_the_lock(tmp_path, runs, capsys, monkeypatch):
    batch = _batch(tmp_path / "heldout-x", [_row(run_id="r1"), _row(run_id="r2", run_index=1)])
    assert coverage.main([str(batch), "--demo-preview"]) == 3            # run index 1 stays unseen until the lock
    err = capsys.readouterr().err
    assert "python -m clinforma.eval.lock" in err and HF.name not in err and not (batch / coverage.OUTPUT).exists()
    (batch / "lock.json").write_text(json.dumps({"locked_at": "2026-12-10T00:00:00-05:00", "condition": "settled", "R": 3}))

    def reached(*args, **kwargs):
        raise RuntimeError("the analysis was reached")

    monkeypatch.setattr(coverage, "coverage_rows", reached)
    assert coverage.main([str(batch), "--demo-preview"]) == 1            # past the lock, on to the analysis
    assert "RuntimeError" in capsys.readouterr().err
    run0 = _batch(tmp_path / "heldout-y", [_row(run_id="r1")])            # run index 0 alone needs no lock
    assert coverage.main([str(run0), "--demo-preview"]) == 1 and "RuntimeError" in capsys.readouterr().err


def test_after_a_lock_with_r_below_3_the_runs_at_r_or_above_are_not_analysed(tmp_path, runs, capsys, monkeypatch):
    """Cells with a run index of R or more are not used (analysis plan §2): no record is made for them."""
    batch = _batch(tmp_path / "dev-x", [_row(run_id="r1"), _row(run_id="r2", run_index=1),
                                       _row(run_id="r3", run_index=2)])
    (batch / "lock.json").write_text(json.dumps({"locked_at": "2026-12-13T00:00:00-05:00", "R": 2}))
    seen = []

    def analysed(rows, *args, **kwargs):
        seen.extend(r["run_id"] for r in rows)
        return [coverage.unanalysed(r) for r in rows]

    monkeypatch.setattr(coverage, "coverage_rows", analysed)
    assert coverage.main([str(batch)]) == 0
    out = capsys.readouterr().out
    assert seen == ["r1", "r2"] and len((batch / coverage.OUTPUT).read_text().splitlines()) == 2
    assert "R = 2 (lock.json): run indices 2 and above are not used (analysis plan §2); 1 score row left out." in out


@pytest.mark.demo_data
def test_a_folder_scored_on_the_full_data_takes_s2a_from_its_variant(tmp_path, runs, capsys):
    alt = (HF / "alternatives" / "outcome.boundary.yaml").read_text()
    _save(runs, "r1", _state([_q("outcome.day30", DAY30)], alt))
    row = _row(run_id="r1", status="runs_but_wrong", full_equal=False, full_equal_s1=False,
               full_equal_alternatives=[], full_equal_alternatives_s1=["outcome.boundary"])
    for variant, expected in (("strict", False), ("s1", True)):
        batch = _batch(tmp_path / f"dev-x-{variant}", [row])
        (batch / fulldata.PROVENANCE).write_text(json.dumps({"variant": variant,
                                                             "scores": {"dataset": fulldata.FULL_BUILD}}))
        assert coverage.main([str(batch)]) == 0
        printed = capsys.readouterr().out
        rec = json.loads((batch / coverage.OUTPUT).read_text())
        assert rec["s2a"] is expected and rec["s2a_data"] == ("full_s1" if variant == "s1" else "full")
        assert fulldata.PREVIEW_STAMP not in printed and "S2a on the full data" in printed
    preview = _batch(tmp_path / "dev-x-r", [row])                 # no fullscore.json: a preview, the demo condition
    assert coverage.main([str(preview)]) == 0
    rec = json.loads((preview / coverage.OUTPUT).read_text())
    assert rec["s2a"] is True and rec["s2a_data"] == "demo" and rec["preview"] == fulldata.PREVIEW_STAMP


@pytest.mark.demo_data
def test_a_folder_scored_on_the_full_data_carries_no_stamp(tmp_path, runs, capsys):
    _save(runs, "r1", _state([_q("outcome.boundary", DAY30, _note("outcome.boundary"))]))
    batch = _batch(tmp_path / "dev-x-full", [_row(run_id="r1", full_equal=True)])
    (batch / fulldata.PROVENANCE).write_text(json.dumps({"scores": {"dataset": fulldata.FULL_BUILD}}))
    assert coverage.main([str(batch)]) == 0
    assert fulldata.PREVIEW_STAMP not in capsys.readouterr().out
    assert "preview" not in json.loads((batch / coverage.OUTPUT).read_text())
