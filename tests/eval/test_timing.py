import copy
import json

import polars as pl
import pytest
import yaml

from clinforma.eval.timing import (LATE_PREFIXES, LateWindow, _is_late_code, late_code_predicates,
                                   late_code_windows, main)
from clinforma.paths import REPO_ROOT, demo_data_path
from clinforma.tools.aces_runner import AcesError, load_config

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
def test_the_late_families_carry_their_own_admissions_discharge_time_and_no_other_family_does():
    df = pl.read_parquet(demo_data_path(), columns=["subject_id", "hadm_id", "time", "code"])
    dis = (df.filter(pl.col("code").str.starts_with("HOSPITAL_DISCHARGE//"))
           .select("subject_id", "hadm_id", pl.col("time").alias("discharge")))
    assert dis.height == dis["hadm_id"].n_unique()                       # one discharge per admission
    df = df.join(dis, on=["subject_id", "hadm_id"], how="left")
    at_own = (pl.col("time") == pl.col("discharge")).fill_null(False)
    for prefix in LATE_PREFIXES:
        mine = df.filter(pl.col("code").str.starts_with(prefix))
        assert mine.height > 50 and mine.select(at_own.all()).item(), prefix
    # no other family is stamped at its admission's discharge, so the list is complete
    family = (pl.when(pl.col("code").str.starts_with("PROCEDURE//"))
              .then(pl.col("code").str.split("//").list.head(2).list.join("//"))
              .otherwise(pl.col("code").str.split("//").list.first()))
    share = (df.filter(pl.col("time").is_not_null()).with_columns(family.alias("family")).group_by("family")
             .agg(at_own.mean().alias("share"), pl.len().alias("n")).filter(pl.col("n") >= 30))
    always = set(share.filter(pl.col("share") == 1.0)["family"])
    assert always == {"DIAGNOSIS", "PROCEDURE//ICD", "DRG", "HCPCS", "HOSPITAL_DISCHARGE"}, always
    others = share.filter(~pl.col("family").is_in(sorted(always)))
    assert others["share"].max() < 0.05, others.sort("share", descending=True).head(3)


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
    # ... also when it matches some other known code, has no family prefix, or ignores case
    assert _is_late_code({"regex": "^(DIAGNOSIS//ICD//10CM//Q9999|LAB//RESULT//50983//mEq/L)"}, VOCAB)
    assert _is_late_code({"regex": "ICD//10CM//Q9999"}, VOCAB)
    assert _is_late_code({"regex": "(?i)^diagnosis//icd//10cm//q9999"}, VOCAB)
    assert not _is_late_code({"regex": "(?i)^lab//result//50983"}, VOCAB)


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

    # an outcome may be defined by later codes: on the label window, a has on the label's own codes is not looked at
    cfg = _hf()
    cfg["windows"]["target"]["label"] = "heart_failure"
    cfg["windows"]["target"]["has"] = {"heart_failure": "(None, 5)"}
    assert [f.window for f in late_code_windows(_dump(cfg), demo_data_path())] == ["hf_history"]
    cfg["predicates"]["hf_or_death"] = {"expr": "or(heart_failure, death)"}
    cfg["windows"]["target"]["has"] = {"hf_or_death": "(None, 5)"}       # another predicate: a criterion again
    assert [f.window for f in late_code_windows(_dump(cfg), demo_data_path())] == ["hf_history", "target"]


def _hf_mortality(criterion_on: str) -> dict:
    """In-hospital death among heart-failure stays, predicted 24 h after admission. The heart-failure criterion
    sits on the label window or on a window of its own; both run to the discharge."""
    cfg = _predict_after_24h(_hf())
    del cfg["windows"]["hf_history"], cfg["windows"]["index_stay"]["has"]
    stay = {"start": "first_day.end", "end": "start -> discharge", "start_inclusive": False, "end_inclusive": True}
    cfg["windows"]["target"] = {**stay, "label": "death"}
    if criterion_on == "target":
        cfg["windows"]["target"]["has"] = {"heart_failure": "(1, None)"}
    else:
        cfg["windows"]["hf_stay"] = {**stay, "has": {"heart_failure": "(1, None)"}}
    return cfg


@pytest.mark.demo_data
def test_a_cohort_criterion_on_the_label_window_is_reported():
    """A has on the label window selects samples like any other has; only the label's own codes are exempt."""
    from clinforma.tools.aces_runner import run_aces_df

    on_label, own_window = _dump(_hf_mortality("target")), _dump(_hf_mortality("hf_stay"))
    assert run_aces_df(on_label, demo_data_path()).equals(run_aces_df(own_window, demo_data_path()))   # the same cohort
    (a,) = late_code_windows(on_label, demo_data_path())
    (b,) = late_code_windows(own_window, demo_data_path())
    assert (a.window, b.window) == ("target", "hf_stay") and a.predicate == b.predicate == "heart_failure"
    assert a.rows == b.rows > 20 and a.rows_after == b.rows_after == a.rows and a.flagged


@pytest.mark.demo_data
def test_a_window_bounded_by_a_late_code_and_a_late_trigger():
    """`start -> p` drops the sample when the event never comes, and a trigger on p makes the sample: both select
    by the code, with no has constraint."""
    cfg = _predict_after_24h(_hf())
    del cfg["windows"]["hf_history"]
    cfg["windows"]["to_hf"] = {"start": "trigger", "end": "start -> heart_failure", "start_inclusive": True, "end_inclusive": True}
    assert late_code_windows(_dump(cfg), demo_data_path()) == [
        LateWindow("to_hf", "heart_failure", rows=83, rows_after=79, kind="bound")]

    # a history window that starts at the previous heart-failure code ends before the prediction time
    cfg = _hf()
    del cfg["windows"]["hf_history"]
    cfg["windows"]["since_hf"] = {"start": "end <- heart_failure", "end": "trigger", "start_inclusive": True, "end_inclusive": True}
    assert late_code_windows(_dump(cfg), demo_data_path()) == [
        LateWindow("since_hf", "heart_failure", rows=59, rows_after=0, kind="bound")]

    # a sample per heart-failure code (stamped at discharge), predicted 24 h after the admission before it
    cfg = _hf()
    cfg["trigger"] = "heart_failure"
    cfg["windows"] = {
        "stay": {"start": "end <- admission", "end": "trigger", "start_inclusive": True, "end_inclusive": True},
        "pt": {"start": "stay.start", "end": "start + 24h", "start_inclusive": True, "end_inclusive": True, "index_timestamp": "end"},
        "target": {"start": "pt.end", "end": "start + 30d", "start_inclusive": False, "end_inclusive": True, "label": "death"}}
    assert late_code_windows(_dump(cfg), demo_data_path()) == [
        LateWindow("trigger", "heart_failure", rows=61, rows_after=57, kind="trigger")]
    # the same trigger with the prediction made at it uses nothing from later
    cfg["windows"] = {
        "pt": {"start": None, "end": "trigger", "start_inclusive": True, "end_inclusive": True, "index_timestamp": "end"},
        "target": {"start": "pt.end", "end": "start + 30d", "start_inclusive": False, "end_inclusive": True, "label": "death"}}
    (found,) = late_code_windows(_dump(cfg), demo_data_path())
    assert found.kind == "trigger" and found.rows > 0 and found.rows_after == 0


@pytest.mark.demo_data
def test_a_predicate_that_matches_every_event_is_not_a_late_code():
    """A window that requires the record to continue (guide §4, trap 3) is not a criterion on diagnosis codes."""
    cfg = _hf()
    cfg["predicates"]["anything"] = {"code": {"regex": ".*"}}
    cfg["windows"]["followed"] = {"start": "target.end", "end": None, "start_inclusive": False, "end_inclusive": True,
                                  "has": {"anything": "(1, None)"}}
    assert late_code_predicates(load_config(_dump(cfg)))["anything"] == []
    assert [f.window for f in late_code_windows(_dump(cfg), demo_data_path())] == ["hf_history"]
    cfg["windows"]["followed"]["has"] = {"_ANY_EVENT": "(1, None)"}
    assert [f.window for f in late_code_windows(_dump(cfg), demo_data_path())] == ["hf_history"]
    # with a value or text test it is a criterion again, and a pattern over several families stays one
    cfg["predicates"]["anything"] = {"code": {"regex": ".*"}, "text_value": {"regex": "(?i)heart failure"}}
    cfg["predicates"]["some"] = {"code": {"regex": "^(LAB|DIAGNOSIS|HOSPITAL_ADMISSION)//"}}
    cfg["windows"]["followed"]["has"] = {"anything": "(1, None)", "some": "(1, None)"}
    late = late_code_predicates(load_config(_dump(cfg)))
    assert late["anything"] == ["anything"] and late["some"] == ["some"]


@pytest.mark.demo_data
def test_what_cannot_be_compared_is_not_reported_as_zero(tmp_path, capsys):
    # no prediction time at all
    cfg = _predict_after_24h(_hf())
    del cfg["windows"]["first_day"]["index_timestamp"]
    with pytest.raises(AcesError, match="no window sets `index_timestamp`"):
        late_code_windows(_dump(cfg), demo_data_path())
    no_index = tmp_path / "no_index.yaml"
    no_index.write_text(_dump(cfg))
    assert main([str(no_index)]) == 2 and "no window sets `index_timestamp`" in capsys.readouterr().out

    # ACES ignores the has constraints of a zero-length window, so there is nothing to compare
    cfg = _predict_after_24h(_hf())
    cfg["windows"]["at_discharge"] = {"start": "index_stay.end", "end": "start + 0h", "start_inclusive": True,
                                      "end_inclusive": True, "has": {"heart_failure": "(5, None)"}}
    found = {f.window: f for f in late_code_windows(_dump(cfg), demo_data_path())}
    assert found["at_discharge"].rows == 81 and found["at_discharge"].rows_after is None and not found["at_discharge"].flagged
    assert found["hf_history"].rows_after == 71
    zero = tmp_path / "zero.yaml"
    zero.write_text(_dump(cfg))
    assert main([str(zero)]) == 1
    assert "window at_discharge tests heart_failure: not compared (ACES ignores the has constraints of a zero-length window)" in capsys.readouterr().out

    # a config that gives no rows on the data: exit code 2, since nothing was compared
    cfg = _predict_after_24h(_hf())
    cfg["windows"]["first_day"]["has"] = {"admission": "(50, None)"}
    empty = tmp_path / "empty.yaml"
    empty.write_text(_dump(cfg))
    assert main([str(empty)]) == 2
    assert "the config gives no rows on this data, so nothing was compared" in capsys.readouterr().out
    assert main([str(empty), "--json"]) == 2 and json.loads(capsys.readouterr().out)["error"].startswith("the config gives no rows")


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
    assert main([str(bad), "--json"]) == 2 and "KeyError" in json.loads(capsys.readouterr().out)["error"]
    assert main([str(tmp_path / "missing.yaml")]) == 2 and capsys.readouterr().out.startswith("ERROR: FileNotFoundError")
    assert main([str(DEV / "meds_dev_mortality_in_icu" / "reference.yaml")]) == 0
    assert "no trigger, window bound or has constraint uses diagnosis, ICD-procedure, DRG or HCPCS codes" in capsys.readouterr().out
