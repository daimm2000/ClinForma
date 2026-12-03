"""The case-study renderer works on a saved run, with and without a score."""
from clinforma.eval.case_study import case_study_md, load_run, main
from clinforma.paths import REPO_ROOT

REPLAY = REPO_ROOT / "demo" / "replays" / "hf_adaptive"


def test_case_study_of_the_saved_demo_run(capsys, tmp_path):
    state, events, score = load_run(REPLAY)
    assert score is None
    md = case_study_md(state, events, title="HF demo")
    assert md.startswith("## HF demo\n")
    for part in ("**Request.** Predict 30-day readmission", "**Triage.** Open decisions:", "**Questions asked.**",
                 "| 1 | planner | `cohort.sampling` |", "**Spec: who decided what.**", "- Round 1: 7/8 patients pass.",
                 "  - Patient #4 (cohort.inclusion.adult):", "- Round 2: 8/8 patients pass."):
        assert part in md, part
    out = tmp_path / "cs.md"
    main([str(REPLAY), "--out", str(out)])
    assert out.read_text() == capsys.readouterr().out.rstrip("\n") + "\n"


def test_case_study_score_section_hides_details_unless_asked():
    state, events, _ = load_run(REPLAY)
    score = {"status": "correct", "demo_rows": 81, "demo_positive": 21, "ref_rows": 81, "ref_positive": 21,
             "demo_equal": True, "hidden_failed": 0, "must_ask": ["outcome.boundary"], "asked": ["outcome.boundary"],
             "recall": 1.0, "precision": 1.0, "pre_audit_correct": True, "repair_rounds": 1, "tokens": 1000,
             "calls": 9, "seconds": 70, "details": {"hidden_diffs": {"9000001": "secret"}}}
    md = case_study_md(state, events, score)
    assert "**correct**" in md and "81 rows, 21 positive (reference 81, 21)" in md and "secret" not in md
    assert "secret" in case_study_md(state, events, score, details=True)
