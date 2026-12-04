import importlib.util
import json
import shutil
import sys

import pytest
import yaml

from clinforma.paths import REPO_ROOT

spec = importlib.util.spec_from_file_location("reference_check", REPO_ROOT / "scripts" / "reference_check.py")
rc = importlib.util.module_from_spec(spec)
sys.modules["reference_check"] = rc
spec.loader.exec_module(rc)

DEV = REPO_ROOT / "eval" / "tasks" / "dev"
PLAIN = DEV / "readmission_30d_plain"      # must-ask: cohort.sampling, outcome.boundary
HF = DEV / "hf_readmission_30d"
REF = (PLAIN / "reference.yaml").read_text()
BOUNDARY = (PLAIN / "alternatives" / "outcome.boundary.yaml").read_text()
SAMPLING = (PLAIN / "alternatives" / "cohort.sampling.yaml").read_text()
HF_REF = (HF / "reference.yaml").read_text()
CENSORING = (HF / "alternatives" / "outcome.censoring.yaml").read_text()   # changes 3 hidden and 3 demo patients
SYSTEMS = ("single", "fixed", "adaptive")


@pytest.fixture
def runs(tmp_path, monkeypatch):
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    return tmp_path / "runs"


def _batch(tmp_path, runs, configs, task=PLAIN, run_index=0, name="dev-x", extra_rows=()):
    """A batch with one run per system on ``task``, whose final configs are ``configs`` (None: no config)."""
    rows = []
    for system, config in zip(SYSTEMS, configs):
        run_id = f"{system}-{task.name}-r{run_index}"
        (runs / run_id).mkdir(parents=True)
        (runs / run_id / "state.json").write_text(json.dumps({"system": system, "final_config": config}))
        rows.append({"task_id": task.name, "system": system, "run_id": run_id, "run_index": run_index,
                     "status": "runs_but_wrong", "task_set": "dev"})
    batch = tmp_path / name
    batch.mkdir(exist_ok=True)
    with (batch / "scores.jsonl").open("a") as f:
        f.write("".join(json.dumps(r) + "\n" for r in [*rows, *extra_rows]))
    return batch


def _key(out):
    return json.loads((out / "key.json").read_text())


@pytest.mark.demo_data
def test_two_systems_that_agree_and_differ_from_the_reference_send_the_task_to_the_judge(tmp_path, runs, capsys):
    batch = _batch(tmp_path, runs, [HF_REF, CENSORING, CENSORING], task=HF)
    out = tmp_path / "check"
    assert rc.main([str(batch), "--out", str(out)]) == 0
    key = _key(out)
    assert list(key["tasks"]) == [HF.name] and key["tasks"][HF.name]["labels"] == ["fixed", "adaptive"]
    items = key["items"]
    sources = {i["source"] for i in items}
    assert sources == {"hidden", "demo"}            # the censoring changes hidden and demo patients
    for item in items:
        assert item["task_id"] == HF.name and item["reference"] in ("A", "B")
        other = "B" if item["reference"] == "A" else "A"
        assert item["rows"][item["reference"]] != item["rows"][other]
    # every hidden patient the alternative changes is an item, and nobody else
    hidden_items = sorted(i["subject_id"] for i in items if i["source"] == "hidden")
    tc = rc.prepared(HF)
    assert hidden_items == sorted(rc.differing_subjects(tc, rc.config_rows(tc, CENSORING))["hidden"])
    answers = json.loads((out / "answers.json").read_text())
    assert answers == {i["id"]: None for i in items}
    printed = capsys.readouterr().out
    assert "tasks looked at: 1" in printed and f"items written: {len(items)}" in printed
    assert HF.name not in printed and not any(s in printed for s in SYSTEMS)


@pytest.mark.demo_data
def test_items_name_no_system_and_no_score(tmp_path, runs):
    batch = _batch(tmp_path, runs, [CENSORING, CENSORING, HF_REF], task=HF)
    out = tmp_path / "check"
    rc.main([str(batch), "--out", str(out)])
    md = (out / "items.md").read_text().lower()
    for word in (*SYSTEMS, "correct", "score", "reference", "expected", "run_id", "probes"):
        assert word not in md, word
    assert "labelling a" in md and "labelling b" in md and HF.name in md
    # a hidden patient's note says why its rows follow from the spec: it is not shown
    task = yaml.safe_load((HF / "timelines.yaml").read_text())
    shown = {i["subject_id"] for i in _key(out)["items"] if i["source"] == "hidden"}
    for p in task["patients"]:
        if p["subject_id"] in shown and p.get("note"):
            assert p["note"].lower() not in md


@pytest.mark.demo_data
def test_a_demo_patient_shows_the_events_the_configs_test_and_keeps_every_event_in_a_file(tmp_path, runs):
    batch = _batch(tmp_path, runs, [CENSORING, CENSORING, HF_REF], task=HF)
    out = tmp_path / "check"
    rc.main([str(batch), "--out", str(out)])
    demo = next(i for i in _key(out)["items"] if i["source"] == "demo")
    csv = (out / "events" / f"{demo['id']}.csv").read_text().splitlines()
    md = (out / "items.md").read_text()
    section = md.split(f"## {demo['id']}")[1].split("\n## ")[0]
    assert "HOSPITAL_ADMISSION//" in section and "HOSPITAL_DISCHARGE//" in section
    assert "LAB//" not in section                     # the configs test no lab code
    assert len(csv) - 1 > section.count("\n| 2")       # the file holds every event, the item only the tested ones
    assert f"events/{demo['id']}.csv" in section


@pytest.mark.demo_data
@pytest.mark.parametrize("configs", [
    [BOUNDARY, SAMPLING, REF],          # two differ from the reference, but from each other too
    [BOUNDARY, REF, REF],               # one system alone
    [REF, REF, REF],                    # all agree with the reference
    [None, None, REF],                  # two configs that do not exist do not agree on anything
    ["predicates: {}\n", "predicates: {}\n", REF],   # nor two that do not run
])
def test_no_task_is_looked_at_otherwise(tmp_path, runs, capsys, configs):
    batch = _batch(tmp_path, runs, configs)
    out = tmp_path / "check"
    assert rc.main([str(batch), "--out", str(out)]) == 0
    assert _key(out)["items"] == [] and _key(out)["tasks"] == {}
    assert "tasks looked at: 0" in capsys.readouterr().out


@pytest.mark.demo_data
def test_only_the_chosen_run_index_counts(tmp_path, runs):
    later = _batch(tmp_path, runs, [BOUNDARY, BOUNDARY, REF], run_index=1)
    batch = _batch(tmp_path, runs, [REF, REF, REF])            # the same batch folder: run 0 agrees with the reference
    assert batch == later
    rc.main([str(batch), "--out", str(tmp_path / "r0")])
    assert _key(tmp_path / "r0")["items"] == []
    rc.main([str(batch), "--runs", "1", "--out", str(tmp_path / "r1")])
    assert _key(tmp_path / "r1")["items"] and _key(tmp_path / "r1")["run_index"] == 1


@pytest.mark.demo_data
def test_the_order_of_a_and_b_comes_from_the_seed(tmp_path, runs):
    batch = _batch(tmp_path, runs, [CENSORING, CENSORING, HF_REF], task=HF)
    letters = {}
    for name, seed in (("a", 1), ("b", 1), ("c", 2)):
        rc.main([str(batch), "--out", str(tmp_path / name), "--seed", str(seed)])
        letters[name] = [i["reference"] for i in _key(tmp_path / name)["items"]]
    assert letters["a"] == letters["b"]
    assert (tmp_path / "a" / "items.md").read_text() == (tmp_path / "b" / "items.md").read_text()
    assert letters["a"] != letters["c"] and set(letters["a"]) == {"A", "B"}


def test_the_out_folder_must_be_new_or_empty(tmp_path, runs):
    batch = _batch(tmp_path, runs, [REF, REF, REF])
    (tmp_path / "used").mkdir()
    (tmp_path / "used" / "answers.json").write_text("{}")
    with pytest.raises(SystemExit):
        rc.main([str(batch), "--out", str(tmp_path / "used")])


# ------------------------------------------------------------------------------------------------- --apply


def _judged(tmp_path, runs):
    batch = _batch(tmp_path, runs, [CENSORING, CENSORING, HF_REF], task=HF)
    out = tmp_path / "check"
    rc.main([str(batch), "--out", str(out)])
    copy = tmp_path / "copy"
    shutil.copytree(DEV, copy)
    return out, copy, _key(out)["items"]


@pytest.mark.demo_data
def test_apply_lists_the_patients_on_which_the_judge_picked_the_other_labelling(tmp_path, runs, capsys):
    out, copy, items = _judged(tmp_path, runs)
    other = {i["id"]: ("B" if i["reference"] == "A" else "A") for i in items}
    first, second, third = items[0], items[1], items[2]
    answers = {i["id"]: None for i in items}
    answers.update({first["id"]: other[first["id"]].lower(), second["id"]: second["reference"],
                    third["id"]: "unsure"})
    (out / "answers.json").write_text(json.dumps(answers))
    capsys.readouterr()
    before = {p: p.read_text() for p in copy.rglob("*.yaml")}
    assert rc.main(["--apply", str(out / "answers.json"), "--task-root", str(copy)]) == 0
    printed = capsys.readouterr().out
    assert "1 correction" in printed and f"patient {first['subject_id']}" in printed
    assert f"patient {second['subject_id']}" not in printed and f"patient {third['subject_id']}" not in printed
    corrections = json.loads((out / "corrections.json").read_text())
    assert [(c["task_id"], c["subject_id"]) for c in corrections] == [(HF.name, first["subject_id"])]
    assert corrections[0]["rows"] == first["rows"][other[first["id"]]]
    assert {p: p.read_text() for p in copy.rglob("*.yaml")} == before      # no task file is edited


@pytest.mark.demo_data
def test_apply_refuses_unknown_items_bad_answers_and_the_frozen_folders(tmp_path, runs, capsys):
    out, copy, items = _judged(tmp_path, runs)
    for answers in ({"item-999": "A"}, {items[0]["id"]: "maybe"}):
        (out / "answers.json").write_text(json.dumps(answers))
        with pytest.raises(SystemExit):
            rc.main(["--apply", str(out / "answers.json"), "--task-root", str(copy)])
    (out / "answers.json").write_text(json.dumps({items[0]["id"]: "unsure"}))
    for frozen in (DEV, REPO_ROOT / "eval" / "tasks" / "heldout"):
        with pytest.raises(SystemExit):
            rc.main(["--apply", str(out / "answers.json"), "--task-root", str(frozen)])
    # a task that needs a change must be in the copy (one that needs none may be missing)
    shutil.rmtree(copy / HF.name)
    assert rc.main(["--apply", str(out / "answers.json"), "--task-root", str(copy)]) == 0
    other = "B" if items[0]["reference"] == "A" else "A"
    (out / "answers.json").write_text(json.dumps({items[0]["id"]: other}))
    with pytest.raises(SystemExit):
        rc.main(["--apply", str(out / "answers.json"), "--task-root", str(copy)])
    capsys.readouterr()
