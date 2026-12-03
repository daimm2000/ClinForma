import polars as pl
import pytest

from clinforma.tools.timelines import build_timeline, timelines_to_frame

pytestmark = pytest.mark.demo_data


def _patient(sid=9000001, extra=None):
    ev = [
        {"time": "2100-01-01 00:00", "code": "MEDS_BIRTH"},
        {"time": None, "code": "GENDER//F"},
        {"time": "2170-03-01 08:00", "code": "HOSPITAL_ADMISSION//EW EMER.//EMERGENCY ROOM"},
        {"time": "2170-03-02 08:00", "code": "LAB//RESULT//50912//mg/dL", "value": 1.4},
        {"time": "2170-03-04", "code": "HOSPITAL_DISCHARGE//HOME"},
    ]
    return {"subject_id": sid, "events": ev + (extra or []), "expected": [], "probes": ["outcome.boundary"]}


def test_frame_has_meds_schema_and_static_row():
    df = timelines_to_frame([_patient()])
    assert df.schema["subject_id"] == pl.Int64
    assert df.schema["time"] == pl.Datetime("us")
    assert df.schema["numeric_value"] == pl.Float32
    static = df.filter(pl.col("code") == "GENDER//F")
    assert static.height == 1 and static["time"][0] is None
    assert df.filter(pl.col("code").str.starts_with("LAB"))["numeric_value"][0] == pytest.approx(1.4)
    # date-only times mean midnight
    dis = df.filter(pl.col("code") == "HOSPITAL_DISCHARGE//HOME")["time"][0]
    assert (dis.hour, dis.minute) == (0, 0)


def test_build_timeline_writes_parquet(tmp_path):
    res = build_timeline([_patient(), _patient(9000002)], out_path=str(tmp_path / "p.parquet"))
    assert res["ok"] and res["n_patients"] == 2 and res["n_events"] == 10
    assert res["unknown_codes"] == [] and res["errors"] == []
    assert pl.read_parquet(res["path"]).height == 10


def test_unknown_code_is_reported_not_raised(tmp_path):
    res = build_timeline([_patient(extra=[{"time": "2170-03-03 08:00", "code": "LAB//RESULT//99999//mg/dL"}])],
                         out_path=str(tmp_path / "p.parquet"))
    assert res["ok"] is False
    assert res["unknown_codes"] == ["LAB//RESULT//99999//mg/dL"]


def test_subject_id_below_synthetic_range_is_an_error(tmp_path):
    res = build_timeline([_patient(sid=10000032)], out_path=str(tmp_path / "p.parquet"))
    assert res["ok"] is False and any("9000001" in e or "9,000,001" in e for e in res["errors"])


def test_bad_time_string_is_an_error(tmp_path):
    p = _patient(extra=[{"time": "March 3rd", "code": "MEDS_DEATH"}])
    res = build_timeline([p], out_path=str(tmp_path / "p.parquet"))
    assert res["ok"] is False and any("March 3rd" in e for e in res["errors"])


def test_default_out_path_is_created():
    res = build_timeline([_patient()])
    assert res["ok"] and res["path"].endswith(".parquet")
