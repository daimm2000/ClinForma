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
