import json
import logging
import shutil
from datetime import datetime

import pytest
import yaml

from clinforma.eval import errors, fulldata
from clinforma.eval.check_task import load_task
from clinforma.eval.scorer import Span
from clinforma.paths import REPO_ROOT

DEV = REPO_ROOT / "eval" / "tasks" / "dev"
PLAIN = DEV / "readmission_30d_plain"
ICU = DEV / "meds_dev_mortality_in_icu"
TARGET_EXCLUSIVE = "    start_inclusive: False\n    end_inclusive: False\n    label: admission"
TARGET_INCLUSIVE = "    start_inclusive: False\n    end_inclusive: True\n    label: admission"
DEMO_SPAN = Span(10002930, datetime(2197, 4, 7, 6, 56), datetime(2197, 4, 15, 12, 1), "hospital")


def test_key_causes():
    causes = errors.key_causes({"outcome.boundary", "cohort.sampling", "codes.x"},
                               must_ask={"outcome.boundary", "cohort.sampling"}, asked={"cohort.sampling", "codes.x"})
    assert causes == {"outcome.boundary": "missed_question", "cohort.sampling": "answer_not_applied",
                      "codes.x": "answer_not_applied"}
    assert errors.key_causes({"outcome.window"}, must_ask=set(), asked=set()) == {"outcome.window": "settled_wrong"}
    # In the no-answers ablation an asked key got no answer, so its failure is not the system ignoring one.
    assert errors.key_causes({"outcome.boundary"}, must_ask={"outcome.boundary"}, asked={"outcome.boundary"},
                             answered=False) == {"outcome.boundary": "answer_withheld"}


def test_key_causes_when_the_run_asked_a_question_that_matched_no_key():
    # finding CL10: the run may have asked about the open decision under a key the simulated user could not match
    causes = errors.key_causes({"outcome.boundary", "cohort.sampling", "outcome.window"},
                               must_ask={"outcome.boundary", "cohort.sampling"}, asked={"cohort.sampling"}, unmatched=True)
    assert causes == {"outcome.boundary": "asked_unmatched",      # open, no answer received
                      "cohort.sampling": "answer_not_applied",    # an answered key is judged as before
                      "outcome.window": "settled_wrong"}          # so is a key the request settled


def test_categories_list_asked_unmatched_right_after_missed_question():
    assert errors.CATEGORIES.index("asked_unmatched") == errors.CATEGORIES.index("missed_question") + 1
    assert errors.CAUSES.index("asked_unmatched") == errors.CAUSES.index("missed_question") + 1
    assert set(errors.CAUSES) < set(errors.CATEGORIES) == set(errors.DESCRIPTIONS)


def test_implicated_keys_prefers_single_probe_patients():
    probes = {1: {"a"}, 2: {"a", "b"}, 3: {"c", "d"}, 4: {"e"}}
    assert errors.implicated_keys([1, 2], probes) == ({"a"}, set())
    assert errors.implicated_keys([2], probes) == ({"a", "b"}, {"a", "b"})
    assert errors.implicated_keys([1, 3, 4], probes) == ({"a", "c", "d", "e"}, {"c", "d"})
    assert errors.implicated_keys([], probes) == (set(), set())


def test_failing_keys_take_must_ask_decisions_from_the_patients_that_show_them():
    """Plan §11: a must-ask decision is implicated by a failing patient that shows it; tags serve the others."""
    task = load_task(PLAIN)                                       # must-ask: cohort.sampling, outcome.boundary
    pats = [p.subject_id for p in task.timelines.patients]
    a, b, c = pats[:3]
    tags = {p.subject_id: set(p.probes) for p in task.timelines.patients}
    must = {"cohort.sampling", "outcome.boundary"}
    showing = {"cohort.sampling": frozenset({a, b}), "outcome.boundary": frozenset({b})}
    stands = errors.patient_keys(task, showing)
    assert stands[a] == (tags[a] - must) | {"cohort.sampling"} and stands[b] == (tags[b] - must) | must
    assert stands[c] == tags[c] - must                            # it shows nothing: its must-ask tags are not used
    assert errors.failing_keys(task, [a, b], showing) == errors.implicated_keys([a, b], stands)
    keys, _ = errors.failing_keys(task, [a], showing)
    assert must & keys == {"cohort.sampling"}
    # a must-ask decision whose alternative did not run is judged by the tags again
    stands = errors.patient_keys(task, {"cohort.sampling": frozenset({a}), "outcome.boundary": None})
    assert stands[c] == tags[c] - {"cohort.sampling"}
    assert errors.failing_keys(task, [], showing) == (set(), set())


@pytest.mark.demo_data
def test_the_patients_that_show_a_decision_are_those_its_alternative_changes():
    from clinforma.eval.scorer import showing_patients
    task = load_task(PLAIN)
    shows = showing_patients(task)
    assert set(shows) == {m.key for m in task.must_ask} and all(shows.values())
    day30 = [p.subject_id for p in task.timelines.patients if "outcome.boundary" in p.probes]
    assert shows["outcome.boundary"] and shows["outcome.boundary"] <= set(day30)
    assert showing_patients(task) is shows                        # cached


def test_run_category_priority():
    assert errors.run_category(False, {}, None, None) == "failed"
    mixed = {"a": "settled_wrong", "b": "answer_not_applied", "c": "missed_question"}
    assert errors.run_category(True, mixed, False, True) == "missed_question"
    assert errors.run_category(True, {"a": "answer_not_applied", "b": "asked_unmatched"}, False, True) == "asked_unmatched"
    assert errors.run_category(True, {"a": "settled_wrong"}, False, False) == "settled_wrong"
    assert errors.run_category(True, {}, True, False) == "demo_only"
    assert errors.run_category(True, {}, False, True) == "other"


def test_full_data_only_comes_after_the_causes_and_before_demo_only():
    # wrong only beyond the hidden patients: on a full-data folder, every hidden patient passes and the full rows differ
    assert errors.CATEGORIES.index("full_data_only") == errors.CATEGORIES.index("settled_wrong") + 1
    assert errors.CATEGORIES.index("full_data_only") + 1 == errors.CATEGORIES.index("demo_only")
    assert errors.DESCRIPTIONS["full_data_only"].startswith("wrong only beyond the hidden patients")
    assert errors.run_category(True, {}, True, True, full_equal=False) == "full_data_only"
    assert errors.run_category(True, {}, True, False, full_equal=False) == "full_data_only"     # demo rows: no say
    assert errors.run_category(True, {"a": "settled_wrong"}, False, True, full_equal=False) == "settled_wrong"
    assert errors.run_category(True, {}, False, True, full_equal=False) == "other"
    assert errors.run_category(False, {}, None, None, full_equal=False) == "failed"
    assert errors.run_category(True, {}, True, False) == "demo_only"            # a demo-scored folder, as before
    # on a full-data folder the demo rows decide nothing, also when the full rows are equal (a system failure)
    assert errors.run_category(True, {}, True, False, full_equal=True) == "other"
    # the full-data verdict is the one of the row's variant (fullscore --s1 scores with full_equal_s1)
    s1 = {"full_equal": False, "full_equal_s1": True, "full_variant": "s1"}
    assert errors._full_equal(s1) is True and errors._full_equal(dict(s1, full_variant="strict")) is False
    assert errors._full_equal({"status": "runs_but_wrong"}) is None             # a row scored on the demo data


def test_banded_counts_keep_one_to_nine_as_a_range():
    assert [errors.band(n) for n in (None, 0, 1, 9, 10, "1-9")] == [None, 0, "1-9", "1-9", 10, "1-9"]


def test_task_folder_follows_the_batch_runner(tmp_path):
    assert errors.task_folder("dev", "t") == DEV / "t"
    assert errors.task_folder("heldout", "t") == errors.task_folder(None, "t") == REPO_ROOT / "eval" / "tasks" / "heldout" / "t"
    assert errors.task_folder(str(tmp_path), "t") == tmp_path / "t"
    assert errors.task_folder("eval/tasks/dev", "t") == DEV / "t"         # a relative task set starts at the repo root


def _row(asked_matched=None, **kw):
    return {"run_id": "r1", "system": "adaptive", "task_id": PLAIN.name, "task_set": "dev", "run_index": 0,
            "status": "runs_but_wrong", "asked_matched": asked_matched or {}, **kw}


@pytest.mark.demo_data
def test_analyse_run_on_a_day30_bug():
    task = load_task(PLAIN)
    assert TARGET_EXCLUSIVE in task.reference_yaml
    day30_counts = task.reference_yaml.replace(TARGET_EXCLUSIVE, TARGET_INCLUSIVE)
    rec = errors.analyse_run(_row(), task, day30_counts)
    # The demo has no readmission on day 30, so only the hidden boundary patients catch this bug.
    assert rec["demo_equal"] is True and rec["hidden_failed"] >= 1 and rec["unmatched_questions"] == 0
    assert rec["status"] == rec["status_now"] == "runs_but_wrong"
    # The one failing patient shows the boundary decision, and the sampling decision too (it has a second stay that
    # the other sampling answer would label), so both are implicated (plan §11; the measure errs this way).
    assert rec["causes"] == {"outcome.boundary": "missed_question", "cohort.sampling": "missed_question"}
    assert rec["category"] == "missed_question" and rec["shared"] == ["cohort.sampling", "outcome.boundary"]
    both = {"outcome.boundary": "outcome.boundary", "cohort.sampling": "cohort.sampling"}
    asked = errors.analyse_run(_row({"outcome.boundary": "outcome.boundary"}), task, day30_counts)
    assert asked["causes"] == {"outcome.boundary": "answer_not_applied", "cohort.sampling": "missed_question"}
    asked = errors.analyse_run(_row(both), task, day30_counts)
    assert asked["causes"]["outcome.boundary"] == "answer_not_applied" and asked["category"] == "answer_not_applied"
    withheld = errors.analyse_run(_row(both, user="no-answers"), task, day30_counts)
    assert withheld["causes"]["outcome.boundary"] == "answer_withheld" and withheld["category"] == "answer_withheld"
    assert errors.analyse_run(_row(), task, None)["category"] == "failed"
    assert errors.analyse_run(_row(), task, "not: [an aces config")["category"] == "failed"


@pytest.mark.demo_data
def test_analyse_run_tells_an_unmatched_question_from_no_question():
    task = load_task(PLAIN)
    day30_counts = task.reference_yaml.replace(TARGET_EXCLUSIVE, TARGET_INCLUSIVE)
    # one question on another decision, matched: the open decision was not asked about under any key
    other = errors.analyse_run(_row({"cohort.sampling": "cohort.sampling"}), task, day30_counts)
    assert other["causes"]["outcome.boundary"] == "missed_question" and other["unmatched_questions"] == 0
    # one question the simulated user could not match (it answered "No preference"), asked twice
    row = _row({"outcome.day_30_rule": None, "cohort.sampling": "cohort.sampling"},
               asked=["outcome.day_30_rule", "cohort.sampling", "outcome.day_30_rule"])
    rec = errors.analyse_run(row, task, day30_counts)
    assert rec["causes"]["outcome.boundary"] == "asked_unmatched" and rec["category"] == "asked_unmatched"
    assert rec["unmatched_questions"] == 2


def _icu_with_the_gap_under_two_keys(tmp_path):
    """The dev ICU task with the gap's note also filed under an exclusion key, as authors are asked to do."""
    folder = tmp_path / ICU.name
    shutil.copytree(ICU, folder)
    spec = yaml.safe_load((folder / "hidden_spec.yaml").read_text())
    spec["fields"]["cohort.exclusion.early_exit"] = {
        "value": "Same decision as timing.gap", "note": spec["fields"]["timing.gap"]["note"]}
    (folder / "hidden_spec.yaml").write_text(yaml.safe_dump(spec, sort_keys=False))
    return load_task(folder)


@pytest.mark.demo_data
def test_a_must_ask_key_counts_as_asked_when_its_sentence_came_under_another_key(tmp_path):
    task = _icu_with_the_gap_under_two_keys(tmp_path)             # must-ask: timing.gap, cohort.sampling
    no_gap = (ICU / "alternatives" / "timing.gap.yaml").read_text()   # the config of a run that used the usual gap
    row = dict(_row(), task_id=task.task_id)
    missed = errors.analyse_run(row, task, no_gap)
    assert missed["causes"] == {"timing.gap": "missed_question"}
    # the run asked under the exclusion key and got the gap's sentence there: it was answered, and did not apply it
    carried = errors.analyse_run(dict(row, asked_matched={"cohort.exclusion.early_exit": "cohort.exclusion.early_exit"}),
                                 task, no_gap)
    assert carried["causes"] == {"timing.gap": "answer_not_applied"} and carried["category"] == "answer_not_applied"
    withheld = errors.analyse_run(dict(row, asked_matched={"cohort.exclusion.early_exit": "cohort.exclusion.early_exit"},
                                       user="no-answers"), task, no_gap)
    assert withheld["causes"] == {"timing.gap": "answer_withheld"}


def test_scored_against_reads_how_a_rescored_batch_was_scored(tmp_path):
    assert errors.scored_against(tmp_path) == (None, [])          # not rescored: the rows' task sets, strict metric
    variant = {"same_minute_free": True, "excluded_demo_spans": [DEMO_SPAN.to_json()]}
    (tmp_path / "rescore.json").write_text(json.dumps({"task_root": "eval/tasks/dev", "variant": variant}))
    assert errors.scored_against(tmp_path) == (DEV, [DEMO_SPAN])  # a folder in the repository is recorded from its root
    (tmp_path / "rescore.json").write_text(json.dumps({"task_root": str(tmp_path / "tasks"), "variant": {}}))
    assert errors.scored_against(tmp_path) == (tmp_path / "tasks", [])
    (tmp_path / "rescore.json").write_text(json.dumps({"task_root": None}))
    assert errors.scored_against(tmp_path) == (None, [])


@pytest.mark.demo_data
def test_a_batch_rescored_before_spans_is_analysed_with_the_spans_of_its_subjects(tmp_path):
    variant = {"same_minute_free": True, "excluded_demo_subjects": [10002930]}
    (tmp_path / "rescore.json").write_text(json.dumps({"task_root": None, "variant": variant}))
    assert errors.scored_against(tmp_path) == (None, [DEMO_SPAN])


@pytest.mark.demo_data
def test_analyse_run_evaluates_under_the_metric_variant_it_is_given(monkeypatch):
    task = load_task(PLAIN)
    prepared_without = []
    real = errors.prepare

    def spy(task, exclude_demo_spans=None):
        prepared_without.append(exclude_demo_spans)
        return real(task, exclude_demo_spans)

    monkeypatch.setattr(errors, "prepare", spy)
    rec = errors.analyse_run(_row(), task, task.reference_yaml, exclude_demo_spans=[DEMO_SPAN])
    assert prepared_without == [[DEMO_SPAN]] and rec["status_now"] == "correct" and rec["demo_equal"] is True
    errors.analyse_run(_row(), task, task.reference_yaml)
    assert prepared_without[1] is None


def _save_state(runs, run_id, final_config):
    (runs / run_id).mkdir(parents=True)
    (runs / run_id / "state.json").write_text(json.dumps({"final_config": final_config}))


@pytest.fixture
def runs(tmp_path, monkeypatch):
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    return tmp_path / "runs"


def _write_batch(folder, rows, full=False):
    """A batch folder; with ``full``, the file that ``fullscore apply`` writes (its rows carry ``full_equal``)."""
    folder.mkdir()
    (folder / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    if full:
        (folder / fulldata.PROVENANCE).write_text(json.dumps({"scores": {"dataset": fulldata.FULL_BUILD}}))
    return folder


def _locked(batch):
    """A held-out folder that holds run index 1 or 2 is analysed only once its confirmatory data are locked (plan §2):
    ``lock.json`` with R = 3 keeps every run index."""
    if "heldout" in batch.name:
        (batch / "lock.json").write_text(json.dumps({"locked_at": "2026-12-10T08:00:00-05:00", "R": 3}))
    return batch


def _args(batch, *more):
    """The command line; a held-out folder that is not scored on the full data needs --demo-preview."""
    return [str(batch), *more] + ([fulldata.PREVIEW_OPTION] if "heldout" in batch.name else [])


@pytest.mark.demo_data
def test_main_writes_files_and_hides_heldout_details(tmp_path, runs, capsys):
    task = load_task(PLAIN)
    _save_state(runs, "r1", task.reference_yaml.replace(TARGET_EXCLUSIVE, TARGET_INCLUSIVE))
    _save_state(runs, "r2", None)
    rows = [_row(run_id="r0", status="failed"),               # an earlier attempt of the same run: the last row counts
            _row(), _row(run_id="r2", system="single", status="failed"), _row(run_id="r3", status="correct", run_index=1)]
    crash_log = json.dumps({"label": "fixed", "task_id": PLAIN.name, "run_index": 0, "returncode": 1}) + "\n"
    for name, per_run_shown in (("dev-x", True), ("heldout-x", False)):
        batch = _locked(_write_batch(tmp_path / name, rows))
        (batch / "errors.jsonl").write_text(crash_log)        # the batch runner's crash log (finding M1)
        assert errors.main(_args(batch)) == 0
        printed = capsys.readouterr()
        assert ("readmission_30d_plain" in printed.out) is per_run_shown
        assert "1 duplicate" in printed.err and "readmission_30d_plain" not in printed.err
        counts = json.loads((batch / errors.COUNTS_JSON).read_text())
        assert counts["n_wrong"] == 2 and counts["batch"] == name and counts["heldout"] is not per_run_shown
        assert counts["counts"] == {"0": {"adaptive": {"missed_question": 1}, "single": {"failed": 1}}}
        md = (batch / "error_analysis.md").read_text()
        assert "| adaptive | 1 |" in md and "| single | 1 |" in md
        assert ("| adaptive | readmission_30d_plain |" in md) is per_run_shown
        # the crash log is left as it was, and no file takes its name or the old report's
        assert (batch / "errors.jsonl").read_text() == crash_log and not (batch / "errors.md").exists()
        # a held-out batch folder gets counts only (hard rule 2): no file that names its runs, without --per-run
        per_run_file = ["error_analysis.jsonl"] if per_run_shown else []
        lock = [] if per_run_shown else ["lock.json"]
        assert sorted(p.name for p in batch.iterdir()) == per_run_file + ["error_analysis.md", "error_counts.json",
                                                                          "errors.jsonl", *lock, "scores.jsonl"]
        if per_run_shown:
            records = [json.loads(line) for line in (batch / "error_analysis.jsonl").read_text().splitlines()]
            assert sorted(r["category"] for r in records) == ["failed", "missed_question"]


@pytest.mark.demo_data
def test_per_run_shows_a_heldout_batch_in_full(tmp_path, runs, capsys):
    task = load_task(PLAIN)
    _save_state(runs, "r1", task.reference_yaml.replace(TARGET_EXCLUSIVE, TARGET_INCLUSIVE))
    batch = _write_batch(tmp_path / "heldout-x", [_row()])
    assert errors.main(_args(batch, "--per-run")) == 0
    out = capsys.readouterr().out
    assert out.startswith(errors.HELDOUT_LINE + "\n\n" + fulldata.PREVIEW_STAMP + "\n")    # as case_study does
    assert "| adaptive | readmission_30d_plain |" in out
    # every wrong run, for Howie's eyes, only in logs/ (gitignored); the batch folder keeps the counts
    logs = batch / errors.LOGS
    md = (logs / errors.ANALYSIS_MD).read_text()
    assert md.startswith(errors.HELDOUT_LINE + "\n") and "| adaptive | readmission_30d_plain |" in md
    [rec] = [json.loads(line) for line in (logs / errors.ANALYSIS_JSONL).read_text().splitlines()]
    assert (rec["task_id"], rec["category"], rec["preview"]) == (PLAIN.name, "missed_question", fulldata.PREVIEW_STAMP)
    assert PLAIN.name not in (batch / errors.ANALYSIS_MD).read_text() + (batch / errors.COUNTS_JSON).read_text()
    assert not (batch / errors.ANALYSIS_JSONL).exists()


@pytest.mark.demo_data
def test_a_row_the_current_scorer_no_longer_calls_wrong_is_flagged_as_stale(tmp_path, runs, capsys):
    """After a task folder is corrected, an old score row can call a run wrong that is right now (or the reverse)."""
    task = load_task(PLAIN)
    _save_state(runs, "r1", task.reference_yaml)                             # scored wrong then, correct now
    _save_state(runs, "r2", task.reference_yaml.replace(TARGET_EXCLUSIVE, TARGET_INCLUSIVE))
    for name, shown in (("dev-x", True), ("heldout-x", False)):
        batch = _locked(_write_batch(tmp_path / name, [_row(), _row(run_id="r2", run_index=1)]))
        assert errors.main(_args(batch)) == 0
        printed = capsys.readouterr()
        assert "1 of the 2 wrong runs" in printed.err and "rescore" in printed.err and PLAIN.name not in printed.err
        if shown:
            records = [json.loads(line) for line in (batch / "error_analysis.jsonl").read_text().splitlines()]
            assert [(r["status"], r["status_now"]) for r in records] == [("runs_but_wrong", "correct"),
                                                                        ("runs_but_wrong", "runs_but_wrong")]
        md = (batch / "error_analysis.md").read_text()
        assert "1 of the 2 wrong runs" in md and ("1 of the 2 wrong runs" in printed.out) is shown
        [note] = json.loads((batch / errors.COUNTS_JSON).read_text())["notes"]
        assert note.startswith("1 of the 2 wrong runs") and PLAIN.name not in note
    fresh = _write_batch(tmp_path / "dev-y", [_row(run_id="r2")])
    assert errors.main([str(fresh)]) == 0
    assert "rescore" not in capsys.readouterr().err and "rescore" not in (fresh / "error_analysis.md").read_text()


@pytest.mark.demo_data
def test_a_rescored_batch_is_analysed_against_the_task_folders_it_was_scored_with(tmp_path, runs, capsys):
    """rescore --task-root scores against other task folders than the rows' task set names; so must the analysis."""
    task = load_task(PLAIN)
    _save_state(runs, "r1", task.reference_yaml.replace(TARGET_EXCLUSIVE, TARGET_INCLUSIVE))
    root = tmp_path / "tasks"
    shutil.copytree(PLAIN, root / PLAIN.name)
    must = yaml.safe_load((root / PLAIN.name / "must_ask.yaml").read_text())
    (root / PLAIN.name / "must_ask.yaml").write_text(yaml.safe_dump([m for m in must if m["key"] != "outcome.boundary"]))
    batch = _write_batch(tmp_path / "dev-x-r1", [_row()])
    assert errors.analyse_batch(batch)[0]["causes"]["outcome.boundary"] == "missed_question"
    (batch / "rescore.json").write_text(json.dumps({"task_root": str(root), "variant": {"excluded_demo_spans": []}}))
    # in the copy the request settles the boundary, so the same failing patients now say "settled, and wrong"
    assert errors.analyse_batch(batch)[0]["causes"]["outcome.boundary"] == "settled_wrong"
    assert errors.main([str(batch)]) == 0
    out = capsys.readouterr().out
    assert "| adaptive | readmission_30d_plain | 0 | missed_question |" in out
    assert "`outcome.boundary` (settled_wrong" in out


@pytest.mark.demo_data
def test_a_batch_that_was_rescored_as_heldout_stays_counts_only(tmp_path, runs, capsys):
    task = load_task(PLAIN)
    _save_state(runs, "r1", task.reference_yaml.replace(TARGET_EXCLUSIVE, TARGET_INCLUSIVE))
    batch = _write_batch(tmp_path / "formal-r1", [_row()])        # neither its name nor its rows say held-out
    (batch / "rescore.json").write_text(json.dumps({"heldout": True, "task_root": None}))
    assert errors.main([str(batch), fulldata.PREVIEW_OPTION]) == 0
    out = capsys.readouterr().out
    assert PLAIN.name not in out and "adaptive {'missed_question': 1}" in out
    assert "| adaptive | readmission_30d_plain |" not in (batch / "error_analysis.md").read_text()


def test_a_heldout_batch_with_later_runs_waits_for_the_lock(tmp_path, runs, capsys):
    # plan §2: until the lock no table that includes run index 1 or 2 is built and their score rows are not read;
    # refused before anything is analysed or written, as the slides refuse (a scratch task set: hard rule 2)
    held = str(tmp_path / "heldout")
    batch = _write_batch(tmp_path / "heldout-x", [_row(run_id=f"w{i}", run_index=i, task_set=held) for i in range(3)])
    with pytest.raises(SystemExit) as stop:
        errors.main(_args(batch, "--allow-missing"))
    assert stop.value.code == 2
    err = capsys.readouterr().err
    assert "not locked yet" in err and "python -m clinforma.eval.lock" in err and PLAIN.name not in err
    assert sorted(p.name for p in batch.iterdir()) == ["scores.jsonl"]


def test_a_locked_heldout_batch_is_analysed_on_the_run_indices_below_r(tmp_path, runs, capsys):
    held = str(tmp_path / "heldout")
    batch = _write_batch(tmp_path / "heldout-x", [_row(run_id=f"w{i}", run_index=i, task_set=held) for i in range(3)])
    (batch / "lock.json").write_text(json.dumps({"locked_at": "2026-12-10T08:00:00-05:00", "R": 2}))
    assert errors.main(_args(batch, "--allow-missing")) == 0
    counts = json.loads((batch / errors.COUNTS_JSON).read_text())
    assert counts["n_wrong"] == 2 and sorted(counts["counts"]) == ["0", "1"]     # run index 2 is not used
    capsys.readouterr()


def test_a_batch_without_wrong_runs_gives_an_empty_analysis(tmp_path, runs, capsys):
    batch = _write_batch(tmp_path / "dev-x", [_row(status="correct")])
    assert errors.main([str(batch)]) == 0
    assert (batch / "error_analysis.jsonl").read_text() == ""
    assert "No wrong run" in (batch / "error_analysis.md").read_text() and "No wrong run" in capsys.readouterr().out
    counts = json.loads((batch / errors.COUNTS_JSON).read_text())
    assert (counts["n_wrong"], counts["counts"], counts["decision_points"], counts["notes"]) == (0, {}, [], [])


def test_main_stops_when_a_wrong_run_has_no_saved_state_or_the_batch_has_no_scores(tmp_path, runs, capsys):
    with pytest.raises(SystemExit):
        errors.main([str(tmp_path / "no-such-batch")])
    assert not (tmp_path / "no-such-batch").exists()
    for name in ("dev-x", "heldout-x"):
        batch = _locked(_write_batch(tmp_path / name, [_row(run_id="gone-1"), _row(run_id="gone-2", run_index=1),
                                                       _row(run_id="r3", status="correct", run_index=2)]))
        with pytest.raises(SystemExit):
            errors.main(_args(batch))
        err = capsys.readouterr().err
        assert "2 of the 2 wrong runs" in err and "gone-1" not in err and PLAIN.name not in err
        assert "--allow-missing" in err                           # the way to go on without them
        assert sorted(p.name for p in batch.iterdir()) == ["lock.json"] * ("heldout" in name) + ["scores.jsonl"]


def test_unanalysed_counts_a_wrong_run_and_claims_nothing_about_its_config():
    rec = errors.unanalysed(_row(run_id="gone", label="adaptive-no-questions", status="failed", run_index=2))
    assert (rec["run_id"], rec["system"], rec["task_id"], rec["task_set"], rec["run_index"], rec["status"]) == (
        "gone", "adaptive-no-questions", PLAIN.name, "dev", 2, "failed")
    assert rec["category"] == "no_saved_state" == errors.CATEGORIES[-1] and rec["causes"] == {} and rec["shared"] == []
    assert rec["hidden_failed"] is rec["demo_equal"] is rec["unmatched_questions"] is rec["status_now"] is None
    assert errors.run_category(False, {}, None, None) != "no_saved_state"     # never the verdict on a config


def test_notes_on_stale_rows_and_on_runs_without_a_state():
    analysed = {"status": "runs_but_wrong", "status_now": "runs_but_wrong", "category": "other"}
    stale = {"status": "runs_but_wrong", "status_now": "correct", "category": "other"}
    gone = errors.unanalysed(_row(run_id="gone"))
    assert errors.stale_note([analysed, gone]) is None            # a run that was not evaluated again is not stale
    assert "1 of the 3 wrong runs" in errors.stale_note([analysed, stale, gone])
    assert errors.missing_note([analysed, stale]) is None and errors.missing_note([]) is None
    note = errors.missing_note([analysed, gone, gone])
    assert "2 of the 3 wrong runs" in note and "no_saved_state" in note and "gone" not in note


def test_analyse_rows_counts_the_runs_without_a_state_only_when_allowed(tmp_path, runs):
    rows = [_row(run_id="gone-1"), _row(run_id="r3", status="correct", run_index=1),
            _row(run_id="gone-2", system="single", label="single-x", status="failed")]
    with pytest.raises(errors.AnalysisError, match="2 of the 2 wrong runs"):
        errors.analyse_rows(rows)
    records = errors.analyse_rows(rows, allow_missing=True)
    assert [(r["run_id"], r["system"], r["category"]) for r in records] == [
        ("gone-1", "adaptive", "no_saved_state"), ("gone-2", "single-x", "no_saved_state")]
    batch = _write_batch(tmp_path / "dev-x", rows)
    with pytest.raises(errors.AnalysisError):
        errors.analyse_batch(batch)
    assert errors.analyse_batch(batch, allow_missing=True) == records


@pytest.mark.demo_data
def test_allow_missing_analyses_the_runs_that_have_a_state_and_counts_the_others(tmp_path, runs, capsys):
    task = load_task(PLAIN)
    _save_state(runs, "r1", task.reference_yaml.replace(TARGET_EXCLUSIVE, TARGET_INCLUSIVE))
    rows = [_row(), _row(run_id="gone-1", run_index=1), _row(run_id="gone-2", system="single", status="failed"),
            _row(run_id="r3", status="correct", run_index=2)]
    for name, per_run_shown in (("dev-x", True), ("heldout-x", False)):
        batch = _locked(_write_batch(tmp_path / name, rows))
        with pytest.raises(SystemExit):                           # the refusal stays the default
            errors.main(_args(batch))
        capsys.readouterr()
        assert errors.main(_args(batch, "--allow-missing")) == 0
        printed = capsys.readouterr()
        if per_run_shown:
            records = [json.loads(line) for line in (batch / "error_analysis.jsonl").read_text().splitlines()]
            assert [(r["run_id"], r["category"]) for r in records] == [
                ("r1", "missed_question"), ("gone-1", "no_saved_state"), ("gone-2", "no_saved_state")]
        assert json.loads((batch / errors.COUNTS_JSON).read_text())["counts"] == {
            "0": {"adaptive": {"missed_question": 1}, "single": {"no_saved_state": 1}},
            "1": {"adaptive": {"no_saved_state": 1}}}
        md = (batch / "error_analysis.md").read_text()
        # every wrong run is still counted for its system, and the note says how many were not analysed
        assert "| adaptive | 2 | 1 | 1 |" in md and "| single | 1 | 0 | 1 |" in md
        assert "| missed_question | no_saved_state |" in md and "- `no_saved_state`:" in md
        assert "Note: 2 of the 3 wrong runs have no saved state" in md
        assert "2 of the 3 wrong runs have no saved state" in printed.out      # on stdout in both modes
        assert "2 of the 3 wrong runs have no saved state" in printed.err and "gone-1" not in printed.err
        assert ("| adaptive | readmission_30d_plain | 1 | no_saved_state | - |" in md) is per_run_shown
        if not per_run_shown:
            assert PLAIN.name not in printed.out + printed.err and "gone-1" not in printed.out
            assert "adaptive {'missed_question': 1, 'no_saved_state': 1}" in printed.out


def test_a_failure_on_a_heldout_batch_shows_no_details(tmp_path, runs, monkeypatch, capsys, caplog):
    _save_state(runs, "r1", None)

    def boom(folder):
        logging.getLogger("aces.query").warning("No valid rows found for the trigger event 'a_quoted_predicate'.")
        raise ValueError(f"hidden_spec.yaml of {folder.name}: a secret detail")

    monkeypatch.setattr(errors, "load_task", boom)
    batch = _write_batch(tmp_path / "heldout-x", [_row()])
    assert errors.main(_args(batch)) == 1
    printed = capsys.readouterr()
    assert "ValueError" in printed.err and "secret" not in printed.out + printed.err
    assert PLAIN.name not in printed.out + printed.err and "a_quoted_predicate" not in caplog.text
    assert sorted(p.name for p in batch.iterdir()) == ["scores.jsonl"]
    with pytest.raises(ValueError, match="a secret detail"):                 # asked for in full: shown in full
        errors.main(_args(batch, "--per-run"))
    with pytest.raises(ValueError, match="a secret detail"):                 # a dev batch always fails in full view
        errors.main([str(_write_batch(tmp_path / "dev-x", [_row()]))])
    assert "a_quoted_predicate" in caplog.text


# ---------------------------------------------------------------------------------------------- the full data

FULL = {"full_variant": "strict", "full_runs": True, "full_equal": False, "full_n_only_reference": "1-9",
        "full_n_only_config": 0, "full_n_label_differs": 12, "full_equal_s1": False, "full_n_only_reference_s1": 0,
        "full_n_only_config_s1": 0, "full_n_label_differs_s1": "1-9", "demo_status": "correct", "runs": True}


@pytest.mark.demo_data
def test_a_full_data_row_that_passes_every_hidden_patient_is_wrong_only_beyond_them():
    task = load_task(PLAIN)
    rec = errors.analyse_run(_row(**FULL), task, task.reference_yaml)     # the demo rows and every hidden patient agree
    assert rec["category"] == "full_data_only" and rec["causes"] == {} and rec["hidden_failed"] == 0
    assert (rec["full_variant"], rec["full_n_only_reference"], rec["full_n_only_config"],
            rec["full_n_label_differs"]) == ("strict", "1-9", 0, 12)
    assert (rec["status"], rec["demo_status"], rec["status_now"]) == ("runs_but_wrong", "correct", "correct")
    assert errors.stale_note([rec]) is None              # the status found again is the demo's: compared with it
    s1 = errors.analyse_run(_row(**dict(FULL, full_variant="s1", full_n_only_config_s1=4)), task, task.reference_yaml)
    assert (s1["full_n_only_reference"], s1["full_n_only_config"], s1["full_n_label_differs"]) == (0, "1-9", "1-9")
    # a config that does not run on the full data failed, although it runs on the demo
    gone = dict(FULL, runs=False, status="failed", full_runs=False, full_equal=None, full_n_only_reference=None)
    failed = errors.analyse_run(_row(**gone), task, task.reference_yaml)
    assert failed["category"] == "failed" and failed["causes"] == {} and failed["full_n_only_reference"] is None
    # a failing hidden patient still names the decision, on the full data as on the demo
    day30 = task.reference_yaml.replace(TARGET_EXCLUSIVE, TARGET_INCLUSIVE)
    assert errors.analyse_run(_row(**FULL), task, day30)["category"] == "missed_question"


@pytest.mark.demo_data
def test_main_on_a_full_data_folder_gives_the_banded_counts_per_run_and_counts_only_for_heldout(tmp_path, runs,
                                                                                               capsys):
    task = load_task(PLAIN)
    _save_state(runs, "r1", task.reference_yaml)
    _save_state(runs, "r2", task.reference_yaml.replace(TARGET_EXCLUSIVE, TARGET_INCLUSIVE))
    rows = [_row(**FULL), _row(run_id="r2", run_index=1, **dict(FULL, demo_status="runs_but_wrong")),
            _row(run_id="r3", run_index=2, **dict(FULL, status="correct", full_equal=True))]
    dev = _write_batch(tmp_path / "dev-x-full", rows, full=True)
    assert errors.main([str(dev)]) == 0
    printed = capsys.readouterr()
    md = (dev / ANALYSIS_MD).read_text()
    for text in (printed.out, md):
        assert "DEMO PREVIEW" not in text and "| System | Wrong runs | missed_question | full_data_only |" in text
        assert "| adaptive | 2 | 1 | 1 |" in text
        assert "| adaptive | readmission_30d_plain | 0 | full_data_only | - | 1-9 / 0 / 12 |" in text
    assert "rescore" not in printed.err                    # the full-data status is not compared with the demo's
    records = [json.loads(line) for line in (dev / errors.ANALYSIS_JSONL).read_text().splitlines()]
    assert [(r["category"], r["full_n_label_differs"], r["preview"]) for r in records] == [
        ("full_data_only", 12, None), ("missed_question", 12, None)]

    held = _locked(_write_batch(tmp_path / "heldout-full", rows, full=True))
    assert errors.main([str(held)]) == 0                   # scored on the full data: no --demo-preview needed
    printed = capsys.readouterr()
    md = (held / ANALYSIS_MD).read_text()
    counts = (held / errors.COUNTS_JSON).read_text()
    assert "adaptive {'missed_question': 1, 'full_data_only': 1}" in printed.out
    for text in (printed.out, md, counts):
        assert PLAIN.name not in text and "1-9 / 0 / 12" not in text and "DEMO PREVIEW" not in text
    assert json.loads(counts)["counts"] == {"0": {"adaptive": {"full_data_only": 1}},
                                            "1": {"adaptive": {"missed_question": 1}}}
    assert not (held / errors.ANALYSIS_JSONL).exists()     # the banded counts per run name the run: not here


ANALYSIS_MD = errors.ANALYSIS_MD


def test_a_full_data_record_says_where_the_scores_file_withholds_the_comparison():
    """The scores file writes no count of a comparison with a count from 1 to 9 (fullscore.linked_withheld): the
    record carries full_comparison_withheld and null counts, and the table says withheld; under S1 nothing is
    written, and the strict flag says nothing about it."""
    hidden = dict(FULL, full_n_only_reference=None, full_n_only_config=None, full_n_label_differs=None,
                  full_comparison_withheld=True)
    rec = errors.full_fields(hidden)
    assert rec["full_comparison_withheld"] is True
    assert (rec["full_n_only_reference"], rec["full_n_only_config"], rec["full_n_label_differs"]) == (None, None, None)
    assert errors._counts_cell(rec) == "withheld"
    shown = errors.full_fields(dict(FULL, full_n_only_reference=40, full_comparison_withheld=False))
    assert shown["full_comparison_withheld"] is False and errors._counts_cell(shown) == "40 / 0 / 12"
    s1 = errors.full_fields(dict(hidden, full_variant="s1", full_n_only_reference_s1=None, full_n_only_config_s1=None,
                                 full_n_label_differs_s1=None))
    assert s1["full_comparison_withheld"] is None and errors._counts_cell(s1) == "– / – / –"
    assert errors.full_fields({"status": "correct"}) == {}                    # a row scored on the demo data


def test_a_preview_is_stamped_at_the_top_of_what_it_writes_and_prints(tmp_path, runs, capsys):
    batch = _write_batch(tmp_path / "dev-x", [_row(run_id="gone")])
    assert errors.main([str(batch), "--allow-missing"]) == 0
    printed = capsys.readouterr()
    assert printed.out.startswith(fulldata.PREVIEW_STAMP + "\n")
    assert (batch / ANALYSIS_MD).read_text().startswith(fulldata.PREVIEW_STAMP + "\n")
    [line] = (batch / errors.ANALYSIS_JSONL).read_text().splitlines()
    rec = json.loads(line)
    assert list(rec)[0] == "preview" and rec["preview"] == fulldata.PREVIEW_STAMP
    assert rec["category"] == "no_saved_state"
    counts = json.loads((batch / errors.COUNTS_JSON).read_text())
    assert list(counts)[0] == "preview" and counts["preview"] == fulldata.PREVIEW_STAMP
    empty = _write_batch(tmp_path / "dev-y", [_row(status="correct")])
    assert errors.main([str(empty)]) == 0
    assert capsys.readouterr().out.startswith(fulldata.PREVIEW_STAMP + "\n")
    assert (empty / ANALYSIS_MD).read_text().startswith(fulldata.PREVIEW_STAMP + "\n")


def test_a_heldout_folder_not_scored_on_the_full_data_is_refused_without_demo_preview(tmp_path, runs, capsys):
    for batch in (_write_batch(tmp_path / "heldout-x", [_row(run_id="gone")]),
                  _write_batch(tmp_path / "formal-r1", [_row(run_id="gone")])):     # held-out as the rescoring saw it
        (batch / "rescore.json").write_text(json.dumps({"heldout": True, "task_root": None}))
        with pytest.raises(SystemExit):
            errors.main([str(batch), "--allow-missing"])
        err = capsys.readouterr().err
        assert "fullscore apply" in err and fulldata.PREVIEW_OPTION in err and PLAIN.name not in err
        assert sorted(p.name for p in batch.iterdir()) == ["rescore.json", "scores.jsonl"]
        assert errors.main([str(batch), "--allow-missing", fulldata.PREVIEW_OPTION]) == 0
        out = capsys.readouterr().out
        assert out.startswith(fulldata.PREVIEW_STAMP + "\n") and PLAIN.name not in out


def test_a_run_that_ended_in_a_system_failure_is_a_wrong_run(tmp_path, runs):
    # plan §9: incorrect whatever its last config earned; its category is failed (analyse_run) or, without a state,
    # it is still counted
    rows = [_row(run_id="gone", status="correct", failure_class="system_error"),
            _row(run_id="fine", status="correct", run_index=1, failure_class="complete")]
    assert [(r["run_id"], r["category"]) for r in errors.analyse_rows(rows, allow_missing=True)] == [
        ("gone", "no_saved_state")]


@pytest.mark.demo_data
def test_analyse_run_calls_a_system_failure_failed():
    task = load_task(PLAIN)
    rec = errors.analyse_run(_row(status="correct", failure_class="system_error"), task, task.reference_yaml)
    assert rec["category"] == "failed" and rec["causes"] == {} and rec["status_now"] == "correct"
    assert errors.stale_note([rec]) is None                # a system failure is not a stale row


# ------------------------------------------------------------------------------------- held-out: counts only

def _texts_outside_logs(batch) -> dict[str, str]:
    """Every file the analysis may have written into the batch folder, outside ``logs/``; its inputs left out."""
    return {str(p.relative_to(batch)): p.read_text() for p in sorted(batch.rglob("*"))
            if p.is_file() and errors.LOGS not in p.relative_to(batch).parts
            and p.name not in ("scores.jsonl", "rescore.json", "errors.jsonl", fulldata.PROVENANCE)}


def test_a_heldout_analysis_writes_no_task_id_outside_the_ignored_logs_folder(tmp_path, runs, capsys):
    """Hard rule 2: what may be committed from a held-out batch gives counts only. Every wrong run, with its task
    and its banded full-data counts, goes into ``logs/`` (``results/eval/*/logs/`` is in .gitignore), and only
    with --per-run."""
    no_rows = dict.fromkeys(("full_n_only_reference", "full_n_only_config", "full_n_label_differs"))
    rows = [_row(run_id="run-a1", **FULL), _row(run_id="run-s1", system="single", status="failed",
                                                  **dict(FULL, runs=False, full_runs=False, full_equal=None, **no_rows)),
            _row(run_id="run-f1", system="fixed", status="correct", **dict(FULL, full_equal=True))]
    held = _write_batch(tmp_path / "heldout-full", rows, full=True)
    secrets = (PLAIN.name, "run-a1", "run-s1")
    assert errors.main([str(held), "--allow-missing"]) == 0
    printed = capsys.readouterr()
    assert sorted(_texts_outside_logs(held)) == [errors.ANALYSIS_MD, errors.COUNTS_JSON]
    assert not (held / errors.LOGS).exists()                  # nothing per run unless asked for
    for text in [printed.out, printed.err, *_texts_outside_logs(held).values()]:
        assert not any(s in text for s in secrets)
    assert json.loads((held / errors.COUNTS_JSON).read_text())["counts"] == {
        "0": {"adaptive": {"no_saved_state": 1}, "single": {"no_saved_state": 1}}}

    assert errors.main([str(held), "--allow-missing", "--per-run"]) == 0       # asked for: for Howie's eyes
    printed = capsys.readouterr()
    assert printed.out.startswith(errors.HELDOUT_LINE + "\n\n## Errors: heldout-full")
    assert sorted(_texts_outside_logs(held)) == [errors.ANALYSIS_MD, errors.COUNTS_JSON]
    for text in _texts_outside_logs(held).values():
        assert not any(s in text for s in secrets)
    logs = held / errors.LOGS
    assert sorted(p.name for p in logs.iterdir()) == [errors.ANALYSIS_JSONL, errors.ANALYSIS_MD]
    assert (logs / errors.ANALYSIS_MD).read_text().startswith(errors.HELDOUT_LINE + "\n")
    records = [json.loads(line) for line in (logs / errors.ANALYSIS_JSONL).read_text().splitlines()]
    assert [(r["run_id"], r["full_n_only_reference"]) for r in records] == [("run-a1", "1-9"), ("run-s1", None)]
    # logs/ of a batch folder is where git does not look (CLAUDE.md hard rule 6; the batch runner's logs are there)
    assert "results/eval/*/logs/" in (REPO_ROOT / ".gitignore").read_text().splitlines()


def test_the_counts_name_no_run_and_add_up_per_run_index_system_and_category():
    records = [dict(errors.unanalysed(_row(run_id="g1")), run_index=0),
               {**errors.unanalysed(_row(run_id="g2", system="single")), "category": "missed_question",
                "causes": {"outcome.boundary": "missed_question", "cohort.sampling": "settled_wrong"}},
               {**errors.unanalysed(_row(run_id="g3", run_index=None)), "category": "full_data_only"},
               {**errors.unanalysed(_row(run_id="g4", run_index=2)), "category": "other",
                "causes": {"outcome.boundary": "missed_question"}}]
    counts = errors.counts_record(records, "heldout-full", True, None)
    assert list(counts)[0] == "preview" and counts["preview"] is None
    assert (counts["batch"], counts["heldout"], counts["n_wrong"]) == ("heldout-full", True, 4)
    assert counts["counts"] == {"0": {"adaptive": {"full_data_only": 1, "no_saved_state": 1},
                                      "single": {"missed_question": 1}},
                                "2": {"adaptive": {"other": 1}}}            # a row without a run index is run 0
    assert list(counts["counts"]["0"]["adaptive"]) == ["full_data_only", "no_saved_state"]     # CATEGORIES order
    assert counts["decision_points"] == [{"key": "outcome.boundary", "cause": "missed_question", "runs": 2},
                                         {"key": "cohort.sampling", "cause": "settled_wrong", "runs": 1}]
    assert counts["notes"] == [errors.missing_note(records)]
    assert not any(x in json.dumps(counts) for x in ("g1", "g2", "g3", "g4", PLAIN.name))


# ------------------------------------------------------------------------------------- the runs confirm counts

def test_a_crashed_cell_is_a_failed_run_whatever_its_config_and_needs_no_saved_state(tmp_path, runs):
    """Plan §9: a crashed cell (``crash_system``) counts as a failed, incorrect run. Confirm scores it from its saved
    state, or counts a placeholder without one (``confirm.crash_placeholder``); either way its category is failed,
    its config is not evaluated again (the scorer judged none), and a missing state stops nothing."""
    from clinforma.eval import confirm
    placeholder = confirm.crash_placeholder(("fixed", PLAIN.name, 0), "fixed", "dev")
    _save_state(runs, "crashed", "not a config")
    from_state = _row(run_id="crashed", system="fixed", status="failed", failure_class="crash_system",
                      scored_from_crash=True)
    assert errors.system_failure(placeholder) and errors.system_failure(from_state)
    records = errors.analyse_rows([placeholder, from_state])
    assert [(r["run_id"], r["system"], r["category"], r["status_now"]) for r in records] == [
        (None, "fixed", "failed", None), ("crashed", "fixed", "failed", None)]
    assert errors.stale_note(records) is None and errors.missing_note(records) is None


def test_without_a_run_that_confirm_counts_the_errors_say_so_and_give_the_selection(tmp_path, runs, capsys):
    """Plan §9: with no task that keeps a run index for all three systems, confirm counts no run. The batch has a
    wrong run, so the analysis says that no wrong run is among the runs confirm counts, not that the batch has none,
    and keeps the selection note, which says why (every task left out)."""
    rows = [_row(run_id="single-a", system="single", task_id="a", status="correct"),
            _row(run_id="fixed-b", system="fixed", task_id="b", status="correct"),
            _row(run_id="adaptive-c", system="adaptive", task_id="c")]          # wrong, but its task is left out
    batch = _write_batch(tmp_path / "dev-x", rows)
    assert errors.main([str(batch)]) == 0
    printed = capsys.readouterr().out
    md = (batch / errors.ANALYSIS_MD).read_text()
    assert "No wrong run among the runs confirm counts." in md and "No wrong run in this batch." not in md
    assert "Runs: The runs that confirm counts" in md and "3 tasks left out: a, b, c." in md
    assert "No wrong run among the runs confirm counts." in printed
    counts = json.loads((batch / errors.COUNTS_JSON).read_text())
    assert counts["n_wrong"] == 0 and (counts["selection"]["runs_counted"], counts["selection"]["left_out_tasks"]) == (
        0, 3)
    # every row counted (an ablation batch, or no selection at all): the batch itself has no wrong run
    assert "No wrong run in this batch." in errors.markdown([], "dev-y", True)
    assert "No wrong run in this batch." in errors.markdown([], "dev-y", True, selection={
        "computed": False, "reason": "the batch does not have one label per system single, fixed and adaptive"})


def test_errors_count_the_runs_confirm_counts(tmp_path, runs, capsys):
    """Plan §9: a task and run index pair without a cell of every system is out of the analysis, and so is a task
    that keeps no run index; a crashed cell counts as a failed run. error_counts.json records how many were left out
    (counts only), and error_analysis.md says so."""
    labs = ("single", "fixed", "adaptive")
    rows = [_row(run_id=f"{s}-a", system=s, status="correct") for s in labs]
    rows += [_row(run_id="single-b", system="single", task_id="b", status="correct"),
             _row(run_id="fixed-b", system="fixed", task_id="b")]                  # wrong, but its pair is dropped
    rows += [_row(run_id="single-c", system="single", task_id="c"),
             _row(run_id="adaptive-c", task_id="c", status="correct")]
    batch = _write_batch(tmp_path / "dev-x", rows)
    attempts = [{"label": "adaptive", "task_id": "b", "run_index": 0, "attempt": 1, "class": "infra"},
                {"label": "fixed", "task_id": "c", "run_index": 0, "attempt": 1, "class": "crash_system",
                 "run_id": "gone"}]
    (batch / "attempts.jsonl").write_text("".join(json.dumps(a) + "\n" for a in attempts))
    assert errors.main([str(batch), "--allow-missing"]) == 0
    capsys.readouterr()
    counts = json.loads((batch / errors.COUNTS_JSON).read_text())
    assert counts["n_wrong"] == 2
    assert counts["counts"] == {"0": {"fixed": {"failed": 1}, "single": {"no_saved_state": 1}}}
    sel = counts["selection"]
    assert (sel["runs"], sel["dropped_pairs"], sel["left_out_tasks"], sel["rows_dropped"]) == (1, 1, 1, 2)
    assert (sel["crash_from_state"], sel["crash_without_state"], sel["runs_counted"]) == (0, 1, 6)
    md = (batch / errors.ANALYSIS_MD).read_text()
    assert ("1 task and run index pair without a cell of every system dropped (2 rows): b run 0 (no cell for "
            "adaptive)") in md and "1 crashed cell counted as a failed run" in md
    records = [json.loads(line) for line in (batch / errors.ANALYSIS_JSONL).read_text().splitlines()]
    assert sorted((r["system"], r["task_id"], r["category"]) for r in records) == [
        ("fixed", "c", "failed"), ("single", "c", "no_saved_state")]
    # a held-out copy: the same counts, and no task named in what may be committed
    held = tmp_path / "heldout-x"
    shutil.copytree(batch, held)
    for p in (errors.ANALYSIS_MD, errors.COUNTS_JSON, errors.ANALYSIS_JSONL):
        (held / p).unlink()
    assert errors.main([str(held), "--allow-missing", fulldata.PREVIEW_OPTION]) == 0
    printed = capsys.readouterr()
    held_counts = json.loads((held / errors.COUNTS_JSON).read_text())
    assert held_counts["counts"] == counts["counts"] and held_counts["selection"]["dropped_pairs"] == 1
    assert "dropped" not in held_counts["selection"] and "left_out" not in held_counts["selection"]
    written = {k: v for k, v in _texts_outside_logs(held).items() if k != "attempts.jsonl"}       # an input
    assert sorted(written) == [errors.ANALYSIS_MD, errors.COUNTS_JSON]
    for text in [printed.out, printed.err, *written.values()]:
        assert " b run 0" not in text and '"b"' not in text and "single-c" not in text
