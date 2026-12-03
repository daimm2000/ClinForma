from datetime import datetime

import pytest

from clinforma.tools.aces_runner import AcesError, run_aces, run_aces_df
from clinforma.tools.timelines import build_timeline

ADM = "HOSPITAL_ADMISSION//EW EMER.//EMERGENCY ROOM"
DIS = "HOSPITAL_DISCHARGE//HOME"
LAB = "LAB//RESULT//50912//mg/dL"

READMIT = """
predicates:
  admission:
    code: {{regex: "^HOSPITAL_ADMISSION//.*"}}
  discharge:
    code: {{regex: "^HOSPITAL_DISCHARGE//.*"}}
trigger: admission
windows:
  input:
    start: trigger
    end: start -> discharge
    start_inclusive: True
    end_inclusive: True
    index_timestamp: end
  target:
    start: input.end
    end: start + 30 days
    start_inclusive: False
    end_inclusive: {inc}
    label: admission
"""

DAY30_PATIENT = {
    "subject_id": 9000001,
    "events": [
        {"time": "2100-01-01 00:00", "code": "MEDS_BIRTH"},
        {"time": "2170-03-01 08:00", "code": ADM},
        {"time": "2170-03-04 08:00", "code": DIS},
        {"time": "2170-04-03 08:00", "code": ADM},
        {"time": "2170-04-06 08:00", "code": DIS},
        {"time": "2170-06-01 09:00", "code": LAB, "value": 1.0},
    ],
}


@pytest.fixture()
def day30_path(tmp_path):
    res = build_timeline([DAY30_PATIENT], out_path=str(tmp_path / "t.parquet"))
    assert res["ok"], res
    return res["path"]


@pytest.mark.demo_data
@pytest.mark.parametrize("inc,expected", [(True, True), (False, False)])
def test_day30_boundary_flips_with_end_inclusive(day30_path, inc, expected):
    res = run_aces(READMIT.format(inc=inc), dataset=day30_path)
    assert res["ok"], res["error"]
    first = [r for r in res["rows"] if r["prediction_time"].startswith("2170-03-04")]
    assert first == [{"subject_id": 9000001, "prediction_time": "2170-03-04T08:00:00", "label": expected}]
    assert res["n_rows"] == 2


@pytest.mark.demo_data
def test_label_is_boolean_and_columns_renamed(day30_path):
    df = run_aces_df(READMIT.format(inc=True), day30_path)
    assert df.columns == ["subject_id", "prediction_time", "label"]
    assert str(df.schema["label"]) == "Boolean"
    assert df["prediction_time"].to_list()[0] == datetime(2170, 3, 4, 8)


@pytest.mark.demo_data
def test_malformed_yaml_returns_error(day30_path):
    res = run_aces("predicates: {", dataset=day30_path)
    assert res["ok"] is False and res["error"]


@pytest.mark.demo_data
def test_undefined_label_predicate_is_reported(day30_path):
    bad = READMIT.format(inc=True).replace("label: admission", "label: readmission")
    res = run_aces(bad, dataset=day30_path)
    assert res["ok"] is False
    assert "readmission" in res["error"]


@pytest.mark.demo_data
def test_no_matching_events_gives_zero_rows(day30_path):
    cfg = READMIT.format(inc=True).replace("^HOSPITAL_ADMISSION//.*", "^NO_SUCH_CODE//.*")
    res = run_aces(cfg, dataset=day30_path)
    assert res["ok"] is True and res["n_rows"] == 0 and res["rows"] == []


@pytest.mark.demo_data
def test_missing_dataset_path_is_an_error():
    res = run_aces(READMIT.format(inc=True), dataset="/nonexistent/x.parquet")
    assert res["ok"] is False and "not found" in res["error"].lower()


def test_run_aces_df_raises_aces_error_on_bad_config(tmp_path):
    with pytest.raises(AcesError):
        run_aces_df("trigger: [", tmp_path / "missing.parquet")


@pytest.mark.demo_data
def test_demo_dataset_runs_and_counts():
    res = run_aces(READMIT.format(inc=True), dataset="demo", max_rows=5)
    assert res["ok"], res["error"]
    assert res["n_rows"] > 200 and 0 < res["n_positive"] < res["n_rows"]
    assert len(res["rows"]) == 5


@pytest.mark.demo_data
def test_cli(tmp_path, capsys):
    from clinforma.paths import REPO_ROOT
    from clinforma.tools.aces_runner import main

    cfg = REPO_ROOT / "eval" / "tasks" / "dev" / "meds_dev_mortality_in_icu" / "reference.yaml"
    assert main([str(cfg), "--rows", "2"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("74 rows, 9 positive") and len(out.strip().splitlines()) == 3
    bad = tmp_path / "bad.yaml"
    bad.write_text("predicates: {}\ntrigger: nope\nwindows: {}\n")
    assert main([str(bad)]) == 1
    assert capsys.readouterr().out.startswith("ERROR:")
