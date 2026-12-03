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
