"""The case-study renderer works on a saved run, with and without a score, and takes the run's status from a batch."""
import json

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
        (folder / fulldata.PROVENANCE).write_text("{}")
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


def test_a_batch_without_the_run_is_an_error(tmp_path, capsys):
    d = batch(tmp_path / "dev-x", [dict(ROW, run_id="another-run")])
    with pytest.raises(SystemExit):
        main([str(REPLAY), "--batch", str(d)])
    assert "has no score row of run" in capsys.readouterr().err
