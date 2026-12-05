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


@pytest.mark.demo_data
def test_must_ask_key_must_be_in_hidden_spec(tmp_path):
    t = _copy(tmp_path, "hf_readmission_30d")
    _edit_yaml(t / "must_ask.yaml", lambda d: d.append({"key": "codes.diabetes", "answer": "E11 only"}))
    shutil.copy(t / "reference.yaml", t / "alternatives" / "codes.diabetes.yaml")
    rep = check_task(t, run_mutation=False)
    assert not rep.ok
    assert "must_ask key codes.diabetes is not in hidden_spec.yaml" in rep.errors
    # its alternatives file is named after a must_ask key, so the "not a must_ask key" warning would be untrue
    assert not any("alternatives/codes.diabetes.yaml" in w for w in rep.warnings), rep.warnings


@pytest.mark.demo_data
def test_must_ask_key_listed_twice_fails_once(tmp_path):
    t = _copy(tmp_path, "hf_readmission_30d")
    _edit_yaml(t / "must_ask.yaml", lambda d: d.append(dict(d[0])))
    (t / "alternatives" / f"{yaml.safe_load((t / 'must_ask.yaml').read_text())[0]['key']}.yaml").write_text(
        (t / "reference.yaml").read_text())
    rep = check_task(t, run_mutation=False)
    key = load_task(t).must_ask[0].key
    assert f"must_ask.yaml lists {key} more than once" in rep.errors
    # the key is still checked, once
    assert len([e for e in rep.errors if e.startswith(f"alternatives/{key}.yaml is the same config as reference.yaml")]) == 1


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
    assert msg == ("cohort.exclusion.died: alias 'left_early' is also the name of cohort.exclusion.left_early; a question "
                   "filed under it gets the answer of cohort.exclusion.left_early. Remove it or make it specific to "
                   "cohort.exclusion.died")
    assert match_key("cohort.exclusion.left_early", h.aliases()) == "cohort.exclusion.left_early"

    # two keys with the same alias: the key written first gets the question, and the tool cannot know which
    # of the two should keep the alias
    h = _hidden({"codes.ckd": ["kidney", "renal"], "codes.aki": ["Kidney", "acute_kidney_injury"]})
    (msg,) = alias_collisions(h)
    assert msg == ("codes.aki: alias 'Kidney' is listed under both codes.ckd and codes.aki; a question that matches it "
                   "goes to codes.ckd, which is written first. Keep it only under the key it describes")
    assert match_key("codes.kidney", h.aliases()) == "codes.ckd"

    assert "has no ASCII letters or digits; remove it" in alias_collisions(_hidden({"codes.ckd": ["--"]}))[0]
    assert "has no ASCII letters or digits; remove it" in alias_collisions(_hidden({"codes.sodium": ["钠"]}))[0]
    assert alias_collisions(_hidden({"codes.ckd": ["ckd", "CKD"]})) == []      # its own name, twice: harmless

    # key names with a trailing or doubled underscore: the report follows match_key, in both directions
    h = _hidden({"codes.heart": ["hf"], "codes.hf_": []})
    assert match_key("codes.hf", h.aliases()) == "codes.heart" and alias_collisions(h) == []
    h = _hidden({"cohort.inclusion.hf": ["H F"], "cohort.inclusion.h__f": ["h__f"]})
    assert match_key("cohort.inclusion.h_f", h.aliases()) == "cohort.inclusion.hf"
    (msg,) = alias_collisions(h)
    assert msg.startswith("cohort.inclusion.h__f: alias 'h__f' is listed under both cohort.inclusion.hf and")

    # an alias that starts with a digit cannot be asked as a key, but it still matches by shared words:
    # the first key that lists it wins every such match
    h = _hidden({"cohort.inclusion.long_stay": ["48h_stay"], "cohort.inclusion.icu": ["48h_stay", "unit_stay"]})
    assert match_key("cohort.inclusion.stay_48h", h.aliases()) == "cohort.inclusion.long_stay"
    (msg,) = alias_collisions(h)
    assert msg.startswith("cohort.inclusion.icu: alias '48h_stay' is listed under both cohort.inclusion.long_stay and")

    # an alias is the <name> part only: a full key never matches, least of all a key of another family
    h = _hidden({"cohort.inclusion.adult": ["adults", "cohort.exclusion.minor", "outcome.boundary"]})
    assert match_key("cohort.exclusion.minor", h.aliases()) is None
    msgs = alias_collisions(h)
    assert len(msgs) == 2 and all("is a full key" in m and "<name> part" in m for m in msgs)
    assert all("of another family" in m and "Remove it" in m for m in msgs)
    # the family prefix typed by mistake: the message gives the alias to write, since removing it loses the synonym
    (msg,) = alias_collisions(_hidden({"codes.heart_failure": ["chf", "codes.hf"]}))
    assert msg == ("codes.heart_failure: alias 'codes.hf' is a full key; an alias is the <name> part only. "
                   "Write 'hf' instead")
    assert alias_collisions(_hidden({"codes.b12": ["vitamin b.12", "b.12"]})) == []      # a dot alone is fine


def test_alias_collisions_agree_with_match_key():
    """Over random hidden specs: an alias is reported exactly when a question filed under it gets another key."""
    import random

    from clinforma.eval.check_task import alias_collisions
    from clinforma.spec import _norm_name, match_key, parse_key

    names = ["hf", "heart_failure", "heart", "failure", "sodium", "low_sodium", "sodium_low", "na", "abc", "abcd",
             "hf_", "h__f", "low__sodium", "na_"]
    pool = names + ["HF", "Heart Failure", "heart-failure", "Sodium", "low sodium", "48h_stay", "--", "H F"]
    fams = ["cohort.inclusion.{}", "cohort.exclusion.{}", "codes.{}", "codes.{}.threshold"]
    rng = random.Random(0)
    judged = reported_n = 0
    for _ in range(3000):
        fields = {}
        for _ in range(rng.randint(1, 5)):
            fields.setdefault(rng.choice(fams).format(rng.choice(names)),
                              [rng.choice(pool) for _ in range(rng.randint(0, 4))])
        h = _hidden(fields)
        msgs = alias_collisions(h)
        for key, aliases in fields.items():
            fam, _ = parse_key(key)
            for a in aliases:
                n = _norm_name(a)
                if not n or n[0].isdigit():          # not a key name: no question can be filed under it
                    continue
                asked = f"codes.{n}.threshold" if fam == "codes.threshold" else f"{fam}.{n}"
                reported = any(m.startswith(f"{key}: alias {a!r} is ") for m in msgs)
                assert (match_key(asked, h.aliases()) == key) == (not reported), (fields, key, a)
                judged += 1
                reported_n += reported
    assert judged > 5000 and reported_n > 300


@pytest.mark.demo_data
def test_alias_collision_fails_the_task(tmp_path):
    t = _copy(tmp_path, "meds_dev_hyponatremia")

    def clash(d):
        d["fields"]["cohort.inclusion.sodium_measured"]["aliases"] = ["Adult"]
        d["fields"].setdefault("cohort.inclusion.adult", {"value": "18 or older", "note": "Adults only."})
    _edit_yaml(t / "hidden_spec.yaml", clash)
    rep = check_task(t, run_mutation=False)
    assert not rep.ok and any("alias 'Adult' is also the name of cohort.inclusion.adult" in e for e in rep.errors)


@pytest.mark.demo_data
def test_the_other_answer_must_change_a_hidden_patient(tmp_path):
    t = _copy(tmp_path, "hf_readmission_30d")
    alt = t / "alternatives"
    rep = check_task(t, run_mutation=False)
    assert rep.ok and rep.other_answers["outcome.boundary"] == {
        "hidden_changed": [9000101, 9000112], "demo_changed": 0, "differs_in": ["windows.target.end_inclusive"]}
    # a count above 0 on the demo data, so a comparison that always returned 0 would be noticed
    assert rep.other_answers["outcome.censoring"] == {
        "hidden_changed": [9000107, 9000108, 9000112], "demo_changed": 3, "differs_in": ["windows.target.has.death"]}
    text = rep.to_text()
    assert ("  must-ask outcome.boundary: also answered under (no other key); the other answer changes 2 hidden and "
            "0 demo patient(s)\n"
            "      hidden patients changed: 9000101, 9000112\n"
            "      differs from reference.yaml in: windows.target.end_inclusive\n") in text

    # an "other answer" that is the reference itself changes nothing: the decision is not shown to matter
    (alt / "outcome.boundary.yaml").write_text((t / "reference.yaml").read_text())
    rep = check_task(t, run_mutation=False)
    assert not rep.ok
    (err,) = [e for e in rep.errors if e.startswith("alternatives/outcome.boundary.yaml")]
    assert err == ("alternatives/outcome.boundary.yaml is the same config as reference.yaml: change the "
                   "outcome.boundary decision in it to the other answer (guide §2, alternatives)")
    assert rep.other_answers["outcome.boundary"]["differs_in"] == []
    assert "      differs from reference.yaml in: (nothing)" in rep.to_text()

    # a missing file and a config ACES rejects are errors; a file that is not named after a must_ask key is
    # not checked, and the warning says so
    (alt / "outcome.boundary.yaml").unlink()
    (alt / "cohort.sampling.yaml").write_text((t / "reference.yaml").read_text())
    (alt / "outcome_censoring.yml").write_text((t / "reference.yaml").read_text())
    (alt / ".DS_Store").write_text("")
    (alt / "outcome.censoring.yaml").write_text("predicates: {}\ntrigger: nothing\nwindows: {}\n")
    rep = check_task(t, run_mutation=False)
    assert ("no alternatives/outcome.boundary.yaml: copy reference.yaml to that file and change only the "
            "outcome.boundary decision to the other answer (guide §2, alternatives)") in rep.errors
    assert [w for w in rep.warnings if w.startswith("alternatives/")] == [
        "alternatives/cohort.sampling.yaml is not named <must_ask key>.yaml for a must_ask key of this task, so the file is not checked",
        "alternatives/outcome_censoring.yml is not named <must_ask key>.yaml for a must_ask key of this task, so the file is not checked"]
    assert [e for e in rep.errors if e.startswith("alternatives/outcome.censoring.yaml does not run on the hidden patients: ")]
    assert not rep.ok and set(rep.other_answers) == {"codes.heart_failure"}

    # no alternatives folder at all: one error per must-ask key
    shutil.rmtree(alt)
    rep = check_task(t, run_mutation=False)
    assert not rep.ok and len([e for e in rep.errors if e.startswith("no alternatives/")]) == 3


@pytest.mark.demo_data
def test_two_must_ask_keys_cannot_share_one_other_answer(tmp_path):
    t = _copy(tmp_path, "hf_readmission_30d")
    alt = t / "alternatives"
    # the boundary file copied over the censoring file: it changes rows, on patients that probe both keys
    (alt / "outcome.censoring.yaml").write_text("# a copy\n" + (alt / "outcome.boundary.yaml").read_text())
    rep = check_task(t, run_mutation=False)
    assert not rep.ok
    (err,) = [e for e in rep.errors if "are the same config" in e]
    assert err.startswith("alternatives/outcome.boundary.yaml and alternatives/outcome.censoring.yaml are the same "
                          "config: each file changes only its own decision")
    assert rep.other_answers["outcome.censoring"]["differs_in"] == ["windows.target.end_inclusive"]


@pytest.mark.demo_data
def test_the_other_answer_when_the_demo_data_cannot_be_compared(tmp_path, monkeypatch):
    from clinforma.eval import check_task as ct
    from clinforma.tools.aces_runner import AcesError

    t = _copy(tmp_path, "hf_readmission_30d")
    boundary = (t / "alternatives" / "outcome.boundary.yaml").read_text()
    real, demo = ct.run_aces_df, ct._demo_path()

    # one alternative fails on the demo data only: its hidden result is kept and the error names the data
    def one_fails(config_yaml, data_path):
        if config_yaml == boundary and Path(data_path) == demo:
            raise AcesError("ComputeError: simulated")
        return real(config_yaml, data_path)
    monkeypatch.setattr(ct, "run_aces_df", one_fails)
    rep = check_task(t, run_mutation=False)
    assert "alternatives/outcome.boundary.yaml does not run on the demo data: ComputeError: simulated" in rep.errors
    assert rep.other_answers["outcome.boundary"]["hidden_changed"] == [9000101, 9000112]
    assert rep.other_answers["outcome.boundary"]["demo_changed"] is None
    assert rep.other_answers["outcome.censoring"]["demo_changed"] == 3

    # the reference itself fails on the demo data: nothing is compared there, and the text says so
    def demo_fails(config_yaml, data_path):
        if Path(data_path) == demo:
            raise AcesError("FileNotFoundError: simulated")
        return real(config_yaml, data_path)
    monkeypatch.setattr(ct, "run_aces_df", demo_fails)
    rep = check_task(t, run_mutation=False)
    assert rep.errors == ["reference.yaml fails on the demo data: FileNotFoundError: simulated"]
    assert all(o["demo_changed"] is None for o in rep.other_answers.values())
    assert ("must-ask outcome.censoring: also answered under (no other key); the other answer changes 3 hidden "
            "patient(s) (demo data not compared)") in rep.to_text()


@pytest.mark.demo_data
def test_the_other_answer_should_change_a_patient_that_probes_the_key(tmp_path):
    t = _copy(tmp_path, "hf_readmission_30d")
    # file the censoring alternative under the boundary key: it changes patients, but none that probes the boundary
    shutil.copy(t / "alternatives" / "outcome.censoring.yaml", t / "alternatives" / "outcome.boundary.yaml")
    _edit_yaml(t / "timelines.yaml", lambda d: [p.update(probes=[k for k in p["probes"] if k != "outcome.boundary"] or ["cohort.trigger"])
                                                   for p in d["patients"] if "outcome.censoring" in p["probes"]])
    rep = check_task(t, run_mutation=False)
    assert any(w.startswith("alternatives/outcome.boundary.yaml changes patient(s)") and
               w.endswith("none of which lists outcome.boundary under probes: add the key to the probes of a patient "
                          "it changes, or correct the file") for w in rep.warnings), rep.warnings


@pytest.mark.demo_data
def test_probes_under_a_key_that_carries_the_same_decision_count(tmp_path):
    """Guide §2, "One decision, several keys": a patient may be tagged with any key that carries the sentence."""
    t = _copy(tmp_path, "meds_dev_mortality_in_icu")
    note = load_task(t).hidden_spec.fields["timing.gap"].note

    def add_carrier(d):
        d["fields"]["cohort.exclusion.early_end"] = {"value": "Same decision as timing.gap: " + str(d["fields"]["timing.gap"]["value"]),
                                                     "note": note, "aliases": ["short_stay", "left_before_gap_end"]}
    _edit_yaml(t / "hidden_spec.yaml", add_carrier)
    _edit_yaml(t / "timelines.yaml", lambda d: [p.update(probes=["cohort.exclusion.early_end" if k == "timing.gap" else k
                                                                    for k in p["probes"]]) for p in d["patients"]])
    rep = check_task(t, run_mutation=False)
    assert rep.ok and rep.also_answered_under["timing.gap"] == ["cohort.exclusion.early_end"]
    assert rep.other_answers["timing.gap"]["hidden_changed"]
    assert not any("timing.gap" in w for w in rep.warnings), rep.warnings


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
    assert "ends after the prediction time in 71 of 81 demo rows and " in warning and "trap 1" in warning
    assert "only codes of stays already discharged by then count; do not move the codes in timelines.yaml" in warning


@pytest.mark.demo_data
def test_late_code_warning_for_a_bound_a_label_window_and_missing_demo_data(tmp_path, monkeypatch):
    from clinforma.eval import check_task as ct

    t = _copy(tmp_path, "hf_readmission_30d")

    def bounded_by_the_code(d):                  # predict after 24 h; the cohort is "a heart-failure code follows"
        d["windows"]["index_stay"].pop("index_timestamp")
        d["windows"]["first_day"] = {"start": "trigger", "end": "start + 24h", "start_inclusive": True,
                                     "end_inclusive": True, "index_timestamp": "end"}
        del d["windows"]["hf_history"]
        d["windows"]["to_hf"] = {"start": "trigger", "end": "start -> heart_failure", "start_inclusive": True,
                                 "end_inclusive": True}
        d["windows"]["target"]["has"]["heart_failure"] = "(None, 3)"     # a criterion on the label window
    _edit_yaml(t / "reference.yaml", bounded_by_the_code)
    rep = check_task(t, run_mutation=False)
    kinds = {(f["window"], f["kind"]) for f in rep.late_code_windows}
    assert kinds == {("to_hf", "bound"), ("target", "has")}
    assert any(w.startswith("window to_hf runs to an event of heart_failure, which comes after the prediction time in "
                            "79 of 83 demo rows and ") for w in rep.warnings), rep.warnings
    assert any(w.startswith("window target tests heart_failure and ends after the prediction time in 83 of 83 demo rows")
               for w in rep.warnings), rep.warnings

    # without the demo data the warning is still made from the hidden patients, and says what was not run
    monkeypatch.setattr(ct, "_demo_path", lambda: tmp_path / "no_demo.parquet")
    rep = check_task(t, run_mutation=False)
    (warning,) = [w for w in rep.warnings if w.startswith("window to_hf runs to an event of heart_failure")]
    assert "hidden-patient rows (the demo data was not run)" in warning and "demo rows" not in warning


@pytest.mark.demo_data
def test_hidden_patients_carry_discharge_time_codes_at_a_discharge(tmp_path):
    """In the data a diagnosis is stamped at its admission's discharge; a patient that has it earlier cannot occur."""
    t = _copy(tmp_path, "hf_readmission_30d")

    def stamp_mid_stay(d):
        p = next(p for p in d["patients"] if p["subject_id"] == 9000103)
        for e in p["events"]:
            if e["code"].startswith("DIAGNOSIS//"):
                e["time"] = e["time"].replace("08:00", "07:00")          # one hour before the discharge
    _edit_yaml(t / "timelines.yaml", stamp_mid_stay)
    rep = check_task(t, run_mutation=False)
    assert not rep.ok
    (err,) = [e for e in rep.errors if e.startswith("patient 9000103")]
    assert err.startswith("patient 9000103: DIAGNOSIS//ICD//10CM//I110 at 2150-05-04 07:00, "
                          "DIAGNOSIS//ICD//10CM//I110 at 2150-05-12 07:00: not at one of")    # both events are named
    assert ": not at one of the patient's HOSPITAL_DISCHARGE times. In the data" in err
    assert "Give each event the time of its stay's HOSPITAL_DISCHARGE event" in err
    assert "check that the patient still tests the keys under its probes" in err

    # a code without a time, and a patient with no discharge at all
    t2 = _copy(tmp_path / "b", "hf_readmission_30d")

    def no_time(d):
        p = next(p for p in d["patients"] if p["subject_id"] == 9000101)
        next(e for e in p["events"] if e["code"].startswith("DIAGNOSIS//"))["time"] = None
    _edit_yaml(t2 / "timelines.yaml", no_time)
    rep = check_task(t2, run_mutation=False)
    assert any(e.startswith("patient 9000101: DIAGNOSIS//ICD//10CM//I5023 with no time: not at one of the patient's "
                            "HOSPITAL_DISCHARGE times.") for e in rep.errors), rep.errors

    from clinforma.eval import check_task as ct
    from clinforma.spec import Timelines
    open_stay = Timelines.model_validate({"patients": [{"subject_id": 9000001, "expected": [], "events": [
        {"time": "2100-01-01 00:00", "code": "MEDS_BIRTH"},
        {"time": "2150-01-01 08:00", "code": "HOSPITAL_ADMISSION//EW EMER.//EMERGENCY ROOM"},
        {"time": "2150-01-01 10:00", "code": "DIAGNOSIS//ICD//10CM//I5023"}]}]})
    (msg,) = ct.misplaced_discharge_codes(open_stay)
    assert msg.startswith("patient 9000001: DIAGNOSIS//ICD//10CM//I5023 at 2150-01-01 10:00: the patient has no "
                          "HOSPITAL_DISCHARGE event. In the data")
    assert "or remove it if that stay has no discharge in the record" in msg


@pytest.mark.demo_data
@pytest.mark.parametrize("start, end", [
    ("index_stay.end", "start + 0h"),          # at another window's bound
    ("index_stay.end + 1d", "start"),          # at an offset from it
    ("trigger + 24h", "start + 0h"),           # at an offset from the trigger
    ("trigger -> discharge", "start"),         # at an event
    ("end", "trigger + 24h"),                  # defined from its end
])
def test_has_constraints_on_a_zero_length_window_are_refused(tmp_path, start, end):
    """ACES 0.8.2 ignores them without a word, wherever the window sits, so the reference would not do what it says."""
    t = _copy(tmp_path, "hf_readmission_30d")

    def add(d):
        d["windows"]["at_point"] = {"start": start, "end": end, "start_inclusive": True,
                                    "end_inclusive": True, "has": {"admission": "(5, None)"}}
    _edit_yaml(t / "reference.yaml", add)
    rep = check_task(t, run_mutation=False)
    assert not rep.ok and rep.demo_rows == 81                       # the constraint changed nothing
    assert ("reference.yaml: window at_point has zero length, so ACES ignores its has constraints (admission); "
            "give the window a length or move the constraints to another window") in rep.errors


@pytest.mark.demo_data
def test_a_window_with_a_length_keeps_its_has_constraints(tmp_path):
    t = _copy(tmp_path, "hf_readmission_30d")

    def add(d):
        d["windows"]["next_day"] = {"start": "index_stay.end", "end": "start + 1d", "start_inclusive": True,
                                    "end_inclusive": True, "has": {"admission": "(5, None)"}}
    _edit_yaml(t / "reference.yaml", add)
    rep = check_task(t, run_mutation=False)
    assert not any("zero length" in e for e in rep.errors) and rep.demo_rows == 0


@pytest.mark.demo_data
@pytest.mark.parametrize("text, message", [
    ("- mutant: flip_inclusive:windows.index_stay.start_inclusive\n  reason: Only a zero-length stay could tell: nobody has one.\n",
     "mutation_waivers.yaml: not valid YAML"),
    ("- mutant: [a, b]\n  reason: x\n", "mutation_waivers.yaml: each entry needs 'mutant' and 'reason'"),
    ("mutant: a\nreason: x\n", "mutation_waivers.yaml: must be a list of entries with 'mutant' and 'reason'"),
])
def test_a_malformed_waiver_file_is_an_error_not_a_crash(tmp_path, text, message):
    t = _copy(tmp_path, "hf_readmission_30d")
    (t / "mutation_waivers.yaml").write_text(text)
    rep = check_task(t, run_mutation=False)
    assert not rep.ok and any(e.startswith(message) for e in rep.errors), rep.errors


@pytest.mark.demo_data
def test_an_other_answer_that_selects_nobody_gets_a_warning(tmp_path):
    t = _copy(tmp_path, "hf_readmission_30d")
    f = t / "alternatives" / "codes.heart_failure.yaml"
    d = yaml.safe_load(f.read_text())
    d["predicates"]["heart_failure"]["code"] = {"regex": "^DIAGNOSIS//ICD/(nothing)"}       # matches no code
    f.write_text(yaml.safe_dump(d, sort_keys=False))
    rep = check_task(t, run_mutation=False)
    assert any(w.startswith("alternatives/codes.heart_failure.yaml gives no rows at all on the hidden patients and "
                            "the demo data, where reference.yaml gives rows") for w in rep.warnings), rep.warnings
    assert not any("gives no rows at all" in w for w in check_task(DEV / "hf_readmission_30d", run_mutation=False).warnings)


@pytest.mark.demo_data
def test_an_other_answer_written_from_another_one_gets_a_warning(tmp_path):
    t = _copy(tmp_path, "hf_readmission_30d")
    alt = t / "alternatives"
    d = yaml.safe_load((alt / "outcome.censoring.yaml").read_text())
    d["windows"]["target"]["end_inclusive"] = not d["windows"]["target"]["end_inclusive"]   # also the boundary's change
    (alt / "outcome.censoring.yaml").write_text(yaml.safe_dump(d, sort_keys=False))
    rep = check_task(t, run_mutation=False)
    assert ("alternatives/outcome.censoring.yaml contains every change of alternatives/outcome.boundary.yaml "
            "(windows.target.end_inclusive) as well as its own: write it from reference.yaml, with only the other "
            "answer to outcome.censoring") in rep.warnings
    assert not any("contains every change" in w for w in check_task(DEV / "hf_readmission_30d", run_mutation=False).warnings)


# ---------------------------------------------------------------------------------------------- tasks.yaml
def _task_set(tmp_path: Path, edit=None) -> tuple[Path, list[Path]]:
    """A copy of the dev task set's tasks.yaml (optionally edited) and the dev task folders."""
    data = yaml.safe_load((DEV / "tasks.yaml").read_text())
    if edit:
        edit(data)
    path = tmp_path / "tasks.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False))
    return path, [DEV / t for t in DEV_TASKS]


def test_dev_tasks_yaml_is_valid(capsys):
    from clinforma.eval.check_task import check_task_set

    rep = check_task_set(DEV / "tasks.yaml", [DEV / t for t in DEV_TASKS])
    assert rep.ok, rep.to_text()
    # the four tasks of Dec 3-4 and the eleven MEDS-DEV tasks of Dec 5 (four of them with a rewritten request)
    assert rep.n_tasks == 15 and rep.by_type == {"abnormal_lab": 4, "icu_stay": 1, "mortality": 2,
                                                 "post_discharge_mortality": 2, "readmission": 6}
    assert (rep.n_underspecified, rep.n_must_ask, rep.n_non_default) == (12, 28, 17)
    assert rep.by_change == {"request": 4, "unchanged": 11}
    text = rep.to_text()
    assert "PASS" in text and "15 tasks" in text and "28 must-ask decisions, 17 with a non-default answer" in text
    assert text.splitlines()[-1] == "  changed after the first pass: 4 request, 11 unchanged"


def test_tasks_yaml_counts_what_changed_after_the_first_pass(tmp_path):
    from clinforma.eval.check_task import check_task_set

    def edit(d):
        d["hf_readmission_30d"]["changed_after_first_pass"] = "definition"
        d["readmission_30d_plain"]["changed_after_first_pass"] = "request"
        d["meds_dev_hyponatremia"]["changed_after_first_pass"] = "definition"
    path, folders = _task_set(tmp_path, edit)
    rep = check_task_set(path, folders)
    assert rep.ok, rep.errors
    assert rep.by_change == {"definition": 2, "request": 5, "unchanged": 8}      # 15 dev tasks, 4 already "request"
    assert rep.to_text().splitlines()[-1] == "  changed after the first pass: 2 definition, 5 request, 8 unchanged"


def _drop(key):
    return lambda d: d.pop(key)


def _set(task, field, value):
    def edit(d):
        d[task][field] = value
    return edit


def _defaults(task, fn):
    def edit(d):
        fn(d[task]["defaults"])
    return edit


@pytest.mark.parametrize("edit, message", [
    (_drop("hf_readmission_30d"), "no entry for hf_readmission_30d"),
    (lambda d: d.update({"H99": dict(d["readmission_30d_plain"])}), "H99 has no task folder"),
    (_set("hf_readmission_30d", "type", "heart"), "hf_readmission_30d: type 'heart' is not one of"),
    (lambda d: d["hf_readmission_30d"].pop("type"), "hf_readmission_30d: type None is not one of"),
    (_set("hf_readmission_30d", "clinical_areas", []), "hf_readmission_30d: clinical_areas"),
    (_set("hf_readmission_30d", "clinical_areas", "cardiology"), "hf_readmission_30d: clinical_areas"),
    (_set("hf_readmission_30d", "resembles_guide_example", "no"), "hf_readmission_30d: resembles_guide_example"),
    (_set("hf_readmission_30d", "changed_after_first_pass", "yes"),
     "hf_readmission_30d: changed_after_first_pass 'yes' is not one of unchanged, request, definition"),
    (_set("hf_readmission_30d", "changed_after_first_pass", False),
     "hf_readmission_30d: changed_after_first_pass False is not one of unchanged, request, definition"),
    (lambda d: d["hf_readmission_30d"].pop("changed_after_first_pass"),
     "hf_readmission_30d: changed_after_first_pass None is not one of unchanged, request, definition"),
    (_defaults("hf_readmission_30d", lambda x: x.pop("outcome.boundary")), "missing: outcome.boundary"),
    (_defaults("hf_readmission_30d", lambda x: x.update({"cohort.sampling": "default"})), "not a must_ask key: cohort.sampling"),
    (_defaults("hf_readmission_30d", lambda x: x.update({"outcome.boundary": "usual"})), "'default' or 'non-default'"),
    (_set("hf_readmission_30d", "defaults", None), "missing: codes.heart_failure"),
    (_set("hf_readmission_30d", "notes", "x"), "hf_readmission_30d: unknown field notes"),
])
def test_tasks_yaml_problems(tmp_path, edit, message):
    from clinforma.eval.check_task import check_task_set

    path, folders = _task_set(tmp_path, edit)
    rep = check_task_set(path, folders)
    assert not rep.ok
    assert any(message in e for e in rep.errors), rep.errors


def test_tasks_yaml_must_be_a_mapping_and_exist(tmp_path):
    from clinforma.eval.check_task import check_task_set

    folders = [DEV / t for t in DEV_TASKS]
    assert "not found" in check_task_set(tmp_path / "tasks.yaml", folders).errors[0]
    (tmp_path / "tasks.yaml").write_text("- a\n- b\n")
    assert "one entry per task" in check_task_set(tmp_path / "tasks.yaml", folders).errors[0]
    (tmp_path / "tasks.yaml").write_text("a: [1\n")
    assert "does not parse" in check_task_set(tmp_path / "tasks.yaml", folders).errors[0]
    assert "not found" in check_task_set(tmp_path, folders).errors[0]                    # a folder is not the file
    text = (DEV / "tasks.yaml").read_text()
    (tmp_path / "tasks.yaml").write_text(text + "hf_readmission_30d:\n  type: mortality\n")
    err = check_task_set(tmp_path / "tasks.yaml", folders).errors[0]
    assert "does not parse" in err and "listed more than once: hf_readmission_30d" in err


def test_tasks_yaml_fully_specified_task_needs_no_defaults(tmp_path):
    from clinforma.eval.check_task import check_task_set

    t = _copy(tmp_path, "readmission_30d_plain")
    (t / "must_ask.yaml").write_text("[]\n")
    (tmp_path / "tasks.yaml").write_text(
        "readmission_30d_plain:\n  type: readmission\n  clinical_areas: [general medicine]\n"
        "  resembles_guide_example: false\n  changed_after_first_pass: unchanged\n")
    rep = check_task_set(tmp_path / "tasks.yaml", [t])
    assert rep.ok, rep.errors
    assert (rep.n_tasks, rep.n_underspecified, rep.n_must_ask) == (1, 0, 0)


@pytest.mark.demo_data
def test_cli_checks_the_task_set(tmp_path, capsys):
    folder = str(DEV / "meds_dev_mortality_in_icu")
    path, _ = _task_set(tmp_path)
    assert main([folder, "--no-mutation", "--tasks", str(path)]) == 1      # three dev tasks have no folder on the command line
    assert "has no task folder" in capsys.readouterr().out
    path, _ = _task_set(tmp_path, lambda d: [d.pop(k) for k in list(d) if k != "meds_dev_mortality_in_icu"])
    assert main([folder, "--no-mutation", "--tasks", str(path)]) == 0
    out = capsys.readouterr().out
    assert "check_task tasks.yaml: PASS" in out and "1 task: 1 mortality" in out
