import pytest
import yaml

from clinforma.eval.mutation import DURATION_RE, mutants
from clinforma.tools.aces_runner import load_config

CFG = """
predicates:
  admission:
    code: {regex: "^HOSPITAL_ADMISSION//.*"}
  discharge:
    code: {regex: "^HOSPITAL_DISCHARGE//.*"}
  died:
    code: HOSPITAL_DISCHARGE//DIED
  high_cr:
    code: LAB//RESULT//50912//mg/dL
    value_min: 1.3
    value_min_inclusive: False
trigger: admission
windows:
  index_stay:
    start: trigger
    end: start -> discharge
    start_inclusive: True
    end_inclusive: True
    index_timestamp: end
    has:
      died: (None, 0)
  history:
    start: null
    end: index_stay.end
    start_inclusive: True
    end_inclusive: True
  target:
    start: index_stay.end
    end: start + 30d
    start_inclusive: False
    end_inclusive: True
    label: admission
"""


def test_mutant_ids():
    ids = sorted(m.id for m in mutants(CFG))
    assert ids == sorted([
        "flip_inclusive:windows.index_stay.start_inclusive",
        "flip_inclusive:windows.index_stay.end_inclusive",
        "drop_has:windows.index_stay.has.died",
        # history.start is null: no start flip
        "flip_inclusive:windows.history.end_inclusive",
        "flip_inclusive:windows.target.start_inclusive",
        "flip_inclusive:windows.target.end_inclusive",
        "shift_duration:windows.target.end#0+1",
        "shift_duration:windows.target.end#0-1",
        "flip_inclusive:predicates.high_cr.value_min_inclusive",
    ])


def test_each_mutant_changes_exactly_one_thing():
    base = yaml.safe_load(CFG)
    by_id = {m.id: yaml.safe_load(m.yaml) for m in mutants(CFG)}
    assert by_id["shift_duration:windows.target.end#0+1"]["windows"]["target"]["end"] == "start + 31d"
    assert by_id["shift_duration:windows.target.end#0-1"]["windows"]["target"]["end"] == "start + 29d"
    assert by_id["flip_inclusive:windows.target.end_inclusive"]["windows"]["target"]["end_inclusive"] is False
    dropped = by_id["drop_has:windows.index_stay.has.died"]["windows"]["index_stay"]
    assert "has" not in dropped
    assert by_id["flip_inclusive:predicates.high_cr.value_min_inclusive"]["predicates"]["high_cr"]["value_min_inclusive"] is True
    # everything else is untouched
    m = by_id["flip_inclusive:windows.target.end_inclusive"]
    m["windows"]["target"]["end_inclusive"] = True
    assert m == base


def test_mutants_load_in_aces():
    for m in mutants(CFG):
        load_config(m.yaml)


def test_duration_regex():
    found = [(x.group("sign"), x.group("num"), x.group("unit")) for x in DURATION_RE.finditer("end - 6570d")]
    assert found == [("-", "6570", "d")]
    assert [x.group("num") for x in DURATION_RE.finditer("trigger + 24h")] == ["24"]
    assert [x.group("unit") for x in DURATION_RE.finditer("start + 1.5 days")] == ["days"]
    assert list(DURATION_RE.finditer("start -> discharge")) == []


IMPLICIT = CFG.replace("    value_min_inclusive: False\n", "")


def test_threshold_without_an_inclusive_flag_still_gets_a_flip():
    """ACES reads a missing value_*_inclusive flag as exclusive; the mutant makes the threshold inclusive."""
    assert "value_min_inclusive" not in IMPLICIT
    by_id = {m.id: m for m in mutants(IMPLICIT)}
    assert sorted(by_id) == sorted(m.id for m in mutants(CFG))          # same mutants as with the explicit flag
    m = by_id["flip_inclusive:predicates.high_cr.value_min_inclusive"]
    assert yaml.safe_load(m.yaml)["predicates"]["high_cr"]["value_min_inclusive"] is True
    assert "not set (exclusive) -> True" in m.description
    load_config(m.yaml)


def test_null_flag_and_two_sided_threshold():
    cfg = yaml.safe_load(CFG)
    cfg["predicates"]["high_cr"].update(value_min_inclusive=None, value_max=4.0, value_max_inclusive=True)
    by_id = {m.id: yaml.safe_load(m.yaml) for m in mutants(yaml.safe_dump(cfg, sort_keys=False))}
    assert by_id["flip_inclusive:predicates.high_cr.value_min_inclusive"]["predicates"]["high_cr"]["value_min_inclusive"] is True
    assert by_id["flip_inclusive:predicates.high_cr.value_max_inclusive"]["predicates"]["high_cr"]["value_max_inclusive"] is False


def test_no_flip_without_a_threshold_value():
    cfg = yaml.safe_load(CFG)
    del cfg["predicates"]["high_cr"]["value_min"]
    del cfg["predicates"]["high_cr"]["value_min_inclusive"]
    assert not [m for m in mutants(yaml.safe_dump(cfg, sort_keys=False)) if m.id.startswith("flip_inclusive:predicates")]


@pytest.mark.demo_data
def test_implicit_and_explicit_exclusive_thresholds_label_alike(tmp_path):
    """The premise of the flip: a missing flag behaves like an explicit False on a value exactly at the threshold."""
    from clinforma.tools.aces_runner import run_aces_df
    from clinforma.tools.timelines import build_timeline

    lab = """
predicates:
  admission: {code: {regex: "^HOSPITAL_ADMISSION//.*"}}
  high_cr:
    code: LAB//RESULT//50912//mg/dL
    value_min: 1.3
%s
trigger: admission
windows:
  target:
    start: trigger
    end: start + 2d
    start_inclusive: True
    end_inclusive: True
    label: high_cr
    index_timestamp: start
"""
    patient = {"subject_id": 9000991, "events": [
        {"time": "2100-01-01 00:00", "code": "MEDS_BIRTH"},
        {"time": "2170-03-01 08:00", "code": "HOSPITAL_ADMISSION//EW EMER.//EMERGENCY ROOM"},
        {"time": "2170-03-02 08:00", "code": "LAB//RESULT//50912//mg/dL", "value": 1.3},
    ]}
    res = build_timeline([patient], out_path=str(tmp_path / "p.parquet"))
    assert res["ok"], res
    labels = {}
    for name, flag in (("missing", ""), ("false", "    value_min_inclusive: False"), ("true", "    value_min_inclusive: True")):
        df = run_aces_df(lab % flag, res["path"])
        labels[name] = df["label"].to_list()
    assert labels == {"missing": [False], "false": [False], "true": [True]}
