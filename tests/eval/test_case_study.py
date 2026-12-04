"""The case-study renderer works on a saved run, with and without a score, and takes the run's status from a batch."""
import json
import shutil

import pytest

from clinforma.eval import fulldata
from clinforma.eval.case_study import HELDOUT_LINE, case_study_md, load_run, main
from clinforma.paths import REPO_ROOT

REPLAY = REPO_ROOT / "demo" / "replays" / "hf_adaptive"
RUN_ID = "20261203-125108-adaptive-adhoc-r320268-985c"
STAMPED = fulldata.PREVIEW_STAMP + "\n\n"


def test_case_study_of_the_saved_demo_run(capsys, tmp_path):
    state, events, score = load_run(REPLAY)
    assert score is None and state.run_id == RUN_ID
    md = case_study_md(state, events, title="HF demo")
    assert md.startswith(STAMPED + "## HF demo\n")                 # no batch: a demo preview (analysis plan §3)
    assert f"Run `{RUN_ID}`: **done**, not scored (demo preview; stopped: audit_pass)." in md
    for part in ("**Request.** Predict 30-day readmission", "**Triage.** Open decisions:", "**Questions asked.**",
                 "| 1 | planner | `cohort.sampling` |", "**Spec: who decided what.**", "- Round 1: 7/8 patients pass.",
                 "  - Patient #4 (cohort.inclusion.adult):", "- Round 2: 8/8 patients pass."):
        assert part in md, part
    out = tmp_path / "cs.md"
    main([str(REPLAY), "--out", str(out)])
    assert out.read_text() == capsys.readouterr().out.rstrip("\n") + "\n"
    assert out.read_text().startswith(STAMPED)


def test_case_study_score_section_hides_details_unless_asked():
    state, events, _ = load_run(REPLAY)
    score = {"status": "correct", "demo_rows": 81, "demo_positive": 21, "ref_rows": 81, "ref_positive": 21,
             "demo_equal": True, "hidden_failed": 0, "must_ask": ["outcome.boundary"], "asked": ["outcome.boundary"],
             "recall": 1.0, "precision": 1.0, "pre_audit_correct": True, "repair_rounds": 1, "tokens": 1000,
             "calls": 9, "seconds": 70, "details": {"hidden_diffs": {"9000001": "secret"}}}
    md = case_study_md(state, events, score)
    assert "**correct**" in md and "81 rows, 21 positive (reference 81, 21)" in md and "secret" not in md
    assert "(must-ask answers received (key-matched): 1.0; precision: 1.0)" in md       # plan §14's name
    # no batch: the run's own score, made on the demo data, and it says so
    assert "- On the demo data and the hidden patients, before the audit the config was right; repair rounds: 1." in md
    assert "secret" in case_study_md(state, events, score, details=True)


# ---------------------------------------------------------------------------------------------- --batch

ROW = {"run_id": RUN_ID, "system": "adaptive", "label": "adaptive", "task_id": "hf_demo", "task_set": "dev",
       "run_index": 0, "status": "runs_but_wrong", "correct": False, "runs": True}
FULL = {"full_variant": "strict", "full_runs": True, "full_equal": False, "full_n_only_reference": "1-9",
        "full_n_only_config": 0, "full_n_label_differs": 12, "demo_status": "correct"}


def batch(folder, rows, full=False):
    folder.mkdir()
    (folder / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    if full:
        (folder / fulldata.PROVENANCE).write_text(json.dumps({"scores": {"dataset": fulldata.FULL_BUILD}}))
    return folder


def test_the_status_comes_from_the_row_of_a_preview_batch(tmp_path, capsys):
    other = dict(ROW, run_id="another-run", status="correct", correct=True)
    d = batch(tmp_path / "dev-x", [other, ROW])
    main([str(REPLAY), "--batch", str(d)])
    md = capsys.readouterr().out
    assert md.startswith(STAMPED) and HELDOUT_LINE not in md
    assert f"Run `{RUN_ID}`: **runs_but_wrong** on the demo data and the hidden patients (demo preview;" in md
    failed = batch(tmp_path / "dev-y", [dict(ROW, status="correct", correct=True, failure_class="system_error")])
    main([str(REPLAY), "--batch", str(failed)])
    assert "**failed (system failure)**" in capsys.readouterr().out          # analysis plan §9


def test_a_batch_scored_on_the_full_data_gives_the_full_data_status_and_no_stamp(tmp_path, capsys):
    d = batch(tmp_path / "dev-full", [dict(ROW, **FULL)], full=True)
    main([str(REPLAY), "--batch", str(d), "--title", "HF"])
    md = capsys.readouterr().out
    assert md.startswith("## HF\n") and "DEMO PREVIEW" not in md and "demo preview" not in md
    assert f"Run `{RUN_ID}`: **runs_but_wrong** on full MIMIC-IV and the hidden patients (stopped:" in md
    assert ("- Full MIMIC-IV (strict): the final config runs: True; rows equal to the reference's: False; rows only "
            "the reference has: 1-9, only the config: 0, same key with another label: 12.") in md
    assert "on the demo data: correct" in md


def test_the_full_data_line_bands_small_counts_and_gives_the_counts_of_the_row_s_variant(tmp_path, capsys):
    # a count from 1 to 9 is shown as "1-9" whatever the row holds (a disclosure control); a row scored under s1
    # gives its s1 verdict and counts
    strict = batch(tmp_path / "dev-strict", [dict(ROW, **dict(FULL, full_n_only_reference=3))], full=True)
    main([str(REPLAY), "--batch", str(strict)])
    assert "rows only the reference has: 1-9, only the config: 0, same key with another label: 12." in \
        capsys.readouterr().out
    s1 = dict(ROW, **dict(FULL, full_variant="s1", full_equal_s1=True, full_n_only_reference_s1=0,
                          full_n_only_config_s1=5, full_n_label_differs_s1=40))
    main([str(REPLAY), "--batch", str(batch(tmp_path / "dev-s1", [s1], full=True))])
    assert ("- Full MIMIC-IV (s1): the final config runs: True; rows equal to the reference's: True; rows only the "
            "reference has: 0, only the config: 1-9, same key with another label: 40.") in capsys.readouterr().out


def test_the_full_data_line_says_withheld_where_the_scores_file_withholds_the_comparison(tmp_path, capsys):
    """The scores file writes no count of a comparison with a count from 1 to 9 (fullscore.linked_withheld), and
    none under S1: the line says withheld, or not written."""
    hidden = dict(ROW, **dict(FULL, full_n_only_reference=None, full_n_only_config=None, full_n_label_differs=None,
                              full_comparison_withheld=True))
    main([str(REPLAY), "--batch", str(batch(tmp_path / "dev-hidden", [hidden], full=True))])
    assert ("rows only the reference has: withheld, only the config: withheld, same key with another label: "
            "withheld.") in capsys.readouterr().out
    s1 = dict(ROW, **dict(FULL, full_variant="s1", full_equal_s1=False, full_comparison_withheld=False))
    main([str(REPLAY), "--batch", str(batch(tmp_path / "dev-s1-new", [s1], full=True))])
    assert ("- Full MIMIC-IV (s1): the final config runs: True; rows equal to the reference's: False; rows only the "
            "reference has: not written, only the config: not written, same key with another label: not "
            "written.") in capsys.readouterr().out


def _provenance(folder, **info):
    """Add ``info`` to the fullscore.json of a folder that ``batch`` wrote with ``full=True``."""
    path = folder / fulldata.PROVENANCE
    path.write_text(json.dumps({**json.loads(path.read_text()), **info}))
    return folder


def test_a_folder_from_partial_scores_shows_its_stamp_and_a_pending_run_as_pending(tmp_path, capsys):
    """fullscore apply over a partial scores file (review G1, rigid rule d): the statuses are the full data's, a
    pending run is pending, and the case study starts with the partial stamp, not the demo preview's."""
    pending = dict(ROW, **dict(FULL, status="failed", runs=False, full_runs=None, full_equal=None, full_pending=True))
    d = _provenance(batch(tmp_path / "dev-partial", [pending], full=True), partial=True,
                    pending={"rows": 1, "alternatives": 0, "runs": []})
    main([str(REPLAY), "--batch", str(d)])
    md = capsys.readouterr().out
    assert md.startswith(fulldata.PARTIAL_STAMP + "\nPending rows: 1;") and "demo preview" not in md
    assert (f"Run `{RUN_ID}`: **pending on the full data (its labels job waits for the repeat; counted as failed)** "
            "on full MIMIC-IV and the hidden patients") in md


def test_a_full_data_folder_with_steps_beyond_the_plan_says_so_first_and_stays_a_result(tmp_path, capsys):
    d = _provenance(batch(tmp_path / "dev-beyond", [dict(ROW, **FULL)], full=True),
                    beyond_plan=["compare ran with --attempt 3"])
    main([str(REPLAY), "--batch", str(d)])
    md = capsys.readouterr().out
    assert md.startswith(fulldata.BEYOND_PLAN_STAMP + "\n- compare ran with --attempt 3\n\n## ")
    assert "demo preview" not in md and "**runs_but_wrong** on full MIMIC-IV and the hidden patients" in md
    assert "- Full MIMIC-IV (strict): the final config runs: True" in md


AUDITED = {"audited": True, "pre_audit_status": "runs_but_wrong", "pre_audit_correct": False, "repaired": True,
           "regressed": False, "repair_rounds": 1}


def scored_copy(tmp_path, **score):
    """The saved run with a score.json of its own, made on the demo data."""
    run = tmp_path / "run"
    shutil.copytree(REPLAY, run)
    (run / "score.json").write_text(json.dumps({"status": "correct", "demo_rows": 81, "demo_positive": 21,
                                                "ref_rows": 81, "ref_positive": 21, "demo_equal": True,
                                                "hidden_failed": 0, "repair_rounds": 1, **score}))
    return run


def test_the_audit_line_of_a_full_data_batch_is_the_full_data_s_and_the_demo_s_is_labelled(tmp_path, capsys):
    # review C-B: right on the demo data before the audit, wrong on the full data before it and repaired (the
    # repaired case of plan §13 is picked by the full-data fields), and the case study must not say "right"
    run = scored_copy(tmp_path, pre_audit_correct=True)
    row = {**ROW, **FULL, **AUDITED, "status": "correct", "correct": True, "full_equal": True,
           "demo_pre_audit_status": "correct", "demo_status": "correct"}
    d = batch(tmp_path / "dev-full", [row], full=True)
    main([str(run), "--batch", str(d)])
    md = capsys.readouterr().out
    assert ("- The audit, on full MIMIC-IV and the hidden patients: before it the config was runs but wrong, after it "
            "correct (repaired); repair rounds: 1. On the demo data: correct before it, correct after it.") in md
    assert "the config was right" not in md and "Before the audit" not in md
    assert "- Demo data: 81 rows, 21 positive (reference 81, 21); rows equal: True." in md


def test_the_audit_line_of_a_preview_batch_is_the_row_s(tmp_path, capsys):
    run = scored_copy(tmp_path, pre_audit_correct=True)          # an older score.json: the row is what counts
    d = batch(tmp_path / "dev-x", [{**ROW, **AUDITED, "repaired": False}])
    main([str(run), "--batch", str(d)])
    md = capsys.readouterr().out
    assert ("- The audit, on the demo data and the hidden patients: before it the config was runs but wrong, after "
            "it runs but wrong; repair rounds: 1.") in md
    assert "the config was right" not in md
    never = batch(tmp_path / "dev-y", [dict(ROW, audited=False, pre_audit_status="runs_but_wrong")])
    main([str(REPLAY), "--batch", str(never)])                   # no score.json: the row still gives the line
    assert "- Not audited: the final config is the config it had before any audit." in capsys.readouterr().out


def test_a_heldout_batch_not_scored_on_the_full_data_is_refused_unless_a_preview_is_asked_for(tmp_path, capsys):
    d = batch(tmp_path / "heldout-x", [dict(ROW, task_set="heldout")])
    with pytest.raises(SystemExit):
        main([str(REPLAY), "--batch", str(d)])
    err = capsys.readouterr().err
    assert "fullscore apply" in err and fulldata.PREVIEW_OPTION in err
    out = tmp_path / "cs.md"
    main([str(REPLAY), "--batch", str(d), fulldata.PREVIEW_OPTION, "--out", str(out)])
    assert capsys.readouterr().out.rstrip("\n") + "\n" == out.read_text()
    md = out.read_text()
    assert md.startswith(HELDOUT_LINE + "\n\n" + STAMPED) and HELDOUT_LINE.startswith("For Howie's eyes:")
    full = batch(tmp_path / "heldout-full", [dict(ROW, task_set="heldout", **FULL)], full=True)
    main([str(REPLAY), "--batch", str(full)])
    md = capsys.readouterr().out
    assert md.startswith(HELDOUT_LINE + "\n\n## ") and "DEMO PREVIEW" not in md


def heldout_three_runs(tmp_path, name, run_index=0):
    """A held-out batch scored on the full data, whose task set is a scratch folder (hard rule 2), with run indices 0
    to 2: the saved run's row at ``run_index`` and two other runs at the other run indices."""
    held = str(tmp_path / "heldout")
    others = [i for i in range(3) if i != run_index]
    rows = [dict(ROW, task_set=held, run_index=run_index, **FULL)]
    rows += [dict(ROW, run_id=f"another-run-{i}", task_set=held, run_index=i, **FULL) for i in others]
    return batch(tmp_path / name, rows, full=True)


def test_a_heldout_batch_with_later_runs_waits_for_the_lock(tmp_path, capsys):
    # plan §2: until the lock their score rows are not read; refused before the run's row is looked up
    d = heldout_three_runs(tmp_path, "heldout-full")
    out = tmp_path / "cs.md"
    with pytest.raises(SystemExit) as stop:
        main([str(REPLAY), "--batch", str(d), "--out", str(out)])
    assert stop.value.code == 2
    err = capsys.readouterr().err
    assert "not locked yet" in err and "python -m clinforma.eval.lock" in err
    assert not out.exists()


def test_a_locked_heldout_batch_gives_the_rows_below_r_only(tmp_path, capsys):
    d = heldout_three_runs(tmp_path, "heldout-full")
    (d / "lock.json").write_text(json.dumps({"locked_at": "2026-12-10T08:00:00-05:00", "R": 2}))
    main([str(REPLAY), "--batch", str(d)])
    assert f"Run `{RUN_ID}`: **runs_but_wrong** on full MIMIC-IV" in capsys.readouterr().out
    late = heldout_three_runs(tmp_path, "heldout-late-full", run_index=2)      # the run's own row is at R
    (late / "lock.json").write_text(json.dumps({"locked_at": "2026-12-10T08:00:00-05:00", "R": 2}))
    with pytest.raises(SystemExit):
        main([str(REPLAY), "--batch", str(late)])
    assert "run indices of 2 or more are not used (analysis plan §2)" in capsys.readouterr().err


def test_a_batch_without_the_run_is_an_error(tmp_path, capsys):
    d = batch(tmp_path / "dev-x", [dict(ROW, run_id="another-run")])
    with pytest.raises(SystemExit):
        main([str(REPLAY), "--batch", str(d)])
    assert "has no score row of run" in capsys.readouterr().err
