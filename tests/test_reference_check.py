import importlib.util
import json
import shutil
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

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
SAMPLING = (PLAIN / "alternatives" / "cohort.sampling.yaml").read_text()       # changes 6 hidden, 42 demo patients
HF_REF = (HF / "reference.yaml").read_text()
CENSORING = (HF / "alternatives" / "outcome.censoring.yaml").read_text()   # changes 3 hidden and 3 demo patients
SYSTEMS = ("single", "fixed", "adaptive")
# plain without its in-hospital death exclusion, and without stays shorter than a day: 1 hidden patient (a row only
# this config has) and demo patients of two kinds (rows only the reference has, rows only this config has)
TWO_KINDS = REF.replace("    has:\n      died_in_hospital: (None, 0)\n  target:", "  target:").replace(
    "windows:\n", "windows:\n  min_stay:\n    start: trigger\n    end: start + 1d\n    start_inclusive: True\n"
                  "    end_inclusive: True\n    has:\n      discharge: (None, 0)\n")
assert TWO_KINDS.count("min_stay") == 1 and "died_in_hospital: (None, 0)" not in TWO_KINDS


@pytest.fixture
def runs(tmp_path, monkeypatch):
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    return tmp_path / "runs"


def _batch(tmp_path, runs, configs, task=PLAIN, run_index=0, name="dev-x", task_set="dev", order=SYSTEMS):
    """A batch with one run per system on ``task``, whose final configs are ``configs`` (None: no config), the
    rows written in ``order``."""
    rows = {}
    for system, config in zip(SYSTEMS, configs):
        run_id = f"{system}-{task.name}-r{run_index}"
        (runs / run_id).mkdir(parents=True)
        (runs / run_id / "state.json").write_text(json.dumps({"system": system, "final_config": config}))
        rows[system] = {"task_id": task.name, "system": system, "run_id": run_id, "run_index": run_index,
                        "status": "runs_but_wrong", "task_set": task_set}
    batch = tmp_path / name
    batch.mkdir(exist_ok=True)
    with (batch / "scores.jsonl").open("a") as f:
        f.write("".join(json.dumps(rows[s]) + "\n" for s in order))
    return batch


def _key(out):
    return json.loads((out / "key.json").read_text())


def _other(letter):
    return "B" if letter == "A" else "A"


# ------------------------------------------------------------------------------------------------ kinds


T1, T2, T3 = datetime(2150, 1, 1, 8), datetime(2150, 2, 1, 8), datetime(2150, 3, 1, 8)


def _rows(*triples):
    return Counter((10_000_001, t, lab) for t, lab in triples)


def test_the_kind_of_a_patient_is_the_first_kind_of_difference_it_has():
    assert rc.patient_kind(_rows((T1, True)), _rows()) == "reference_only"
    assert rc.patient_kind(_rows(), _rows((T1, False))) == "systems_only"
    assert rc.patient_kind(_rows((T1, True)), _rows((T1, False))) == "reference_1_systems_0"
    assert rc.patient_kind(_rows((T1, False)), _rows((T1, True))) == "reference_0_systems_1"
    # several kinds: the first in the order wins
    assert rc.patient_kind(_rows((T1, True), (T2, False)), _rows((T1, False), (T3, True))) == "reference_only"
    assert rc.patient_kind(_rows((T1, True)), _rows((T1, False), (T3, True))) == "systems_only"
    assert rc.patient_kind(_rows((T1, True), (T2, False)), _rows((T1, False), (T2, True))) == "reference_1_systems_0"
    assert rc.patient_kind(_rows((T1, True), (T3, True)), _rows((T1, False))) == "reference_only"
    # duplicate rows: equal rows cancel, the rest are paired as label changes, and what is left over is one side's
    assert rc.patient_kind(_rows((T1, True), (T1, True)), _rows((T1, True))) == "reference_only"
    assert rc.patient_kind(_rows((T1, True)), _rows((T1, True), (T1, False))) == "systems_only"
    assert rc.patient_kind(_rows((T1, True), (T1, False)), _rows((T1, False), (T1, False))) == "reference_1_systems_0"
    assert rc.patient_kind(_rows((T1, True), (T1, True)), _rows((T1, False))) == "reference_only"
    assert rc.patient_kind(_rows((T1, True)), _rows((T1, True))) is None


def test_the_demo_patient_shown_for_a_kind_has_the_fewest_events_shown_then_the_lowest_id():
    kinds = {11: "systems_only", 12: "systems_only", 13: "systems_only", 14: "reference_1_systems_0", 15: None}
    shown = {11: 40, 12: 7, 13: 7, 14: 99, 15: 1}
    assert rc.pick_demo(kinds, shown) == {"systems_only": 12, "reference_1_systems_0": 14}


# ------------------------------------------------------------------------------------------------ the items


@pytest.mark.demo_data
def test_a_task_gives_every_differing_hidden_patient_and_one_demo_patient_per_kind(tmp_path, runs, capsys):
    batch = _batch(tmp_path, runs, [REF, SAMPLING, SAMPLING])
    out = tmp_path / "check"
    assert rc.main([str(batch), "--out", str(out)]) == 0
    key = _key(out)
    entry = key["tasks"][PLAIN.name]
    assert entry["labels"] == ["fixed", "adaptive"] and entry["config_label"] == "fixed"
    assert entry["config"] == SAMPLING and entry["config_texts_differ"] is False
    te = rc.prepared(PLAIN)
    diff = rc.differing_subjects(te, rc.config_rows(te, SAMPLING))
    hidden = [i for i in key["items"] if i["source"] == "hidden"]
    demo = [i for i in key["items"] if i["source"] == "demo"]
    assert sorted(i["subject_id"] for i in hidden) == diff["hidden"] == entry["shown"]["hidden"]
    # per source, the counts by kind add up to the differing patients
    for source in ("hidden", "demo"):
        counts = entry["differing"][source]
        assert counts["total"] == len(diff[source]) == sum(counts[k] for k in rc.KINDS)
    # at most one demo patient per kind, each the one with the fewest events shown
    kinds_present = [k for k in rc.KINDS if entry["differing"]["demo"][k]]
    assert sorted(i["kind"] for i in demo) == sorted(kinds_present) and 1 <= len(demo) <= 4 < len(diff["demo"])
    shown_counts = rc.shown_event_counts(diff["demo"], [REF, SAMPLING])
    kinds = rc.kinds_of(te, rc.config_rows(te, SAMPLING))
    assert sorted(kinds["hidden"]) == diff["hidden"] and sorted(kinds["demo"]) == diff["demo"]
    for item in demo:
        same_kind = [s for s, k in kinds["demo"].items() if k == item["kind"]]
        best = min(same_kind, key=lambda s: (shown_counts[s], s))
        assert item["subject_id"] == best == entry["shown"]["demo"][item["kind"]]
    assert entry["items"] == [i["id"] for i in key["items"]]
    assert key["task_set"] == str(DEV.resolve()) and key["heldout"] is False
    printed = capsys.readouterr().out
    assert "tasks looked at: 1" in printed and f"items written: {len(key['items'])}" in printed
    assert PLAIN.name not in printed and not any(s in printed for s in SYSTEMS)


@pytest.mark.demo_data
def test_items_name_no_system_and_no_score_and_hide_the_hidden_patients_notes(tmp_path, runs):
    batch = _batch(tmp_path, runs, [CENSORING, CENSORING, HF_REF], task=HF)
    out = tmp_path / "check"
    rc.main([str(batch), "--out", str(out)])
    md = (out / "items.md").read_text().lower()
    for word in (*SYSTEMS, "correct", "score", "reference", "expected", "run_id", "probes", "kind"):
        assert word not in md, word
    assert "labelling a" in md and "labelling b" in md and HF.name in md
    task = yaml.safe_load((HF / "timelines.yaml").read_text())
    shown = {i["subject_id"] for i in _key(out)["items"] if i["source"] == "hidden"}
    assert shown
    for p in task["patients"]:
        if p["subject_id"] in shown and p.get("note"):
            assert p["note"].lower() not in md
    for item in _key(out)["items"]:
        assert item["rows"][item["reference"]] != item["rows"][_other(item["reference"])]


@pytest.mark.demo_data
def test_a_demo_patient_shows_the_events_the_configs_test_and_keeps_every_event_in_a_file(tmp_path, runs):
    batch = _batch(tmp_path, runs, [CENSORING, CENSORING, HF_REF], task=HF)
    out = tmp_path / "check"
    rc.main([str(batch), "--out", str(out)])
    demo = next(i for i in _key(out)["items"] if i["source"] == "demo")
    csv = (out / "events" / f"{demo['id']}.csv").read_text().splitlines()
    section = (out / "items.md").read_text().split(f"## {demo['id']}")[1].split("\n## ")[0]
    assert "HOSPITAL_ADMISSION//" in section and "HOSPITAL_DISCHARGE//" in section
    assert "LAB//" not in section                     # the configs test no lab code
    assert len(csv) - 1 > section.count("\n| 2")       # the file holds every event, the item only the tested ones
    assert f"events/{demo['id']}.csv" in section


@pytest.mark.demo_data
def test_the_config_taken_is_the_first_agreeing_one_in_system_order(tmp_path, runs):
    other_text = CENSORING + "\n# the same config, written otherwise\n"
    batch = _batch(tmp_path, runs, [HF_REF, other_text, CENSORING], task=HF, order=("adaptive", "single", "fixed"))
    out = tmp_path / "check"
    rc.main([str(batch), "--out", str(out)])
    entry = _key(out)["tasks"][HF.name]
    assert entry["labels"] == ["fixed", "adaptive"] and entry["config_label"] == "fixed"
    assert entry["config"] == other_text and entry["config_texts_differ"] is True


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
    later = _batch(tmp_path, runs, [CENSORING, CENSORING, HF_REF], task=HF, run_index=1)
    batch = _batch(tmp_path, runs, [HF_REF, HF_REF, HF_REF], task=HF)       # run 0 agrees with the reference
    assert batch == later
    rc.main([str(batch), "--out", str(tmp_path / "r0")])
    assert _key(tmp_path / "r0")["items"] == []
    rc.main([str(batch), "--runs", "1", "--out", str(tmp_path / "r1")])
    assert _key(tmp_path / "r1")["items"] and _key(tmp_path / "r1")["run_index"] == 1


@pytest.mark.demo_data
def test_the_order_of_a_and_b_comes_from_the_seed(tmp_path, runs):
    batch = _batch(tmp_path, runs, [REF, SAMPLING, SAMPLING])
    letters = {}
    for name, seed in (("a", 1), ("b", 1), ("c", 2)):
        rc.main([str(batch), "--out", str(tmp_path / name), "--seed", str(seed)])
        letters[name] = [i["reference"] for i in _key(tmp_path / name)["items"]]
    assert letters["a"] == letters["b"]
    assert (tmp_path / "a" / "items.md").read_text() == (tmp_path / "b" / "items.md").read_text()
    assert letters["a"] != letters["c"] and set(letters["a"]) == {"A", "B"}


@pytest.mark.demo_data
def test_items_name_no_task_folder_and_the_judge_gets_a_copy_of_each_spec(tmp_path, runs):
    # the task folder holds reference.yaml and timelines.yaml, which say which labelling is the reference's
    tasks = tmp_path / "tasks"
    shutil.copytree(DEV, tasks)
    _batch(tmp_path, runs, [REF, SAMPLING, SAMPLING], task_set=str(tasks))
    batch = _batch(tmp_path, runs, [CENSORING, CENSORING, HF_REF], task=HF, task_set=str(tasks))
    out = tmp_path / "check"
    assert rc.main([str(batch), "--out", str(out)]) == 0
    md = (out / "items.md").read_text()
    for folder in (tasks, tasks.resolve(), DEV, DEV.resolve()):
        assert str(folder) not in md
    assert "eval/tasks" not in md and "timelines" not in md
    names = (PLAIN.name, HF.name)
    assert sorted(p.name for p in (out / "specs").iterdir()) == sorted(f"{t}.yaml" for t in names)
    for t in names:
        assert (out / "specs" / f"{t}.yaml").read_bytes() == (tasks / t / "hidden_spec.yaml").read_bytes()
        assert f"specs/{t}.yaml" in md


@pytest.mark.demo_data
def test_the_order_of_a_task_s_patients_follows_neither_their_kinds_nor_their_source(tmp_path, runs):
    # the kinds' order is public (plan §13): items in that order would tell which labelling is the reference's
    batch = _batch(tmp_path, runs, [REF, TWO_KINDS, TWO_KINDS])
    orders = set()
    for seed in range(12):
        out = tmp_path / f"seed{seed}"
        assert rc.main([str(batch), "--out", str(out), "--seed", str(seed)]) == 0
        patients = [i for i in _key(out)["items"] if i["source"] != "config"]
        assert sorted(i["source"] for i in patients) == ["demo", "demo", "hidden"]
        orders.add(tuple(i["kind"] if i["source"] == "demo" else "hidden" for i in patients))
    assert {tuple(k for k in o if k != "hidden") for o in orders} == {("reference_only", "systems_only"),
                                                                      ("systems_only", "reference_only")}
    assert {o.index("hidden") for o in orders} == {0, 1, 2}


@pytest.mark.demo_data
def test_without_seed_each_check_draws_a_fresh_seed_that_only_key_json_holds(tmp_path, runs, capsys):
    # a seed written in the script, or shown, would let anyone draw the letters again
    batch = _batch(tmp_path, runs, [REF, SAMPLING, SAMPLING])
    seeds = []
    for name in ("a", "b"):
        capsys.readouterr()
        assert rc.main([str(batch), "--out", str(tmp_path / name)]) == 0
        printed = capsys.readouterr()
        seed = _key(tmp_path / name)["seed"]
        assert isinstance(seed, int)
        for text in (printed.out, printed.err, (tmp_path / name / "items.md").read_text(),
                     (tmp_path / name / "answers.json").read_text()):
            assert str(seed) not in text
        seeds.append(seed)
    assert seeds[0] != seeds[1]
    assert not hasattr(rc, "DEFAULT_SEED")


def test_the_out_folder_must_be_new_or_empty(tmp_path, runs):
    batch = _batch(tmp_path, runs, [REF, REF, REF])
    (tmp_path / "used").mkdir()
    (tmp_path / "used" / "answers.json").write_text("{}")
    with pytest.raises(SystemExit):
        rc.main([str(batch), "--out", str(tmp_path / "used")])


# ------------------------------------------------------------------------------------------------- --apply


@pytest.fixture
def judged(tmp_path, runs):
    """A check of a batch on a copy of the dev task set: plain (fixed and adaptive agree on the sampling's other
    answer) and hf (single and fixed agree on the censoring's)."""
    tasks = tmp_path / "tasks"
    shutil.copytree(DEV, tasks)
    _batch(tmp_path, runs, [REF, SAMPLING, SAMPLING], task_set=str(tasks))
    batch = _batch(tmp_path, runs, [CENSORING, CENSORING, HF_REF], task=HF, task_set=str(tasks))
    out = tmp_path / "check"
    assert rc.main([str(batch), "--out", str(out)]) == 0
    key = _key(out)
    assert sorted(key["tasks"]) == [HF.name, PLAIN.name] and key["task_set"] == str(tasks.resolve())
    return tasks, out, key


def _answer(out, key, picks):
    """Write answers.json: ``picks`` maps a task id to "systems", "reference" or a list of answers by item."""
    answers = {}
    for item in key["items"]:
        how = picks.get(item["task_id"])
        if how == "systems":
            answers[item["id"]] = _other(item["reference"])
        elif how == "reference":
            answers[item["id"]] = item["reference"]
        elif isinstance(how, dict):
            answers[item["id"]] = how.get(item["id"], _other(item["reference"]))
        else:
            answers[item["id"]] = None
    (out / "answers.json").write_text(json.dumps(answers))


def _files(folder):
    return {p.relative_to(folder): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


@pytest.mark.demo_data
def test_apply_corrects_a_task_only_when_every_item_of_it_picked_the_systems(judged, tmp_path, capsys):
    from clinforma.eval.check_task import load_task
    from clinforma.eval.scorer import evaluate_config, prepare

    tasks, out, key = judged
    plain_items = key["tasks"][PLAIN.name]["items"]
    # hf: every item the systems' labelling; plain: all but one, which is "unsure"
    _answer(out, key, {HF.name: "systems", PLAIN.name: {plain_items[0]: "unsure"}})
    copy = tmp_path / "corrected"
    capsys.readouterr()
    assert rc.main(["--apply", str(out / "answers.json"), "--copy-to", str(copy)]) == 0
    printed = capsys.readouterr().out
    assert "tasks corrected: 1 of 2" in printed
    # the whole task set is copied; only hf's reference.yaml and timelines.yaml change
    before, after = _files(tasks), _files(copy)
    assert set(after) == set(before)
    changed = {p for p in after if after[p] != before[p]}
    assert changed == {Path(HF.name) / "reference.yaml", Path(HF.name) / "timelines.yaml"}
    assert (copy / HF.name / "reference.yaml").read_text() == CENSORING
    # hidden patients that differed take the config's rows; the others keep theirs
    old, new = load_task(tasks / HF.name), load_task(copy / HF.name)
    differing = set(key["tasks"][HF.name]["shown"]["hidden"])
    for p_old, p_new in zip(old.timelines.patients, new.timelines.patients):
        assert p_old.events == p_new.events and p_old.note == p_new.note and p_old.probes == p_new.probes
        assert (p_old.expected != p_new.expected) == (p_old.subject_id in differing)
    # scored against the copy, the agreeing systems' config is now right, and the old reference is not
    te = prepare(new)
    assert evaluate_config(te, CENSORING).correct and not evaluate_config(te, HF_REF).correct
    corrections = json.loads((out / "corrections.json").read_text())
    assert [c["task_id"] for c in corrections["corrected"]] == [HF.name]
    assert [c["task_id"] for c in corrections["left"]] == [PLAIN.name]
    assert corrections["left"][0]["answers"][plain_items[0]] == "unsure"
    assert corrections["corrected"][0]["config_label"] == "single"
    assert corrections["corrected"][0]["hidden_patients_changed"] == sorted(differing)


@pytest.mark.demo_data
@pytest.mark.parametrize("plain", ["reference", None])
def test_the_reference_s_letter_or_no_answer_leaves_the_task(judged, tmp_path, capsys, plain):
    tasks, out, key = judged
    _answer(out, key, {HF.name: "reference", PLAIN.name: plain})
    copy = tmp_path / "corrected"
    assert rc.main(["--apply", str(out / "answers.json"), "--copy-to", str(copy)]) == 0
    assert _files(copy) == _files(tasks)
    corrections = json.loads((out / "corrections.json").read_text())
    assert corrections["corrected"] == [] and len(corrections["left"]) == 2
    assert "tasks corrected: 0 of 2" in capsys.readouterr().out


@pytest.mark.demo_data
def test_apply_stops_when_a_hidden_patient_that_did_not_differ_would_change(judged, tmp_path, capsys):
    tasks, out, key = judged
    _answer(out, key, {HF.name: "systems"})
    # the task set changed after the check: a hidden patient the systems did not change now expects other rows
    differing = set(key["tasks"][HF.name]["shown"]["hidden"])
    spec = yaml.safe_load((tasks / HF.name / "timelines.yaml").read_text())
    p = next(p for p in spec["patients"] if p["subject_id"] not in differing and p["expected"])
    p["expected"][0]["label"] = not p["expected"][0]["label"]
    (tasks / HF.name / "timelines.yaml").write_text(yaml.safe_dump(spec, sort_keys=False))
    with pytest.raises(SystemExit):
        rc.main(["--apply", str(out / "answers.json"), "--copy-to", str(tmp_path / "corrected")])
    assert "did not differ" in capsys.readouterr().err


@pytest.mark.demo_data
def test_apply_refuses_bad_answers_and_places_it_may_not_write(judged, tmp_path, capsys):
    tasks, out, key = judged
    for answers in ({"item-999": "A"}, {key["items"][0]["id"]: "maybe"}):
        (out / "answers.json").write_text(json.dumps(answers))
        with pytest.raises(SystemExit):
            rc.main(["--apply", str(out / "answers.json"), "--copy-to", str(tmp_path / "new")])
    _answer(out, key, {})
    (tmp_path / "full").mkdir()
    (tmp_path / "full" / "x").write_text("")
    for where in (tmp_path / "full", DEV / "copy", REPO_ROOT / "eval" / "tasks" / "heldout" / "copy",
                  tasks / "copy"):
        with pytest.raises(SystemExit):
            rc.main(["--apply", str(out / "answers.json"), "--copy-to", str(where)])
    assert not (DEV / "copy").exists() and not (tasks / "copy").exists()
    with pytest.raises(SystemExit):
        rc.main(["--apply", str(out / "answers.json")])             # --copy-to is required
    capsys.readouterr()


@pytest.mark.demo_data
def test_a_heldout_check_and_apply_print_counts_only(tmp_path, runs, capsys):
    tasks = tmp_path / "tasks"
    shutil.copytree(DEV, tasks)
    batch = _batch(tmp_path, runs, [CENSORING, CENSORING, HF_REF], task=HF, task_set=str(tasks), name="heldout-x")
    out = tmp_path / "check"
    assert rc.main([str(batch), "--out", str(out)]) == 0
    key = _key(out)
    assert key["heldout"] is True
    _answer(out, key, {HF.name: "systems"})
    assert rc.main(["--apply", str(out / "answers.json"), "--copy-to", str(tmp_path / "corrected")]) == 0
    printed = capsys.readouterr()
    text = printed.out + printed.err
    assert "tasks corrected: 1 of 1" in text
    for secret in (HF.name, "hf_readmission", "patient 9", *SYSTEMS):
        assert secret not in text, secret


@pytest.mark.demo_data
def test_a_batch_rescored_with_s1_leaves_the_rows_in_its_spans_out(tmp_path, runs):
    from clinforma.eval.scorer import Span

    te = rc.prepared(HF)
    demo = rc.differing_subjects(te, rc.config_rows(te, CENSORING))["demo"]
    assert demo
    spans = [Span(sid, datetime(1900, 1, 1), datetime(2300, 1, 1)) for sid in demo]   # every row of those patients
    batch = _batch(tmp_path, runs, [HF_REF, CENSORING, CENSORING], task=HF)
    variant = {"same_minute_free": True, "excluded_demo_spans": [sp.to_json() for sp in spans]}
    (batch / "rescore.json").write_text(json.dumps({"task_root": None, "variant": variant}))
    out = tmp_path / "check"
    assert rc.main([str(batch), "--out", str(out)]) == 0
    key = _key(out)
    assert key["excluded_demo_spans"] == [sp.to_json() for sp in sorted(spans)]
    assert {i["source"] for i in key["items"]} == {"hidden"}
    assert key["tasks"][HF.name]["differing"]["demo"]["total"] == 0
