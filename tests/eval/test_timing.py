import copy

import polars as pl
import pytest
import yaml

from clinforma.eval.timing import (LATE_PREFIXES, LateWindow, _is_late_code, late_code_predicates,
                                   late_code_windows, main)
from clinforma.paths import REPO_ROOT, demo_data_path
from clinforma.tools.aces_runner import load_config

DEV = REPO_ROOT / "eval" / "tasks" / "dev"
VOCAB = frozenset({"DIAGNOSIS//ICD//10CM//I50", "PROCEDURE//ICD//10PCS//5A1955Z", "PROCEDURE//START//225792",
                   "DRG//HCFA//291", "HCPCS//Cardiovascular", "LAB//RESULT//50983//mEq/L", "HOSPITAL_DISCHARGE//HOME"})


def _hf() -> dict:
    return yaml.safe_load((DEV / "hf_readmission_30d" / "reference.yaml").read_text())


def _dump(cfg: dict) -> str:
    return yaml.safe_dump(cfg, sort_keys=False)


def _predict_after_24h(cfg: dict) -> dict:
    """The heart-failure task with the prediction 24 h after admission; hf_history still runs to discharge."""
    cfg = copy.deepcopy(cfg)
    cfg["windows"]["index_stay"].pop("index_timestamp")
    cfg["windows"]["first_day"] = {"start": "trigger", "end": "start + 24h", "start_inclusive": True,
                                   "end_inclusive": True, "index_timestamp": "end"}
    return cfg


@pytest.mark.demo_data
def test_the_late_families_carry_the_discharge_time_in_the_demo():
    df = pl.read_parquet(demo_data_path(), columns=["subject_id", "time", "code"])
    discharges = (df.filter(pl.col("code").str.starts_with("HOSPITAL_DISCHARGE//")).select("subject_id", "time").unique()
                  .with_columns(pl.lit(True).alias("at_discharge")))
    df = df.join(discharges, on=["subject_id", "time"], how="left").with_columns(pl.col("at_discharge").fill_null(False))
    for prefix in LATE_PREFIXES:
        mine = df.filter(pl.col("code").str.starts_with(prefix))
        assert mine.height > 50 and mine["at_discharge"].all(), prefix
    # ICU procedure events and labs keep their own times
    assert df.filter(pl.col("code").str.starts_with("PROCEDURE//START//"))["at_discharge"].sum() == 0
    assert df.filter(pl.col("code").str.starts_with("LAB//"))["at_discharge"].sum() == 0


def test_is_late_code():
    assert _is_late_code("DIAGNOSIS//ICD//10CM//I50", VOCAB)
    assert _is_late_code("DRG//HCFA//291", VOCAB) and _is_late_code("HCPCS//Cardiovascular", VOCAB)
    assert _is_late_code("PROCEDURE//ICD//10PCS//5A1955Z", VOCAB)
    assert not _is_late_code("PROCEDURE//START//225792", VOCAB)          # ICU procedure events are timed
    assert not _is_late_code("LAB//RESULT//50983//mEq/L", VOCAB)
    assert _is_late_code({"any": ["LAB//RESULT//50983//mEq/L", "DRG//HCFA//291"]}, VOCAB)
    assert not _is_late_code({"any": ["LAB//RESULT//50983//mEq/L"]}, VOCAB)
    assert _is_late_code({"regex": "^DIAGNOSIS//ICD//(9CM//428|10CM//I50)"}, VOCAB)
    assert _is_late_code({"regex": "^(DIAGNOSIS|LAB)//"}, VOCAB)          # by the codes it matches
    assert _is_late_code({"regex": "I50$"}, VOCAB)
    assert not _is_late_code({"regex": "^PROCEDURE//(START|END)//"}, VOCAB)
    assert not _is_late_code({"regex": "^HOSPITAL_DISCHARGE//.*"}, VOCAB)
    # a pattern that matches no known code is judged by its text
    assert _is_late_code({"regex": "^DIAGNOSIS//ICD//10CM//Z99"}, VOCAB)
    assert not _is_late_code({"regex": "^LAB//RESULT//99999"}, VOCAB)
    assert not _is_late_code({"regex": "("}, VOCAB) and not _is_late_code(None, VOCAB)


@pytest.mark.demo_data
def test_late_code_predicates_follow_derived_predicates():
    cfg = _hf()
    cfg["predicates"]["hf_or_death"] = {"expr": "or(heart_failure, death)"}
    cfg["predicates"]["dead"] = {"expr": "or(death, died_in_hospital)"}
    cfg["windows"]["hf_history"]["has"] = {"hf_or_death": "(1, None)"}     # ACES drops predicates no window uses
    cfg["windows"]["target"]["has"] = {"dead": "(None, 0)"}
    late = late_code_predicates(load_config(_dump(cfg)))
    assert late["heart_failure"] == ["heart_failure"] and late["hf_or_death"] == ["heart_failure"]
    assert late["dead"] == [] and late["admission"] == [] and late["discharge"] == []


@pytest.mark.demo_data
def test_a_history_window_that_ends_at_the_prediction_time_is_fine():
    found = late_code_windows(_dump(_hf()), demo_data_path())
    assert found == [LateWindow("hf_history", "heart_failure", rows=81, rows_after=0)]
    assert not found[0].flagged


@pytest.mark.demo_data
def test_a_window_that_runs_past_the_prediction_time_is_flagged():
    leak = _predict_after_24h(_hf())
    (found,) = late_code_windows(_dump(leak), demo_data_path())
    # 10 of the 81 stays end within 24 h, so their history window ends before the prediction time
    assert found == LateWindow("hf_history", "heart_failure", rows=81, rows_after=71) and found.flagged

    fixed = copy.deepcopy(leak)
    fixed["windows"]["hf_history"]["end"] = "first_day.end"           # history only up to the prediction time
    (found,) = late_code_windows(_dump(fixed), demo_data_path())
    assert found.rows > 0 and found.rows_after == 0

    derived = copy.deepcopy(leak)
    derived["predicates"]["hf_or_death"] = {"expr": "or(heart_failure, death)"}
    derived["windows"]["hf_history"]["has"] = {"hf_or_death": "(1, None)"}
    (found,) = late_code_windows(_dump(derived), demo_data_path())
    assert found.predicate == "hf_or_death" and found.flagged


@pytest.mark.demo_data
def test_windows_to_the_record_end_and_label_windows():
    cfg = _hf()
    cfg["windows"]["later_hf"] = {"start": "index_stay.end", "end": None, "start_inclusive": False,
                                  "end_inclusive": True, "has": {"heart_failure": "(None, 0)"}}
    found = {f.window: f for f in late_code_windows(_dump(cfg), demo_data_path())}
    assert found["later_hf"].rows > 0 and found["later_hf"].rows_after == found["later_hf"].rows
    assert not found["hf_history"].flagged

    # an outcome may be defined by later codes: the label window is not looked at
    cfg = _hf()
    cfg["windows"]["target"]["label"] = "heart_failure"
    cfg["windows"]["target"]["has"] = {"heart_failure": "(None, 5)"}
    assert [f.window for f in late_code_windows(_dump(cfg), demo_data_path())] == ["hf_history"]


@pytest.mark.demo_data
def test_cli(tmp_path, capsys):
    ok, leak, bad = tmp_path / "ok.yaml", tmp_path / "leak.yaml", tmp_path / "bad.yaml"
    ok.write_text(_dump(_hf()))
    leak.write_text(_dump(_predict_after_24h(_hf())))
    bad.write_text("predicates: {}\ntrigger: nothing\nwindows: {}\n")
    assert main([str(ok)]) == 0 and "in 0 of 81 rows" in capsys.readouterr().out
    assert main([str(leak)]) == 1 and "in 71 of 81 rows  <-- uses codes" in capsys.readouterr().out
    assert main([str(leak), "--json"]) == 1 and '"flagged": true' in capsys.readouterr().out
    assert main([str(bad)]) == 2 and capsys.readouterr().out.startswith("ERROR:")
    assert main([str(DEV / "meds_dev_mortality_in_icu" / "reference.yaml")]) == 0
    assert "no window tests diagnosis" in capsys.readouterr().out
