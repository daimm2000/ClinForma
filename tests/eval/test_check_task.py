import shutil
from pathlib import Path

import pytest
import yaml

from clinforma.eval.check_task import check_task, load_task, main
from clinforma.paths import REPO_ROOT

DEV = REPO_ROOT / "eval" / "tasks" / "dev"
DEV_TASKS = sorted(p.name for p in DEV.iterdir() if p.is_dir())


def _copy(tmp_path: Path, task: str) -> Path:
    dst = tmp_path / task
    shutil.copytree(DEV / task, dst)
    return dst


def _edit_yaml(path: Path, fn) -> None:
    data = yaml.safe_load(path.read_text())
    fn(data)
    path.write_text(yaml.safe_dump(data, sort_keys=False))


@pytest.mark.demo_data
@pytest.mark.parametrize("task", DEV_TASKS)
def test_dev_tasks_pass(task):
    rep = check_task(DEV / task)
    assert rep.ok, rep.to_text()
    assert rep.n_mutants > 0 and not rep.surviving_mutants
    assert rep.demo_rows and 0 < rep.demo_positives < rep.demo_rows
    # every must-ask decision has its other answer on file, and that answer changes a hidden patient's rows
    assert set(rep.other_answers) == {m.key for m in load_task(DEV / task).must_ask}
    assert all(o["hidden_changed"] for o in rep.other_answers.values())
    assert not rep.late_code_windows and not any("alternatives/" in w for w in rep.warnings), rep.warnings


def test_load_task_reports_missing_files(tmp_path):
    t = _copy(tmp_path, "hf_readmission_30d")
    (t / "notes.md").unlink()
    with pytest.raises(ValueError, match="missing notes.md"):
        load_task(t)
    rep = check_task(t)
    assert not rep.ok and "missing notes.md" in rep.errors[0]


def test_must_ask_key_must_be_in_hidden_spec(tmp_path):
    t = _copy(tmp_path, "hf_readmission_30d")
    _edit_yaml(t / "must_ask.yaml", lambda d: d.append({"key": "codes.diabetes", "answer": "E11 only"}))
    rep = check_task(t, run_mutation=False)
    assert not rep.ok
    assert any("codes.diabetes" in e for e in rep.errors)


def test_fixed_key_aliases_rejected(tmp_path):
    t = _copy(tmp_path, "hf_readmission_30d")
    _edit_yaml(t / "hidden_spec.yaml", lambda d: d["fields"]["outcome.boundary"].update(aliases=["day30"]))
    rep = check_task(t, run_mutation=False)
    assert not rep.ok and "aliases are only used for parametric keys" in rep.errors[0]


@pytest.mark.demo_data
def test_unknown_code_fails(tmp_path):
    t = _copy(tmp_path, "hf_readmission_30d")

    def add_bad_code(d):
        d["patients"][0]["events"].append({"time": "2151-01-01 00:00", "code": "LAB//RESULT//NOT_A_CODE"})
    _edit_yaml(t / "timelines.yaml", add_bad_code)
    rep = check_task(t, run_mutation=False)
    assert any("LAB//RESULT//NOT_A_CODE" in e for e in rep.errors)


@pytest.mark.demo_data
def test_wrong_expected_label_fails(tmp_path):
    t = _copy(tmp_path, "hf_readmission_30d")

    def flip(d):
        p = next(p for p in d["patients"] if p["expected"])
        p["expected"][0]["label"] = not p["expected"][0]["label"]
    _edit_yaml(t / "timelines.yaml", flip)
    rep = check_task(t, run_mutation=False)
    assert not rep.ok
    assert rep.timeline_mismatches and "wrong label" in next(iter(rep.timeline_mismatches.values()))


@pytest.mark.demo_data
def test_surviving_mutants_fail_unless_waived(tmp_path):
    t = _copy(tmp_path, "meds_dev_mortality_in_icu")
    (t / "mutation_waivers.yaml").unlink()
    rep = check_task(t)
    assert not rep.ok
    assert len(rep.surviving_mutants) == 3
    assert any(s.startswith("drop_has:windows.gap.has.icu_admission") for s in rep.surviving_mutants)
    # removing a patient that pins the gap end lets one more mutant survive
    shutil.copy(DEV / "meds_dev_mortality_in_icu" / "mutation_waivers.yaml", t / "mutation_waivers.yaml")
    _edit_yaml(t / "timelines.yaml", lambda d: d.update(patients=[p for p in d["patients"] if p["subject_id"] != 9000206]))
    rep = check_task(t)
    assert [s.split()[0] for s in rep.surviving_mutants] == ["shift_duration:windows.gap.end#0+1"]


@pytest.mark.demo_data
def test_cli_exit_codes(tmp_path, capsys):
    assert main([str(DEV / "meds_dev_mortality_in_icu"), "--no-mutation"]) == 0
    t = _copy(tmp_path, "hf_readmission_30d")
    (t / "request.md").write_text("  \n")
    assert main([str(t), "--no-mutation"]) == 1
    assert "request.md is empty" in capsys.readouterr().out


@pytest.mark.demo_data
def test_a_waiver_must_leave_the_demo_rows_unchanged(tmp_path):
    """Waiving a mutant that changes real patients' rows is refused, even when no hidden patient catches it."""
    from clinforma.eval.compare import per_patient_diffs
    from clinforma.eval.mutation import mutants
    from clinforma.spec import Timelines
    from clinforma.tools.aces_runner import run_aces_df
    from clinforma.tools.timelines import build_timeline

    t = _copy(tmp_path, "hf_readmission_30d")
    mutant = next(m for m in mutants((t / "reference.yaml").read_text()) if m.id == "drop_has:windows.hf_history.has.heart_failure")
    # drop the hidden patients that catch this mutant, so that it survives on the rest
    data = yaml.safe_load((t / "timelines.yaml").read_text())
    tl = Timelines.model_validate(data)
    built = build_timeline([p.as_timeline_input() for p in tl.patients], out_path=str(tmp_path / "h.parquet"))
    caught = set(per_patient_diffs(run_aces_df(mutant.yaml, built["path"]), tl))
    assert caught, "some hidden patient must catch the dropped heart-failure criterion"
    data["patients"] = [p for p in data["patients"] if p["subject_id"] not in caught]
    (t / "timelines.yaml").write_text(yaml.safe_dump(data, sort_keys=False))

    rep = check_task(t)
    assert any(s.startswith(mutant.id) for s in rep.surviving_mutants)      # it survives without those patients

    waivers = yaml.safe_load((t / "mutation_waivers.yaml").read_text()) or []
    waivers.append({"mutant": mutant.id, "reason": "claimed to change no label"})
    (t / "mutation_waivers.yaml").write_text(yaml.safe_dump(waivers, sort_keys=False))
    rep = check_task(t)
    assert not rep.ok
    assert any(f"waived mutant {mutant.id} changes the rows of" in e and "demo patient(s)" in e for e in rep.errors)


def _hidden(fields: dict):
    from clinforma.spec import HiddenSpec

    return HiddenSpec.model_validate({"task_id": "t", "fields": {
        k: {"value": "v", "note": "A note.", "aliases": a} for k, a in fields.items()}})


def test_alias_collisions():
    from clinforma.eval.check_task import alias_collisions
    from clinforma.spec import match_key

    ok = _hidden({"cohort.exclusion.prior_hf": ["earlier_hf", "hf_before"], "cohort.inclusion.adult": ["age", "adults"],
                  "cohort.exclusion.minor": ["age", "under_18"], "codes.sodium": ["na"], "codes.sodium.threshold": ["na"],
                  "outcome.boundary": []})
    assert alias_collisions(ok) == []                      # the same alias in two families is fine

    # an alias that is another key's name: the exact key always wins, whatever the order in the file
    h = _hidden({"cohort.exclusion.died": ["early_death", "left_early"], "cohort.exclusion.left_early": ["short_stay"]})
    (msg,) = alias_collisions(h)
    assert msg.startswith("cohort.exclusion.died: alias 'left_early' is also the name or an alias of cohort.exclusion.left_early")
    assert match_key("cohort.exclusion.left_early", h.aliases()) == "cohort.exclusion.left_early"

    # two keys with the same alias: the key written first gets the question
    h = _hidden({"codes.ckd": ["kidney", "renal"], "codes.aki": ["Kidney", "acute_kidney_injury"]})
    (msg,) = alias_collisions(h)
    assert msg.startswith("codes.aki: alias 'Kidney' is also the name or an alias of codes.ckd")
    assert match_key("codes.kidney", h.aliases()) == "codes.ckd"

    assert "has no letters or digits" in alias_collisions(_hidden({"codes.ckd": ["--"]}))[0]
    assert alias_collisions(_hidden({"codes.ckd": ["ckd", "CKD"]})) == []      # its own name, twice: harmless


def test_alias_collision_fails_the_task(tmp_path):
    t = _copy(tmp_path, "meds_dev_hyponatremia")

    def clash(d):
        d["fields"]["cohort.inclusion.sodium_measured"]["aliases"] = ["Adult"]
        d["fields"].setdefault("cohort.inclusion.adult", {"value": "18 or older", "note": "Adults only."})
    _edit_yaml(t / "hidden_spec.yaml", clash)
    rep = check_task(t, run_mutation=False)
    assert not rep.ok and any("alias 'Adult' is also the name or an alias of cohort.inclusion.adult" in e for e in rep.errors)


@pytest.mark.demo_data
def test_the_other_answer_must_change_a_hidden_patient(tmp_path):
    t = _copy(tmp_path, "hf_readmission_30d")
    alt = t / "alternatives"
    rep = check_task(t, run_mutation=False)
    assert rep.ok and rep.other_answers["outcome.boundary"] == {"hidden_changed": [9000101, 9000112], "demo_changed": 0}
    assert "must-ask outcome.boundary: also answered under (no other key); the other answer changes 2 hidden and 0 demo patient(s)" in rep.to_text()

    # an "other answer" that is the reference itself changes nothing: the decision is not shown to matter
    (alt / "outcome.boundary.yaml").write_text((t / "reference.yaml").read_text())
    rep = check_task(t, run_mutation=False)
    assert not rep.ok
    assert any(e.startswith("alternatives/outcome.boundary.yaml gives the reference's rows on every hidden patient") for e in rep.errors)

    # a missing file is a warning, a file for another key too; a config ACES rejects is an error
    (alt / "outcome.boundary.yaml").unlink()
    (alt / "cohort.sampling.yaml").write_text((t / "reference.yaml").read_text())
    (alt / "outcome.censoring.yaml").write_text("predicates: {}\ntrigger: nothing\nwindows: {}\n")
    rep = check_task(t, run_mutation=False)
    assert any(w.startswith("no alternatives/outcome.boundary.yaml") for w in rep.warnings)
    assert "alternatives/cohort.sampling.yaml: cohort.sampling is not a must_ask key of this task" in rep.warnings
    assert [e for e in rep.errors if e.startswith("alternatives/outcome.censoring.yaml does not run")] and not rep.ok
    assert set(rep.other_answers) == {"codes.heart_failure"}

    # no alternatives folder at all: warnings only
    shutil.rmtree(alt)
    rep = check_task(t, run_mutation=False)
    assert rep.ok and len([w for w in rep.warnings if w.startswith("no alternatives/")]) == 3


@pytest.mark.demo_data
def test_the_other_answer_should_change_a_patient_that_probes_the_key(tmp_path):
    t = _copy(tmp_path, "hf_readmission_30d")
    # file the censoring alternative under the boundary key: it changes patients, but none that probes the boundary
    shutil.copy(t / "alternatives" / "outcome.censoring.yaml", t / "alternatives" / "outcome.boundary.yaml")
    _edit_yaml(t / "timelines.yaml", lambda d: [p.update(probes=[k for k in p["probes"] if k != "outcome.boundary"] or ["cohort.trigger"])
                                                   for p in d["patients"] if "outcome.censoring" in p["probes"]])
    rep = check_task(t, run_mutation=False)
    assert any(w.startswith("alternatives/outcome.boundary.yaml changes patient(s)") and
               w.endswith("none of which lists outcome.boundary under probes") for w in rep.warnings), rep.warnings


@pytest.mark.demo_data
def test_warns_when_discharge_time_codes_are_tested_past_the_prediction_time(tmp_path):
    t = _copy(tmp_path, "hf_readmission_30d")

    def predict_after_24h(d):                    # the heart-failure history still runs to discharge
        d["windows"]["index_stay"].pop("index_timestamp")
        d["windows"]["first_day"] = {"start": "trigger", "end": "start + 24h", "start_inclusive": True,
                                     "end_inclusive": True, "index_timestamp": "end"}
    _edit_yaml(t / "reference.yaml", predict_after_24h)
    rep = check_task(t, run_mutation=False)
    (found,) = rep.late_code_windows
    assert found["window"] == "hf_history" and found["predicate"] == "heart_failure"
    assert found["demo_rows"] == 81 and found["demo_after"] == 71 and found["hidden_after"] > 0
    (warning,) = [w for w in rep.warnings if w.startswith("window hf_history tests heart_failure")]
    assert "ends after the prediction time in 71 of 81 demo rows" in warning and "trap 1" in warning
