import shutil
from pathlib import Path

import pytest
import yaml

from clinforma.eval.check_task import check_task, load_task
from clinforma.eval.decisions import answers_must_ask, carriers, carries, received_must_ask
from clinforma.eval.scorer import clarification
from clinforma.paths import REPO_ROOT
from clinforma.spec import HiddenSpec

DEV = REPO_ROOT / "eval" / "tasks" / "dev"

EARLY = "Stays that end before the 24-hour prediction time are left out."


def _hidden(**notes) -> HiddenSpec:
    return HiddenSpec.model_validate({"task_id": "t", "fields": {k: {"value": "v", "note": n} for k, n in notes.items()}})


HIDDEN = _hidden(**{
    "cohort.exclusion.early_exit": EARLY,
    "timing.gap": "There is no gap between the prediction time and the outcome window.  " + EARLY.upper(),
    "outcome.censoring": "A stay that ends before the window closes without a death is a negative.",
    "outcome.boundary": "Day 30 counts.",
})


def test_carries_ignores_case_spacing_and_the_final_stop():
    assert carries(EARLY, EARLY)
    assert carries("There is no gap.   stays that end before the 24-hour  prediction time are left out", EARLY)
    assert not carries("Stays that end before the 48-hour prediction time are left out.", EARLY)
    assert not carries("anything", "") and not carries("anything", " . ")


def test_carries_needs_whole_words():
    assert carries("So day 30 counts, and day 31 does not.", "Day 30 counts.")
    assert not carries("A holiday 30 counts as a visit.", "Day 30 counts.")
    assert not carries("Day 30 countss.", "Day 30 counts.")


def test_carriers_lists_the_key_first_then_the_other_keys():
    assert carriers(HIDDEN, "cohort.exclusion.early_exit") == ["cohort.exclusion.early_exit", "timing.gap"]
    assert carriers(HIDDEN, "timing.gap") == ["timing.gap"]          # the longer note is not inside the shorter one
    assert carriers(HIDDEN, "outcome.boundary") == ["outcome.boundary"]
    assert carriers(HIDDEN, "codes.unknown") == []


def test_a_must_ask_decision_is_received_under_any_key_that_carries_it():
    must = ["cohort.exclusion.early_exit", "outcome.boundary"]
    assert received_must_ask(HIDDEN, must, ["timing.gap", None]) == ["cohort.exclusion.early_exit"]
    assert received_must_ask(HIDDEN, must, ["cohort.exclusion.early_exit", "outcome.boundary"]) == must
    assert received_must_ask(HIDDEN, must, ["outcome.censoring", None]) == []
    assert answers_must_ask(HIDDEN, must, "timing.gap") and answers_must_ask(HIDDEN, must, "outcome.boundary")
    assert not answers_must_ask(HIDDEN, must, "outcome.censoring") and not answers_must_ask(HIDDEN, must, None)
    # the other direction does not hold: asking only about the exclusion does not deliver the gap's own answer
    assert received_must_ask(HIDDEN, ["timing.gap"], ["cohort.exclusion.early_exit"]) == []


def _icu_with_duplicate(tmp_path: Path) -> Path:
    """The dev ICU task with its gap decision also filed under an exclusion key (what authors are asked to do)."""
    t = tmp_path / "meds_dev_mortality_in_icu"
    shutil.copytree(DEV / "meds_dev_mortality_in_icu", t)
    spec = yaml.safe_load((t / "hidden_spec.yaml").read_text())
    gap = spec["fields"]["timing.gap"]
    spec["fields"]["cohort.exclusion.early_exit"] = {
        "value": "Same decision as timing.gap: " + str(gap["value"]), "note": gap["note"],
        "aliases": ["early_end", "early_death", "left_before_prediction"]}
    (t / "hidden_spec.yaml").write_text(yaml.safe_dump(spec, sort_keys=False))
    return t


def test_recall_and_precision_follow_the_answer_not_the_key(tmp_path):
    plain = load_task(DEV / "meds_dev_mortality_in_icu")
    dup = load_task(_icu_with_duplicate(tmp_path))
    assert [m.key for m in dup.must_ask] == [m.key for m in plain.must_ask]      # must_ask is unchanged
    asked = ["cohort.exclusion.early_death_or_discharge"]
    # without the duplicate the question matches nothing: no credit (the dev artifact)
    matched, recall, precision = clarification(plain, asked)
    assert matched == {asked[0]: None} and recall == 0.0 and precision == 0.0
    # with the same note under the exclusion key the question is answered and credited
    matched, recall, precision = clarification(dup, asked)
    assert matched == {asked[0]: "cohort.exclusion.early_exit"}
    assert recall == 1 / len(dup.must_ask) and precision == 1.0
    # a question under the gap key scores the same in both versions
    assert clarification(plain, ["timing.gap"])[1:] == clarification(dup, ["timing.gap"])[1:] == (1 / len(plain.must_ask), 1.0)
    # asking under both keys does not count the decision twice
    assert clarification(dup, ["timing.gap", asked[0]])[1] == 1 / len(dup.must_ask)


@pytest.mark.demo_data
def test_check_task_reports_the_other_keys(tmp_path):
    rep = check_task(_icu_with_duplicate(tmp_path), run_mutation=False)
    assert rep.ok, rep.to_text()
    assert rep.also_answered_under["timing.gap"] == ["cohort.exclusion.early_exit"]
    assert "must-ask timing.gap: also answered under cohort.exclusion.early_exit" in rep.to_text()
    assert "must-ask cohort.sampling: also answered under (no other key)" in rep.to_text()


def test_dev_tasks_have_one_key_per_must_ask_decision():
    """So the dev scores of the four tasks of Dec 3-4 are the same under the brief's key-based definition and under
    this one. The MEDS-DEV tasks of Dec 5 may file one decision under several keys, as held-out tasks may."""
    original = ("hf_readmission_30d", "meds_dev_hyponatremia", "meds_dev_mortality_in_icu", "readmission_30d_plain")
    for folder in sorted(p for p in DEV.iterdir() if p.is_dir() and p.name in original):
        task = load_task(folder)
        for m in task.must_ask:
            assert carriers(task.hidden_spec, m.key) == [m.key], (folder.name, m.key)
