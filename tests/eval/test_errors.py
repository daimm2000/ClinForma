import json

import pytest

from clinforma.eval import errors
from clinforma.eval.check_task import load_task
from clinforma.paths import REPO_ROOT

PLAIN = REPO_ROOT / "eval" / "tasks" / "dev" / "readmission_30d_plain"
TARGET_EXCLUSIVE = "    start_inclusive: False\n    end_inclusive: False\n    label: admission"
TARGET_INCLUSIVE = "    start_inclusive: False\n    end_inclusive: True\n    label: admission"


def test_key_causes():
    causes = errors.key_causes({"outcome.boundary", "cohort.sampling", "codes.x"},
                               must_ask={"outcome.boundary", "cohort.sampling"}, asked={"cohort.sampling", "codes.x"})
    assert causes == {"outcome.boundary": "missed_question", "cohort.sampling": "answer_not_applied",
                      "codes.x": "answer_not_applied"}
    assert errors.key_causes({"outcome.window"}, must_ask=set(), asked=set()) == {"outcome.window": "settled_wrong"}
    # In the no-answers ablation an asked key got no answer, so its failure is not the system ignoring one.
    assert errors.key_causes({"outcome.boundary"}, must_ask={"outcome.boundary"}, asked={"outcome.boundary"},
                             answered=False) == {"outcome.boundary": "answer_withheld"}


def test_implicated_keys_prefers_single_probe_patients():
    probes = {1: {"a"}, 2: {"a", "b"}, 3: {"c", "d"}, 4: {"e"}}
    assert errors.implicated_keys([1, 2], probes) == ({"a"}, set())
    assert errors.implicated_keys([2], probes) == ({"a", "b"}, {"a", "b"})
    assert errors.implicated_keys([1, 3, 4], probes) == ({"a", "c", "d", "e"}, {"c", "d"})
    assert errors.implicated_keys([], probes) == (set(), set())


def test_run_category_priority():
    assert errors.run_category(False, {}, None, None) == "failed"
    mixed = {"a": "settled_wrong", "b": "answer_not_applied", "c": "missed_question"}
    assert errors.run_category(True, mixed, False, True) == "missed_question"
    assert errors.run_category(True, {"a": "settled_wrong"}, False, False) == "settled_wrong"
    assert errors.run_category(True, {}, True, False) == "demo_only"
    assert errors.run_category(True, {}, False, True) == "other"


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
    assert rec["demo_equal"] is True and rec["hidden_failed"] >= 1
    assert rec["causes"]["outcome.boundary"] == "missed_question" and rec["category"] == "missed_question"
    asked = errors.analyse_run(_row({"outcome.boundary": "outcome.boundary"}), task, day30_counts)
    assert asked["causes"]["outcome.boundary"] == "answer_not_applied" and asked["category"] == "answer_not_applied"
    withheld = errors.analyse_run(_row({"outcome.boundary": "outcome.boundary"}, user="no-answers"), task, day30_counts)
    assert withheld["causes"]["outcome.boundary"] == "answer_withheld" and withheld["category"] == "answer_withheld"
    assert errors.analyse_run(_row(), task, None)["category"] == "failed"
    assert errors.analyse_run(_row(), task, "not: [an aces config")["category"] == "failed"


@pytest.mark.demo_data
def test_main_writes_files_and_hides_heldout_details(tmp_path, monkeypatch, capsys):
    task = load_task(PLAIN)
    runs = tmp_path / "runs"
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(runs))
    for run_id, cfg in (("r1", task.reference_yaml.replace(TARGET_EXCLUSIVE, TARGET_INCLUSIVE)), ("r2", None)):
        (runs / run_id).mkdir(parents=True)
        (runs / run_id / "state.json").write_text(json.dumps({"final_config": cfg}))
    rows = [_row(), _row(run_id="r2", system="single", status="failed"), _row(run_id="r3", status="correct")]
    for name, per_run_shown in (("dev-x", True), ("heldout-x", False)):
        batch = tmp_path / name
        batch.mkdir()
        (batch / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        assert errors.main([str(batch)]) == 0
        out = capsys.readouterr().out
        assert ("readmission_30d_plain" in out) is per_run_shown
        records = [json.loads(line) for line in (batch / "errors.jsonl").read_text().splitlines()]
        assert sorted(r["category"] for r in records) == ["failed", "missed_question"]
        md = (batch / "errors.md").read_text()
        assert "| adaptive | 1 |" in md and "| single | 1 |" in md
        assert ("| adaptive | readmission_30d_plain |" in md) is per_run_shown
