import hashlib
import importlib.util
import json
import shutil
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

import pytest
import yaml

from clinforma.eval import fulldata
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
MORT = DEV / "meds_dev_mortality_in_icu"
MORT_REF = (MORT / "reference.yaml").read_text()
# the final config of fixed and adaptive on run 0 of dev-m8f (sha 463b832bef): the reference's rows on the demo data
# and on the hidden patients, 1-9 rows only on each side on the full data
MORT_RUN = """predicates:
  icu_admission: {code: {regex: "^ICU_ADMISSION//.*"}}
  icu_discharge: {code: {regex: "^ICU_DISCHARGE//.*"}}
  death: {code: MEDS_DEATH}
trigger: icu_admission
windows:
  input:
    start: null
    end: trigger + 24h
    start_inclusive: True
    end_inclusive: True
    index_timestamp: end
  gap:
    start: trigger
    end: start + 48h
    start_inclusive: True
    end_inclusive: True
    has:
      icu_discharge: (None, 0)
      death: (None, 0)
  target:
    start: input.end
    end: start -> icu_discharge
    start_inclusive: False
    end_inclusive: True
    label: death
"""
assert hashlib.sha256(MORT_RUN.encode()).hexdigest().startswith("463b832bef")
DEMO_BUILD = {"dataset_name": "MIMIC-IV", "dataset_version": "2.2:0.5.0", "n_shards": 3, "n_subjects": 100}


@pytest.fixture
def runs(tmp_path, monkeypatch):
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    return tmp_path / "runs"


@pytest.fixture
def refs(tmp_path, monkeypatch):
    """Where a held-out check must write (results/eval/heldout-refs/, ignored by git and closed to sessions by the
    deny rules), here inside tmp_path."""
    folder = tmp_path / "results" / "eval" / "heldout-refs"
    monkeypatch.setattr(rc, "HELDOUT_OUT", folder)
    return folder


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


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _entry(digest, ref_digest, counts, reference=False):
    """A config's entry in a scores file: ``digest`` and ``ref_digest`` are a digest or a pair (strict, S1); a None
    digest is a config that did not run on the full data; ``counts`` are the rows only the reference has, only the
    config has, and the label changes, when the config differs."""
    if digest is None:
        return {"reference": reference, "runs": False, "error_type": "AcesError"}
    out = {"reference": reference, "runs": True}
    for i, sfx in enumerate(("", "_s1")):
        d = digest if isinstance(digest, str) else digest[i]
        r = ref_digest if isinstance(ref_digest, str) else ref_digest[i]
        c = (0, 0, 0) if d == r else counts
        out.update({f"digest{sfx}": d, f"equal{sfx}": d == r, f"n_only_reference{sfx}": c[0],
                    f"n_only_config{sfx}": c[1], f"n_label_differs{sfx}": c[2]})
    return out


def _full(batch, runs, digests, *, ref_digest="R", counts=(12, "1-9", 0), variant="strict", dataset=None):
    """Make ``batch`` a folder that ``fullscore apply`` wrote: a scores file in which the final config of each system
    has the digest ``digests[system]`` (a config with the reference's text has the reference's), and fullscore.json,
    which names the file. Returns the scores file."""
    dataset = fulldata.FULL_BUILD if dataset is None else dataset
    rows = [json.loads(line) for line in (batch / "scores.jsonl").read_text().splitlines()]
    tasks, manifest = {}, []
    for r in rows:
        folder = (DEV if r["task_set"] == "dev" else Path(r["task_set"])) / r["task_id"]
        ref = _sha((folder / "reference.yaml").read_text())
        task = tasks.setdefault(r["task_id"], {"reference": ref, "reference_runs": True,
                                               "configs": {ref: _entry(ref_digest, ref_digest, None, True)}})
        final = json.loads((runs / r["run_id"] / "state.json").read_text())["final_config"]
        sha = _sha(final) if final and final.strip() else None
        if sha is not None and sha not in task["configs"]:
            task["configs"][sha] = _entry(digests[r["system"]], ref_digest, counts)
        manifest.append({"label": r["system"], "system": r["system"], "task_id": r["task_id"],
                         "run_index": r["run_index"], "run_id": r["run_id"], "audited": False, "final": sha,
                         "pre_audit": sha})
        r["full_equal"] = task["configs"][sha].get("equal") if sha else None
    scores = batch.parent / f"{batch.name}-full_scores.json"
    scores.write_text(json.dumps({"format": "clinforma-fullscore/1", "dataset": dataset, "tasks": tasks,
                                  "manifest": {"batch": batch.name, "runs": manifest}}))
    (batch / "fullscore.json").write_text(json.dumps({
        "source": str(batch), "variant": variant, "heldout": "heldout" in batch.name,
        "scores": {"file": str(scores), "sha256": hashlib.sha256(scores.read_bytes()).hexdigest(),
                   "dataset": dataset, "full_data": fulldata.is_full_build(dataset)}}))
    (batch / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    return scores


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
@pytest.mark.parametrize("full", [True, False])
def test_items_name_no_system_and_no_score_and_hide_the_hidden_patients_notes(tmp_path, runs, full):
    batch = _batch(tmp_path, runs, [CENSORING, CENSORING, HF_REF], task=HF)
    if full:
        _full(batch, runs, {"single": "S", "fixed": "S", "adaptive": "R"})
    out = tmp_path / "check"
    rc.main([str(batch), "--out", str(out)])
    header, md = (out / "items.md").read_text().lower().split("\n## ", 1)
    for word in (*SYSTEMS, "correct", "score", "reference", "expected", "run_id", "probes", "kind"):
        assert word not in md, word
    for word in (*SYSTEMS, "reference", "expected", "kind"):           # the header may carry the preview stamp
        assert word not in header, word
    assert ("demo preview" in header) is not full
    assert "labelling a" in md and "labelling b" in md and HF.name in md
    task = yaml.safe_load((HF / "timelines.yaml").read_text())
    shown = {i["subject_id"] for i in _key(out)["items"] if i["source"] == "hidden"}
    assert shown
    for p in task["patients"]:
        if p["subject_id"] in shown and p.get("note"):
            assert p["note"].lower() not in md
    for item in _key(out)["items"]:
        shown = item["configs"] if item["source"] == "config" else item["rows"]
        assert shown[item["reference"]] != shown[_other(item["reference"])]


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


EXPLORATORY_1 = "exploratory: plan §13 uses run 0; these items come from run index 1"


@pytest.mark.demo_data
def test_a_check_of_another_run_index_than_0_warns_and_everything_it_writes_says_so(tmp_path, runs, capsys):
    # plan §13 looks at run 0: another run index is not refused (Dec 4: a process rule warns and labels) but is
    # labelled exploratory, up to the corrections it leads to
    tasks = tmp_path / "tasks"
    shutil.copytree(DEV, tasks)
    batch = _batch(tmp_path, runs, [CENSORING, CENSORING, HF_REF], task=HF, run_index=1, task_set=str(tasks))
    _full(batch, runs, {"single": "S", "fixed": "S", "adaptive": "R"})
    out = tmp_path / "check"
    capsys.readouterr()
    assert rc.main([str(batch), "--runs", "1", "--out", str(out)]) == 0
    printed = capsys.readouterr()
    key = _key(out)
    assert "warning" in printed.err and "run index 1" in printed.err and list(key["tasks"]) == [HF.name]
    assert printed.out.startswith(EXPLORATORY_1 + "\n") and (out / "items.md").read_text().startswith(EXPLORATORY_1)
    assert key["preview"] == EXPLORATORY_1 and key["run_index"] == 1 and key["trigger"] == "full_data"
    _answer(out, key, {HF.name: "systems"})
    assert rc.main(["--apply", str(out / "answers.json"), "--copy-to", str(tmp_path / "corrected")]) == 0
    assert capsys.readouterr().out.startswith(EXPLORATORY_1 + "\n")
    corrections = json.loads((out / "corrections.json").read_text())
    assert corrections["preview"] == EXPLORATORY_1 and corrections["run_index"] == 1
    assert [c["task_id"] for c in corrections["corrected"]] == [HF.name]


def test_the_stamp_of_the_corrections_says_what_makes_a_check_other_than_plan_13_s():
    full = {"trigger": "full_data", "run_index": 0}
    assert rc.check_stamp(full) == (None, "full_data")
    assert rc.check_stamp({**full, "run_index": 1}) == (EXPLORATORY_1, "full_data")
    assert rc.check_stamp({**full, "run_index": 1, "preview": EXPLORATORY_1}) == (EXPLORATORY_1, "full_data")
    stamp, trigger = rc.check_stamp({"run_index": 1})            # a key.json written before the trigger was
    assert trigger == "demo" and stamp.startswith(fulldata.PREVIEW_STAMP + "\n")
    assert stamp.splitlines()[1:] == [rc.DEMO_TRIGGER.format(why=rc.NO_TRIGGER), EXPLORATORY_1]


def _section(out, item_id):
    """The part of items.md that shows one item."""
    return (out / "items.md").read_text().split(f"## {item_id}\n", 1)[1].split("\n## ", 1)[0]


def _columns(section):
    """The rows of a config item's side-by-side block: (marked, A's line, B's line)."""
    block = section.split("```text\n", 1)[1].split("\n```", 1)[0].splitlines()
    out = []
    for line in block[1:]:                       # the first row names the columns
        a, b = line[2:].split(" |", 1)
        out.append((line.startswith("*"), a.rstrip(), b[1:] if b.startswith(" ") else b))
    return out


# CENSORING with what ACES reads the same as its absence written out (es-aces 0.8.2, aces/config.py: the defaults of
# PlainPredicateConfig, WindowConfig and EventConfig; a value bound's *_inclusive is read as a truth value)
CENSORING_SPELLED = CENSORING.replace(
    "  death:\n    code: MEDS_DEATH\n",
    "  death:\n    code: MEDS_DEATH\n    value_min: null\n    value_max: null\n    value_min_inclusive: null\n"
    "    value_max_inclusive: false\n    static: false\n").replace(
    "trigger: admission\n", "trigger: {predicate: admission, every: null, until: null}\n").replace(
    "    label: admission\n", "    label: admission\n    has: {}\n").replace(
    "  adult:\n    start: end - 6570d\n",
    "  adult:\n    label: null\n    index_timestamp: null\n    start: end - 6570d\n")
assert CENSORING_SPELLED.count("null") == CENSORING.count("null") + 7 and "has: {}" in CENSORING_SPELLED
HYPO_REF = (DEV / "meds_dev_hyponatremia" / "reference.yaml").read_text()


def _yaml12(text):
    """A config as ACES reads it (YAML 1.2)."""
    from ruamel.yaml import YAML

    return YAML(typ="safe", pure=True).load(text)


def test_a_config_is_written_the_same_however_its_author_spelled_what_aces_reads_the_same():
    # the MEDS-DEV reference writes value_min: null and value_max: 135, where a system may leave value_min out and
    # write 135.0: a row marked for that would tell which config is the reference
    text = rc.canonical_config(HYPO_REF)
    respelled = HYPO_REF.replace("    value_min: null\n", "").replace("value_max: 135\n", "value_max: 135.0\n")
    assert respelled != HYPO_REF and rc.canonical_config(respelled) == text
    # a bound's *_inclusive is read as a truth value: no value is false; the item writes it out, since whether the
    # bound itself counts is part of what the judge checks
    assert rc.canonical_config(respelled.replace("    value_max_inclusive: False\n", "")) == text
    assert "value_min" not in text and text.count("value_max: 135.0\n    value_max_inclusive: false\n") == 3
    assert rc.canonical_config(CENSORING_SPELLED) == rc.canonical_config(CENSORING)
    # what ACES reads otherwise stays apart
    assert rc.canonical_config(HYPO_REF.replace("value_max_inclusive: False", "value_max_inclusive: True")) != text
    assert rc.canonical_config(HYPO_REF.replace("value_max: 135\n", "value_max: 136\n")) != text
    # the text reads back, as ACES reads it, as the config without what ACES reads for nothing
    for path in sorted(DEV.glob("*/reference.yaml")) + sorted(DEV.glob("*/alternatives/*.yaml")):
        assert _yaml12(rc.canonical_config(path.read_text())) == rc.aces_form(_yaml12(path.read_text())), path


def test_a_string_that_yaml_1_2_reads_as_another_type_is_quoted():
    # PyYAML writes YAML 1.1, where 1e3 or 0o17 is a string; ACES reads YAML 1.2, where they are numbers
    config = ("predicates:\n  p1: {code: '1e3'}\n  '0o17': {code: '+.5'}\n  p3: {code: '1E3', value_min: 1}\n"
              "  p4: {code: 'yes'}\ntrigger: p1\n")
    text = rc.canonical_config(config)
    assert _yaml12(text) == rc.aces_form(_yaml12(config))
    assert _yaml12(text)["predicates"]["0o17"]["code"] == "+.5"


@pytest.mark.demo_data
def test_each_task_looked_at_ends_with_its_two_configs_side_by_side(tmp_path, runs):
    # the config a correction takes is the systems' first, CENSORING_SPELLED, the same config as CENSORING
    batch = _batch(tmp_path, runs, [CENSORING_SPELLED, CENSORING, HF_REF], task=HF)
    _full(batch, runs, {"single": "S", "fixed": "S", "adaptive": "R"}, counts=(12, "1-9", 0))
    out = tmp_path / "check"
    assert rc.main([str(batch), "--out", str(out), "--seed", "3"]) == 0
    key = _key(out)
    entry = key["tasks"][HF.name]
    item = next(i for i in key["items"] if i["source"] == "config")
    assert [i["id"] for i in key["items"] if i["source"] == "config"] == [entry["items"][-1]] == [item["id"]]
    ref, sys_ = item["reference"], _other(item["reference"])
    assert item["configs"] == {ref: rc.canonical_config(HF_REF), sys_: rc.canonical_config(CENSORING)}
    assert item["counts"] == {"on": "full_data", "only": {ref: 12, sys_: "1-9"}, "label_differs": 0}
    section = _section(out, item["id"])
    assert f"rows only {ref} gives: 12\n" in section and f"rows only {sys_} gives: 1-9\n" in section
    # both written the same way: no metadata (the reference's description), no comment (the alternative's), one
    # spelling of true and false, one order of keys
    block = section.split("```text\n", 1)[1]
    for text in ("metadata", "description", "excluded", "The other answer", "only that decision", "True", "False"):
        assert text not in block, text
    assert rc.canonical_config(HF_REF.replace("True", "true").replace("False", "false")) == item["configs"][ref]
    # side by side: every line of each config in its column, and only the lines that differ marked
    rows = _columns(section)
    for i, letter in enumerate("AB", start=1):
        assert [r[i] for r in rows if r[i]] == item["configs"][letter].splitlines()
    marked = {(r[1] or r[2]).strip() for r in rows if r[0]}
    assert marked == {"has:", "death: (None, 0)"}                     # the reference's target leaves out deaths
    assert all(not r[1] or not r[2] for r in rows if r[0])           # each on one side only


@pytest.mark.demo_data
def test_the_config_item_shows_counts_from_1_to_9_as_1_9_and_withheld_counts_as_withheld(tmp_path, runs):
    batch = _batch(tmp_path, runs, [MORT_REF, MORT_RUN, MORT_RUN], task=MORT)
    _full(batch, runs, {"single": "R", "fixed": "S", "adaptive": "S"}, counts=("1-9", None, 3))
    out = tmp_path / "check"
    assert rc.main([str(batch), "--out", str(out)]) == 0
    (item,) = _key(out)["items"]
    ref, sys_ = item["reference"], _other(item["reference"])
    assert item["counts"] == {"on": "full_data", "only": {ref: "1-9", sys_: None}, "label_differs": "1-9"}
    section = _section(out, item["id"])
    assert f"rows only {ref} gives: 1-9\n" in section and f"rows only {sys_} gives: withheld\n" in section
    assert "with different labels): 1-9\n" in section and " 3\n" not in section


@pytest.mark.demo_data
def test_without_full_data_scores_the_config_item_gives_the_demo_counts(tmp_path, runs):
    batch = _batch(tmp_path, runs, [REF, SAMPLING, SAMPLING])
    out = tmp_path / "check"
    assert rc.main([str(batch), "--out", str(out)]) == 0
    item = next(i for i in _key(out)["items"] if i["source"] == "config")
    ref, sys_ = item["reference"], _other(item["reference"])
    te = rc.prepared(PLAIN)
    ref_demo, sys_demo = rc.reference_rows(te)[0], rc.config_rows(te, SAMPLING)[0]
    extra = sum((sys_demo - ref_demo).values())                     # SAMPLING adds later stays, changes no label
    assert extra > 0 and not ref_demo - sys_demo
    assert item["counts"] == {"on": "demo", "only": {ref: 0, sys_: extra}, "label_differs": 0}
    section = _section(out, item["id"])
    assert "On the 100 demo patients" in section and f"rows only {sys_} gives: {extra}\n" in section


@pytest.mark.demo_data
def test_the_config_item_s_letters_come_from_the_seed(tmp_path, runs):
    batch = _batch(tmp_path, runs, [MORT_REF, MORT_RUN, MORT_RUN], task=MORT)
    _full(batch, runs, {"single": "R", "fixed": "S", "adaptive": "S"})
    letters = []
    for seed in range(6):
        rc.main([str(batch), "--out", str(tmp_path / f"s{seed}"), "--seed", str(seed)])
        (item,) = _key(tmp_path / f"s{seed}")["items"]
        letters.append(item["reference"])
        section = _section(tmp_path / f"s{seed}", item["id"])
        assert [r[2] for r in _columns(section) if r[2]] == item["configs"]["B"].splitlines()
    assert set(letters) == {"A", "B"}


def test_a_config_item_shows_nothing_that_depends_on_which_letter_is_the_reference_s(tmp_path):
    # what it shows stands under the letters (the two configs, the rows only each gives) or holds for both (the label
    # changes); which letter is the reference's, and where the task folder lies, change nothing in it
    item = {"id": "item-001", "task_id": "t", "folder": str(tmp_path / "tasks" / "t"), "subject_id": None,
            "source": "config", "kind": None, "reference": "A",
            "configs": {"A": rc.canonical_config(REF), "B": rc.canonical_config(SAMPLING)},
            "counts": {"on": "full_data", "only": {"A": 12, "B": "1-9"}, "label_differs": None}}
    shown = rc.item_markdown(item, tmp_path, [])
    assert rc.item_markdown({**item, "reference": "B", "folder": str(tmp_path / "elsewhere")}, tmp_path, []) == shown
    text = "\n".join(shown)
    assert "rows only A gives: 12\n" in text and "rows only B gives: 1-9\n" in text
    assert "with different labels): withheld\n" in text
    assert "tasks" not in text and not any(tmp_path.iterdir())         # no folder named, nothing written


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
    assert "FOR HOWIE" not in md and "for_howies_eyes" not in (out / "key.json").read_text()   # a development batch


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


# ------------------------------------------------------------------------------------------------ the full data


@pytest.mark.demo_data
def test_a_task_is_looked_at_when_two_systems_agree_on_the_full_data_and_the_hidden_patients(tmp_path, runs, capsys):
    # dev-m8f, meds_dev_mortality_in_icu, run 0: fixed and adaptive share a config that gives the reference's rows on
    # the demo data and on the hidden patients, and other rows on the full data; plan §13 looks at the task
    batch = _batch(tmp_path, runs, [MORT_REF, MORT_RUN, MORT_RUN], task=MORT)
    te = rc.prepared(MORT)
    assert rc.config_rows(te, MORT_RUN) == rc.reference_rows(te)
    _full(batch, runs, {"single": "R", "fixed": "S", "adaptive": "S"}, counts=("1-9", "1-9", 0))
    out = tmp_path / "check"
    capsys.readouterr()
    assert rc.main([str(batch), "--out", str(out)]) == 0
    key = _key(out)
    assert key["trigger"] == "full_data" and "preview" not in key
    assert key["scores"]["sha256"] == json.loads((batch / "fullscore.json").read_text())["scores"]["sha256"]
    entry = key["tasks"][MORT.name]
    assert entry["labels"] == ["fixed", "adaptive"] and entry["config"] == MORT_RUN
    assert entry["full"] == {"equal": False, "only_reference": "1-9", "only_config": "1-9", "label_differs": 0}
    assert entry["differing"]["hidden"]["total"] == entry["differing"]["demo"]["total"] == 0
    printed = capsys.readouterr()
    assert "tasks looked at: 1 of 1" in printed.out and fulldata.PREVIEW_STAMP not in printed.out + printed.err


@pytest.mark.demo_data
@pytest.mark.parametrize("digests, looked_at", [
    ({"single": "R", "fixed": "S", "adaptive": "S"}, True),
    ({"single": "R", "fixed": "S", "adaptive": "T"}, False),      # they agree on the demo, not on the full data
    ({"single": "R", "fixed": None, "adaptive": None}, False),    # neither ran on the full data
])
def test_configs_are_grouped_by_their_digest_on_the_full_data_not_by_their_demo_rows(tmp_path, runs, digests,
                                                                                    looked_at):
    other = SAMPLING + "\n# the same answer, written otherwise\n"
    batch = _batch(tmp_path, runs, [REF, SAMPLING, other])
    _full(batch, runs, digests)
    assert rc.main([str(batch), "--out", str(tmp_path / "check")]) == 0
    key = _key(tmp_path / "check")
    assert list(key["tasks"]) == ([PLAIN.name] if looked_at else []) and key["trigger"] == "full_data"
    if looked_at:
        assert key["tasks"][PLAIN.name]["config_texts_differ"] is True


@pytest.mark.demo_data
def test_agreement_on_the_full_data_needs_the_same_rows_on_the_hidden_patients(tmp_path, runs):
    batch = _batch(tmp_path, runs, [REF, SAMPLING, BOUNDARY])
    _full(batch, runs, {"single": "R", "fixed": "S", "adaptive": "S"})
    assert rc.main([str(batch), "--out", str(tmp_path / "check")]) == 0
    assert _key(tmp_path / "check")["tasks"] == {}


@pytest.mark.demo_data
def test_the_reference_s_rows_on_the_full_data_with_other_hidden_rows_are_looked_at(tmp_path, runs):
    batch = _batch(tmp_path, runs, [REF, BOUNDARY, BOUNDARY])
    _full(batch, runs, {"single": "R", "fixed": "R", "adaptive": "R"})
    assert rc.main([str(batch), "--out", str(tmp_path / "check")]) == 0
    entry = _key(tmp_path / "check")["tasks"][PLAIN.name]
    assert entry["full"]["equal"] is True and entry["differing"]["hidden"]["total"] == 1


@pytest.mark.demo_data
@pytest.mark.parametrize("variant, looked_at", [("strict", True), ("s1", False)])
def test_a_folder_scored_with_s1_compares_the_digests_under_s1(tmp_path, runs, variant, looked_at):
    batch = _batch(tmp_path, runs, [MORT_REF, MORT_RUN, MORT_RUN], task=MORT)
    _full(batch, runs, {"single": ("R", "R1"), "fixed": ("S", "R1"), "adaptive": ("S", "R1")},
          ref_digest=("R", "R1"), variant=variant)
    assert rc.main([str(batch), "--out", str(tmp_path / "check")]) == 0
    key = _key(tmp_path / "check")
    assert list(key["tasks"]) == ([MORT.name] if looked_at else []) and key["scores"]["variant"] == variant


@pytest.mark.demo_data
def test_a_batch_without_full_data_scores_falls_back_to_the_demo_and_says_so(tmp_path, runs, capsys):
    batch = _batch(tmp_path, runs, [MORT_REF, MORT_RUN, MORT_RUN], task=MORT)
    out = tmp_path / "check"
    capsys.readouterr()
    assert rc.main([str(batch), "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    key = _key(out)
    assert key["trigger"] == "demo" and key["scores"] is None and key["tasks"] == {}   # §13's task is missed
    for text in (printed, (out / "items.md").read_text(), key["preview"]):
        assert text.startswith(fulldata.PREVIEW_STAMP) and "not by their rows on full MIMIC-IV" in text


@pytest.mark.demo_data
def test_a_folder_scored_on_another_build_uses_its_digests_and_is_stamped(tmp_path, runs, capsys):
    batch = _batch(tmp_path, runs, [MORT_REF, MORT_RUN, MORT_RUN], task=MORT)
    _full(batch, runs, {"single": "R", "fixed": "S", "adaptive": "S"}, dataset=DEMO_BUILD)
    out = tmp_path / "check"
    capsys.readouterr()
    assert rc.main([str(batch), "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    key = _key(out)
    assert key["trigger"] == "full_data" and list(key["tasks"]) == [MORT.name]
    assert printed.startswith(fulldata.PREVIEW_STAMP) and "2.2:0.5.0" in printed
    assert key["preview"] == fulldata.check(batch)


@pytest.mark.demo_data
def test_a_heldout_batch_without_full_data_scores_is_refused_unless_a_preview_is_asked_for(tmp_path, runs, capsys,
                                                                                            refs):
    tasks = tmp_path / "tasks"
    shutil.copytree(DEV, tasks)
    batch = _batch(tmp_path, runs, [CENSORING, CENSORING, HF_REF], task=HF, task_set=str(tasks), name="heldout-x")
    out = refs / "check"
    with pytest.raises(SystemExit):
        rc.main([str(batch), "--out", str(out)])
    err = capsys.readouterr().err
    assert "fullscore apply" in err and "--demo-preview" in err and not out.exists()
    assert rc.main([str(batch), "--out", str(out), "--demo-preview"]) == 0
    printed = capsys.readouterr()
    assert printed.out.startswith(fulldata.PREVIEW_STAMP) and _key(out)["trigger"] == "demo"
    for secret in (HF.name, *SYSTEMS):
        assert secret not in printed.out + printed.err


@pytest.mark.demo_data
@pytest.mark.parametrize("record", ["rescore.json", "fullscore.json"])
def test_a_batch_that_a_record_calls_heldout_is_checked_as_heldout(tmp_path, runs, capsys, refs, record):
    # rows, folder name and task folders say development; the batch's own record (rescore, or fullscore apply)
    # says held-out: the record counts
    tasks = tmp_path / "tasks"
    shutil.copytree(DEV, tasks)
    batch = _batch(tmp_path, runs, [CENSORING, CENSORING, HF_REF], task=HF, task_set=str(tasks))
    if record == "rescore.json":
        (batch / record).write_text(json.dumps({"task_root": None, "heldout": True, "variant": {}}))
        with pytest.raises(SystemExit):                      # held-out, and no full-data scores
            rc.main([str(batch), "--out", str(refs / "refused")])
        assert "--demo-preview" in capsys.readouterr().err and not (refs / "refused").exists()
    else:
        _full(batch, runs, {"single": "S", "fixed": "S", "adaptive": "R"})
        info = json.loads((batch / record).read_text())
        assert info["heldout"] is False
        (batch / record).write_text(json.dumps({**info, "heldout": True}))
    out = refs / "check"
    assert rc.main([str(batch), "--out", str(out), "--demo-preview"]) == 0
    assert _key(out)["heldout"] is True and list(_key(out)["tasks"]) == [HF.name]
    printed = capsys.readouterr()
    assert HF.name not in printed.out + printed.err


@pytest.mark.demo_data
def test_the_scores_file_must_be_the_one_the_folder_was_scored_with(tmp_path, runs, capsys):
    batch = _batch(tmp_path, runs, [MORT_REF, MORT_RUN, MORT_RUN], task=MORT)
    scores = _full(batch, runs, {"single": "R", "fixed": "S", "adaptive": "S"})
    moved = tmp_path / "elsewhere.json"
    scores.rename(moved)
    with pytest.raises(SystemExit):
        rc.main([str(batch), "--out", str(tmp_path / "a")])
    assert "--scores" in capsys.readouterr().err
    assert rc.main([str(batch), "--out", str(tmp_path / "b"), "--scores", str(moved)]) == 0
    assert list(_key(tmp_path / "b")["tasks"]) == [MORT.name]
    other = json.loads(moved.read_text())
    other["tasks"][MORT.name]["configs"][_sha(MORT_RUN)]["digest"] = "R"       # another file: no correction from it
    moved.write_text(json.dumps(other))
    with pytest.raises(SystemExit):
        rc.main([str(batch), "--out", str(tmp_path / "c"), "--scores", str(moved)])
    assert "SHA-256" in capsys.readouterr().err


@pytest.mark.demo_data
def test_runs_and_references_that_changed_since_the_export_are_refused(tmp_path, runs, capsys):
    batch = _batch(tmp_path, runs, [MORT_REF, MORT_RUN, MORT_RUN], task=MORT)
    _full(batch, runs, {"single": "R", "fixed": "S", "adaptive": "S"})
    # another reference: the task folders of --task-root are not those the scores were computed with
    tasks = tmp_path / "tasks"
    shutil.copytree(DEV, tasks)
    (tasks / MORT.name / "reference.yaml").write_text(MORT_RUN)
    with pytest.raises(SystemExit):
        rc.main([str(batch), "--out", str(tmp_path / "a"), "--task-root", str(tasks)])
    err = capsys.readouterr().err
    assert "the reference of 1 task(s) is not the one" in err and "run(s)" not in err and MORT.name not in err
    # another final config: the run is not the one that was scored
    state = runs / f"adaptive-{MORT.name}-r0" / "state.json"
    state.write_text(json.dumps({"system": "adaptive", "final_config": MORT_RUN + "\n# changed\n"}))
    with pytest.raises(SystemExit):
        rc.main([str(batch), "--out", str(tmp_path / "b")])
    err = capsys.readouterr().err
    assert "1 run(s) of the batch are not the runs" in err and MORT.name not in err
    assert not (tmp_path / "a").exists() and not (tmp_path / "b").exists()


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


def _task_files(copy):
    """The files of a corrected copy apart from the corrections.json that --apply writes into it."""
    files = _files(copy)
    assert Path("corrections.json") in files
    return {p: b for p, b in files.items() if p != Path("corrections.json")}


def test_patient_items_decide_a_task_and_its_config_item_only_when_it_has_none():
    # plan §13: a task is corrected only when the systems' labelling is picked on every patient shown for it; its
    # config item counts only for a task with no patient item (its configs differ on the full data only)
    def item(item_id, source, reference="A"):
        return {"id": item_id, "source": source, "reference": reference}

    key = {"items": [item("p1", "hidden"), item("p2", "demo", "B"), item("c1", "config"), item("p3", "hidden"),
                     item("c2", "config", "B"), item("c3", "config"), item("p4", "demo")],
           "tasks": {"patients": {"items": ["p1", "p2", "c1"]}, "one_unsure": {"items": ["p3", "c2"]},
                     "config_only": {"items": ["c3"]},
                     "no_config_item": {"items": ["p4"]},          # a key.json written before the config item
                     "no_item": {"items": []}}}
    answers = {"p1": "B", "p2": "A", "c1": "unsure", "p3": "unsure", "c2": "A", "c3": "B", "p4": "B"}
    assert rc.decide(key, answers) == (["patients", "config_only", "no_config_item"], ["one_unsure", "no_item"])
    answers.update(c1="A", c3="A")                       # the reference's config picked on both config items
    assert rc.decide(key, answers) == (["patients", "no_config_item"], ["one_unsure", "config_only", "no_item"])
    del answers["c3"]                                    # no answer
    assert rc.decide(key, answers)[0] == ["patients", "no_config_item"]


@pytest.mark.demo_data
@pytest.mark.parametrize("config_answer", ["unsure", "reference", None])
def test_a_task_with_patient_items_is_corrected_whatever_its_config_item_says(judged, tmp_path, config_answer):
    tasks, out, key = judged
    items = {i["id"]: i for i in key["items"]}
    (config_item,) = [i for i in key["tasks"][HF.name]["items"] if items[i]["source"] == "config"]
    answer = items[config_item]["reference"] if config_answer == "reference" else config_answer
    _answer(out, key, {HF.name: {config_item: answer}})      # every patient item of hf: the systems' labelling
    assert rc.main(["--apply", str(out / "answers.json"), "--copy-to", str(tmp_path / "corrected")]) == 0
    corrections = json.loads((out / "corrections.json").read_text())
    assert [c["task_id"] for c in corrections["corrected"]] == [HF.name]
    assert corrections["corrected"][0]["answers"][config_item] == answer
    assert corrections["corrected"][0]["decided_by"] == "patient items"
    assert (tmp_path / "corrected" / HF.name / "reference.yaml").read_text() == CENSORING


@pytest.mark.demo_data
def test_apply_corrects_a_task_only_when_every_patient_item_of_it_picked_the_systems(judged, tmp_path, capsys):
    from clinforma.eval.check_task import load_task
    from clinforma.eval.scorer import evaluate_config, prepare

    tasks, out, key = judged
    plain_items = key["tasks"][PLAIN.name]["items"]
    assert next(i for i in key["items"] if i["id"] == plain_items[0])["source"] != "config"
    # hf: every item the systems' labelling; plain: all but one patient item, which is "unsure"
    _answer(out, key, {HF.name: "systems", PLAIN.name: {plain_items[0]: "unsure"}})
    copy = tmp_path / "corrected"
    capsys.readouterr()
    assert rc.main(["--apply", str(out / "answers.json"), "--copy-to", str(copy)]) == 0
    printed = capsys.readouterr().out
    assert "tasks corrected: 1 of 2" in printed
    # the whole task set is copied; only hf's reference.yaml and timelines.yaml change
    before, after = _files(tasks), _task_files(copy)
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
@pytest.mark.parametrize("pick", ["systems", "reference", "unsure", None])
def test_a_task_that_differs_on_the_full_data_only_is_corrected_through_its_config_item(tmp_path, runs, pick):
    tasks = tmp_path / "tasks"
    shutil.copytree(DEV, tasks)
    batch = _batch(tmp_path, runs, [MORT_REF, MORT_RUN, MORT_RUN], task=MORT, task_set=str(tasks))
    _full(batch, runs, {"single": "R", "fixed": "S", "adaptive": "S"})
    out = tmp_path / "check"
    assert rc.main([str(batch), "--out", str(out)]) == 0
    key = _key(out)
    assert [i["source"] for i in key["items"]] == ["config"]       # no patient differs: the configs are the item
    _answer(out, key, {MORT.name: pick if pick != "unsure" else {key["items"][0]["id"]: "unsure"}})
    copy = tmp_path / "corrected"
    assert rc.main(["--apply", str(out / "answers.json"), "--copy-to", str(copy)]) == 0
    before, after = _files(tasks), _task_files(copy)
    assert set(after) == set(before)
    assert {p for p in after if after[p] != before[p]} == ({Path(MORT.name) / "reference.yaml"}
                                                           if pick == "systems" else set())
    corrections = json.loads((out / "corrections.json").read_text())
    assert [c["task_id"] for c in corrections["corrected"]] == ([MORT.name] if pick == "systems" else [])
    if pick == "systems":
        assert (copy / MORT.name / "reference.yaml").read_text() == MORT_RUN
        assert corrections["corrected"][0]["hidden_patients_changed"] == []
    assert (corrections["corrected"] + corrections["left"])[0]["decided_by"] == "config item"
    assert corrections["trigger"] == "full_data" and corrections["run_index"] == 0         # plan §13's check:
    assert "preview" not in corrections                                                  # no stamp
    assert (copy / "corrections.json").read_bytes() == (out / "corrections.json").read_bytes()


@pytest.mark.demo_data
def test_a_correction_that_changes_no_hidden_patient_keeps_timelines_yaml_as_it_was_written(tmp_path):
    folder = tmp_path / MORT.name
    shutil.copytree(MORT, folder)
    text = (folder / "timelines.yaml").read_text().replace("subject_id: ", "subject_id:   ").replace(
        "label: true}", "label: True}")
    (folder / "timelines.yaml").write_text(text)
    assert rc.rewrite_expected(text, {}) != text                     # a round trip would write it otherwise
    out, changed = rc.corrected_timelines(folder, {"config": MORT_RUN, "shown": {"hidden": []}})
    assert changed == [] and out == text


@pytest.mark.demo_data
def test_apply_carries_the_preview_stamp_of_a_check_on_the_demo(judged, tmp_path, capsys):
    tasks, out, key = judged                    # a development batch without full-data scores
    assert key["preview"].startswith(fulldata.PREVIEW_STAMP) and key["trigger"] == "demo"
    _answer(out, key, {HF.name: "systems"})
    capsys.readouterr()
    copy = tmp_path / "corrected"
    assert rc.main(["--apply", str(out / "answers.json"), "--copy-to", str(copy)]) == 0
    assert capsys.readouterr().out.startswith(key["preview"])
    corrections = json.loads((out / "corrections.json").read_text())
    assert corrections["preview"] == key["preview"] and corrections["trigger"] == "demo"
    # the copy holds the same file, where rescore --task-root and S3 find it
    assert (copy / "corrections.json").read_bytes() == (out / "corrections.json").read_bytes()


@pytest.mark.demo_data
def test_apply_stamps_a_check_whose_key_json_records_no_trigger_as_a_check_on_the_demo(judged, tmp_path, capsys):
    # key.json records no trigger when it was written before the check read the full data: such a check picked
    # its tasks on the demo data
    tasks, out, key = judged
    (out / "key.json").write_text(json.dumps({k: v for k, v in key.items() if k not in ("trigger", "preview")}))
    _answer(out, key, {HF.name: "systems"})
    capsys.readouterr()
    copy = tmp_path / "corrected"
    assert rc.main(["--apply", str(out / "answers.json"), "--copy-to", str(copy)]) == 0
    printed = capsys.readouterr().out
    corrections = json.loads((out / "corrections.json").read_text())
    stamp = corrections["preview"]
    assert list(corrections)[0] == "preview" and corrections["trigger"] == "demo"
    assert stamp.startswith(fulldata.PREVIEW_STAMP + "\n") and "not by their rows on full MIMIC-IV" in stamp
    assert "records no trigger" in stamp and printed.startswith(stamp)
    assert (copy / "corrections.json").read_bytes() == (out / "corrections.json").read_bytes()


@pytest.mark.demo_data
@pytest.mark.parametrize("plain", ["reference", None])
def test_the_reference_s_letter_or_no_answer_leaves_the_task(judged, tmp_path, capsys, plain):
    tasks, out, key = judged
    _answer(out, key, {HF.name: "reference", PLAIN.name: plain})
    copy = tmp_path / "corrected"
    assert rc.main(["--apply", str(out / "answers.json"), "--copy-to", str(copy)]) == 0
    assert _task_files(copy) == _files(tasks)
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


# hf with creatinine results as triggers too: each trigger of a stay ends at its discharge, so the hidden patient
# with a creatinine result (9000101) gets two rows at one prediction time, which timelines.yaml cannot hold
TWO_ROWS = HF_REF.replace("predicates:\n", "predicates:\n  admission_or_creatinine:\n    code: {regex: "
                          "\"^(HOSPITAL_ADMISSION//.*|LAB//RESULT//50912//mg/dL)$\"}\n").replace(
    "trigger: admission", "trigger: admission_or_creatinine")
assert TWO_ROWS.count("admission_or_creatinine") == 2


@pytest.mark.demo_data
@pytest.mark.parametrize("name", ["dev-x", "heldout-x"])
def test_apply_skips_a_task_it_cannot_correct_with_a_warning_and_keeps_the_other_corrections(tmp_path, runs, capsys,
                                                                                            refs, name):
    tasks = tmp_path / "tasks"
    shutil.copytree(DEV, tasks)
    _batch(tmp_path, runs, [REF, BOUNDARY, BOUNDARY], task_set=str(tasks), name=name)
    batch = _batch(tmp_path, runs, [TWO_ROWS, TWO_ROWS, HF_REF], task=HF, task_set=str(tasks), name=name)
    out = (refs if "heldout" in name else tmp_path) / "check"
    assert rc.main([str(batch), "--out", str(out), "--demo-preview"]) == 0
    key = _key(out)
    assert sorted(key["tasks"]) == [HF.name, PLAIN.name] and key["heldout"] is ("heldout" in name)
    _answer(out, key, {HF.name: "systems", PLAIN.name: "systems"})
    copy = tmp_path / "corrected"
    capsys.readouterr()
    assert rc.main(["--apply", str(out / "answers.json"), "--copy-to", str(copy)]) == 0
    printed = capsys.readouterr()
    corrections = json.loads((out / "corrections.json").read_text())
    assert [c["task_id"] for c in corrections["corrected"]] == [PLAIN.name]
    assert [c["task_id"] for c in corrections["skipped"]] == [HF.name] and corrections["left"] == []
    assert "two rows at one prediction time" in corrections["skipped"][0]["why"]
    before, after = _files(tasks), _task_files(copy)
    assert set(after) == set(before)
    assert {p for p in before if after[p] != before[p]} == {Path(PLAIN.name) / "reference.yaml",
                                                             Path(PLAIN.name) / "timelines.yaml"}
    assert "warning" in printed.err and "two rows at one prediction time" in printed.err
    assert "tasks corrected: 1 of 2" in printed.out and "not corrected" in printed.out
    if "heldout" in name:                       # a count, no task named
        assert "1 task(s)" in printed.err and HF.name not in printed.err + printed.out
    else:
        assert HF.name in printed.err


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
def test_a_heldout_check_and_apply_print_counts_only(tmp_path, runs, capsys, refs):
    tasks = tmp_path / "tasks"
    shutil.copytree(DEV, tasks)
    batch = _batch(tmp_path, runs, [CENSORING, CENSORING, HF_REF], task=HF, task_set=str(tasks), name="heldout-x")
    _full(batch, runs, {"single": "S", "fixed": "S", "adaptive": "R"})
    out = refs / "check"
    assert rc.main([str(batch), "--out", str(out)]) == 0
    key = _key(out)
    assert key["heldout"] is True and key["trigger"] == "full_data" and list(key["tasks"]) == [HF.name]
    _answer(out, key, {HF.name: "systems"})
    assert rc.main(["--apply", str(out / "answers.json"), "--copy-to", str(tmp_path / "corrected")]) == 0
    printed = capsys.readouterr()
    text = printed.out + printed.err
    assert "tasks corrected: 1 of 1" in text
    for secret in (HF.name, "hf_readmission", "patient 9", *SYSTEMS):
        assert secret not in text, secret


@pytest.mark.demo_data
def test_a_heldout_check_writes_inside_heldout_refs_only_and_its_files_say_they_are_for_howie(tmp_path, runs, capsys,
                                                                                            refs):
    # its files name held-out tasks: they go where git ignores them and the deny rules keep sessions out
    from clinforma.eval.rows import FOR_HOWIE, FOR_HOWIE_KEY

    tasks = tmp_path / "tasks"
    shutil.copytree(DEV, tasks)
    batch = _batch(tmp_path, runs, [CENSORING, CENSORING, HF_REF], task=HF, task_set=str(tasks), name="heldout-x")
    _full(batch, runs, {"single": "S", "fixed": "S", "adaptive": "R"})
    for elsewhere in (tmp_path / "check", refs.parent / "heldout-refs-2", refs.parent):
        with pytest.raises(SystemExit):
            rc.main([str(batch), "--out", str(elsewhere)])
        err = capsys.readouterr().err
        assert "heldout-refs" in err and HF.name not in err and not elsewhere.exists()
    assert rc.main([str(batch)]) == 0                                  # the default: heldout-refs/refcheck
    out = refs / "refcheck"
    md = (out / "items.md").read_text()
    key = json.loads((out / "key.json").read_text())
    assert md.splitlines()[:2] == [FOR_HOWIE, ""] and HF.name in md
    assert list(key)[0] == FOR_HOWIE_KEY and key[FOR_HOWIE_KEY] == FOR_HOWIE and key["heldout"] is True
    spec = (out / "specs" / f"{HF.name}.yaml").read_text()
    assert spec.startswith(f"# {FOR_HOWIE}\n")
    assert yaml.safe_load(spec) == yaml.safe_load((tasks / HF.name / "hidden_spec.yaml").read_text())
    assert set(json.loads((out / "answers.json").read_text())) == {i["id"] for i in key["items"]}   # ids only
    with pytest.raises(SystemExit):                                    # used: a second check needs a new folder
        rc.main([str(batch)])
    assert "not empty" in capsys.readouterr().err
    # --apply: corrections.json, next to the answers and in the copy, says so too
    _answer(out, key, {HF.name: "systems"})
    copy = tmp_path / "corrected"
    assert rc.main(["--apply", str(out / "answers.json"), "--copy-to", str(copy)]) == 0
    for path in (out / "corrections.json", copy / "corrections.json"):
        corrections = json.loads(path.read_text())
        assert list(corrections)[0] == FOR_HOWIE_KEY and corrections["corrected"][0]["task_id"] == HF.name
    printed = capsys.readouterr()
    assert FOR_HOWIE not in printed.out and HF.name not in printed.out + printed.err
    # a check moved out of heldout-refs is not applied: corrections.json would name held-out tasks there
    moved = tmp_path / "moved"
    shutil.copytree(out, moved)
    (moved / "corrections.json").unlink()
    with pytest.raises(SystemExit):
        rc.main(["--apply", str(moved / "answers.json"), "--copy-to", str(tmp_path / "corrected-2")])
    assert "heldout-refs" in capsys.readouterr().err and not (moved / "corrections.json").exists()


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
    assert {i["source"] for i in key["items"]} == {"hidden", "config"}
    assert key["tasks"][HF.name]["differing"]["demo"]["total"] == 0
