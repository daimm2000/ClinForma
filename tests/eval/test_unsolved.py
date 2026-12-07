"""The tasks that no arm got right, kept and left out (``eval/unsolved.py``; post hoc, Howie, Dec 6)."""

import json

import pytest

from clinforma.eval import confirm, fulldata
from clinforma.eval import unsolved as us

S, X, A = "single", "fixed", "adaptive"


def row(label, task, correct=False, *, recall=None, tokens=100_000, task_set="dev", status=None, **kw):
    """A score row of run 0, as ``tests/eval/test_confirm.py`` builds them."""
    status = status or ("correct" if correct else "runs_but_wrong")
    return {"label": label, "system": label, "task_id": task, "run_index": 0, "status": status, "correct": correct,
            "runs": status != "failed", "recall": recall,
            "must_ask": ["k1", "k2", "k3"] if recall is not None else [], "tokens_spent": tokens, "audited": True,
            "pre_audit_status": status, "failure_class": None, "task_set": task_set, "usd_list": tokens / 1e6, **kw}


def rows_of(pattern, **kw):
    """Rows for {task: (single correct, fixed correct, adaptive correct)}."""
    return [row(lab, t, c, **kw) for t, cs in pattern.items() for lab, c in zip((S, X, A), cs)]


def folder(tmp_path, name, rows):
    d = tmp_path / name
    d.mkdir()
    (d / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    return d


# --- which tasks ------------------------------------------------------------------------------------------

def test_never_right_is_the_tasks_that_no_row_of_any_set_got_right():
    a = rows_of({"t1": (1, 0, 0), "t2": (0, 0, 0), "t3": (0, 0, 0)})
    b = rows_of({"t1": (0, 0, 0), "t2": (0, 0, 1), "t3": (0, 0, 0)})
    ablation = [row("single-notes", "t3", True), row("single-notes", "t1", False)]
    assert us.never_right([a]) == {"t2", "t3"}
    assert us.never_right([a, b]) == {"t3"}
    assert us.never_right([a, b, ablation]) == set()        # an ablation arm's right run counts too


# --- the two views ----------------------------------------------------------------------------------------

PATTERN = {"t1": (1, 1, 1), "t2": (0, 1, 1), "t3": (0, 0, 1), "t4": (0, 1, 0), "t5": (1, 1, 1),
           "t6": (0, 1, 1), "u1": (0, 0, 0), "u2": (0, 0, 0)}


def inputs(rows, coverage=None):
    return confirm.Inputs(rows, set(), set(), set(), coverage=coverage)


def test_leaving_out_tasks_every_system_got_wrong_keeps_p_and_every_paired_split():
    res = us.analyses_of(inputs(rows_of(PATTERN)), {"u1", "u2"})
    a, w = res["all"], res["without"]
    assert (a["n_tasks"], w["n_tasks"]) == (8, 6)
    assert a["paired"] == w["paired"] == {"adaptive vs single": [3, 0], "fixed vs single": [3, 0],
                                          "adaptive vs fixed": [1, 1]}
    for key in ("k", "p", "verdict", "split"):
        assert a["members"]["P"][key] == w["members"]["P"][key]
    assert a["members"]["P"]["estimate"] == pytest.approx(3 / 8)
    assert w["members"]["P"]["estimate"] == pytest.approx(3 / 6)      # only the denominator moves
    assert a["accuracy"][A] == {**a["accuracy"][A], "correct": 5, "n_tasks": 8}
    assert w["accuracy"][A]["correct"] == 5 and w["accuracy"][A]["n_tasks"] == 6


def test_leaving_them_out_can_change_h2_and_h3_which_are_not_correctness():
    """On the tasks every system got wrong the multi-agent systems may still ask better and spend other tokens."""
    rows = []
    for t, cs in PATTERN.items():
        for lab, c in zip((S, X, A), cs):
            rec = None if t in ("t1", "t5") else (0.0 if lab == S else 1.0)
            rows.append(row(lab, t, c, recall=rec, tokens=50_000 if lab == A else 100_000))
    res = us.analyses_of(inputs(rows), {"u1", "u2"})
    h2a, h2w = res["all"]["members"]["H2"], res["without"]["members"]["H2"]
    assert (h2a["k"], h2w["k"]) == (6, 4)                   # 6 underspecified tasks differ, then 4
    assert h2a["verdict"] != "not testable" and h2w["verdict"] == "not testable"
    assert h2a["splits"] == {X: [6, 0], A: [6, 0]}
    h3a, h3w = res["all"]["members"]["H3"], res["without"]["members"]["H3"]
    assert (h3a["k"], h3w["k"]) == (8, 6) and h3a["p"] < h3w["p"]
    assert h3a["ratio"] == pytest.approx(0.5)


def test_no_task_left_gives_no_second_view():
    res = us.analyses_of(inputs(rows_of({"u1": (0, 0, 0)})), {"u1"})
    assert res["without"] is None and res["all"]["n_tasks"] == 1


# --- the runs on those tasks ------------------------------------------------------------------------------

def test_profile_counts_where_the_runs_go_wrong():
    rs = [row(A, "u", demo_equal=True, hidden_pass=True, full_jaccard_keys=0.99, full_label_agreement=1.0),
          row(A, "u", demo_equal=True, hidden_pass=False, full_equal_alternatives=["k1"], full_jaccard_keys=0.9,
              full_label_agreement=0.98),
          row(A, "u", status="failed"),
          row(A, "u", full_equal_s1=True, full_jaccard_keys=0.95),
          row(A, "u", True, demo_equal=True, hidden_pass=True, full_equal_s1=True, full_jaccard_keys=1.0)]
    p = us.profile(rs)
    assert p == {"runs": 5, "correct": 1, "runs_but_wrong": 3, "failed": 1, "demo_equal": 3, "hidden_pass": 2,
                 "full_data_only": 1, "alternative": 1, "right_under_s1": 1, "jaccard_median": pytest.approx(0.97),
                 "label_agreement_median": pytest.approx(0.99)}
    assert us.profile([])["jaccard_median"] is None


def test_tokens_are_medians_on_the_two_groups_without_system_failures():
    rs = [row(A, "u1", tokens=10), row(A, "u2", tokens=30), row(A, "t1", tokens=100),
          row(A, "t2", tokens=999, failure_class="system_error"), row(S, "t1", tokens=7)]
    t = us.tokens(rs, {"u1", "u2"})
    assert t[A] == {"unsolved": 20, "other": 100}
    assert t[S] == {"unsolved": None, "other": 7}


# --- the files --------------------------------------------------------------------------------------------

def heldout_folders(tmp_path):
    v1 = folder(tmp_path, "heldout-v1", rows_of({"H01": (1, 0, 0), "H02": (0, 0, 0), "H03": (0, 1, 1)},
                                               task_set="heldout"))
    v2 = folder(tmp_path, "heldout-v2", rows_of({"H01": (1, 1, 0), "H02": (0, 0, 0), "H03": (0, 1, 1)},
                                               task_set="heldout"))
    abl = folder(tmp_path, "heldout-abl", [row("single-x", t, False, task_set="heldout") for t in ("H01", "H02", "H03")])
    return v1, v2, abl


def test_the_files_of_a_heldout_batch_name_no_task_and_say_they_are_post_hoc(tmp_path, capsys):
    v1, v2, abl = heldout_folders(tmp_path)
    assert us.main([str(v2), "--versions", str(v1), "--also", str(abl), "--demo-preview"]) == 0
    md = (v2 / "unsolved.md").read_text()
    js = json.loads((v2 / "unsolved.json").read_text())
    out = capsys.readouterr().out
    for text in (md, json.dumps(js), out):
        assert not any(t in text for t in ("H01", "H02", "H03"))
    assert md.startswith(fulldata.PREVIEW_STAMP) and js["preview"] == fulldata.PREVIEW_STAMP
    assert us.POST_HOC in md and js["post_hoc"] == us.POST_HOC
    assert js["n_unsolved"] == 1 and js["versions"] == ["heldout-v2", "heldout-v1"] and js["also"] == ["heldout-abl"]
    assert js["views"]["without"]["accuracy"][X] == {**js["views"]["without"]["accuracy"][X], "correct": 2,
                                                     "n_tasks": 2}
    assert js["profile"]["versions"]["all"]["runs"] == 6        # 2 versions x 3 systems x 1 task; not the ablation


def test_a_heldout_folder_not_scored_on_the_full_data_is_refused_without_demo_preview(tmp_path, capsys):
    v1, v2, _ = heldout_folders(tmp_path)
    assert us.main([str(v2), "--versions", str(v1)]) == 3
    assert "refused" in capsys.readouterr().err
    assert not (v2 / "unsolved.md").exists()


def test_a_folder_with_other_tasks_is_refused_by_counts(tmp_path, capsys):
    v1, v2, _ = heldout_folders(tmp_path)
    other = folder(tmp_path, "heldout-other", rows_of({"H01": (0, 0, 0), "H09": (0, 0, 0)}, task_set="heldout"))
    assert us.main([str(v2), "--versions", str(v1), str(other), "--demo-preview"]) == 2
    err = capsys.readouterr().err
    assert "1 tasks that heldout-v2 does not hold and lacks 2 of its 3" in err and "H09" not in err


def test_a_dev_batch_is_written_into_out_with_its_stamp(tmp_path):
    v = folder(tmp_path, "dev-x", rows_of({"t1": (1, 1, 1), "t2": (0, 0, 0)}))
    out = tmp_path / "out"
    assert us.main([str(v), "--out", str(out)]) == 0
    md = (out / "unsolved.md").read_text()
    assert md.startswith(fulldata.PREVIEW_STAMP) and "| all 2 tasks | without the 1 |" in md
