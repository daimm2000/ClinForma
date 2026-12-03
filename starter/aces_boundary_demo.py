"""Reference example: ACES on hand-written MEDS data (reference only, not imported by src/).

The Nov 18 starter scripts named in the brief were not in the repo on Dec 3, 2026,
so this file was rewritten from the brief's description and re-verified with
es-aces 0.8.2 / polars 1.44.2 / Python 3.13.

It demonstrates the two boundary behaviours ClinForma's auditor must catch:
1. A readmission exactly 30 days after discharge is labelled True when the target
   window has ``end_inclusive: True`` and False when it has ``end_inclusive: False``.
2. A discharge whose record ends before day 30 is silently labelled False; adding a
   follow-up window that requires an event after the target window drops it.

Run:  python starter/aces_boundary_demo.py
"""

from __future__ import annotations

import tempfile
from datetime import datetime
from pathlib import Path

import polars as pl
from aces import config, predicates, query
from omegaconf import DictConfig

READMISSION_CONFIG = """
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
    end_inclusive: {end_inclusive}
    label: admission
{followup}"""

FOLLOWUP_WINDOW = """  followup:
    start: target.end
    end: null
    start_inclusive: False
    end_inclusive: True
    has:
      _ANY_EVENT: (1, None)
"""

ADM = "HOSPITAL_ADMISSION//EW EMER.//EMERGENCY ROOM"
DIS = "HOSPITAL_DISCHARGE//HOME"
LAB = "LAB//RESULT//50912//mg/dL"


def _events() -> pl.DataFrame:
    rows = [
        # 9000001: readmitted exactly 30 days after the first discharge; record continues.
        (9000001, "2100-01-01 00:00", "MEDS_BIRTH", None),
        (9000001, "2170-03-01 08:00", ADM, None),
        (9000001, "2170-03-04 08:00", DIS, None),
        (9000001, "2170-04-03 08:00", ADM, None),
        (9000001, "2170-04-06 08:00", DIS, None),
        (9000001, "2170-06-01 09:00", LAB, 1.0),
        # 9000002: readmitted on day 31; record continues.
        (9000002, "2100-01-01 00:00", "MEDS_BIRTH", None),
        (9000002, "2170-03-01 08:00", ADM, None),
        (9000002, "2170-03-04 08:00", DIS, None),
        (9000002, "2170-04-04 08:00", ADM, None),
        (9000002, "2170-04-07 08:00", DIS, None),
        (9000002, "2170-07-01 09:00", LAB, 1.1),
        # 9000003: readmitted on day 10; record ends 5 days after the second discharge.
        (9000003, "2100-01-01 00:00", "MEDS_BIRTH", None),
        (9000003, "2170-03-01 08:00", ADM, None),
        (9000003, "2170-03-04 08:00", DIS, None),
        (9000003, "2170-03-14 08:00", ADM, None),
        (9000003, "2170-03-16 08:00", DIS, None),
        (9000003, "2170-03-21 08:00", LAB, 0.9),
        # 9000004: one stay; record ends 10 days after discharge (incomplete follow-up).
        (9000004, "2100-01-01 00:00", "MEDS_BIRTH", None),
        (9000004, "2170-05-01 08:00", ADM, None),
        (9000004, "2170-05-03 08:00", DIS, None),
        (9000004, "2170-05-13 08:00", LAB, 1.2),
    ]
    return pl.DataFrame(
        {
            "subject_id": [r[0] for r in rows],
            "time": [datetime.strptime(r[1], "%Y-%m-%d %H:%M") for r in rows],
            "code": [r[2] for r in rows],
            "numeric_value": [r[3] for r in rows],
        },
        schema={"subject_id": pl.Int64, "time": pl.Datetime("us"), "code": pl.String, "numeric_value": pl.Float32},
    )


def run_aces(config_yaml: str, meds_df: pl.DataFrame) -> pl.DataFrame:
    """Run one ACES config on an in-memory MEDS frame; return subject_id, prediction_time, label."""
    with tempfile.TemporaryDirectory() as tmp:
        cfg_fp = Path(tmp) / "task.yaml"
        cfg_fp.write_text(config_yaml)
        data_fp = Path(tmp) / "data.parquet"
        meds_df.write_parquet(data_fp)
        cfg = config.TaskExtractorConfig.load(config_path=cfg_fp)
        data_cfg = DictConfig({"path": str(data_fp), "standard": "meds", "ts_format": "%Y-%m-%d %H:%M", "prune": True})
        result = query.query(cfg, predicates.get_predicates_df(cfg, data_cfg))
    return result.rename({"index_timestamp": "prediction_time"}).select("subject_id", "prediction_time", "label")


def main() -> None:
    df = _events()
    for end_inclusive in (True, False):
        res = run_aces(READMISSION_CONFIG.format(end_inclusive=end_inclusive, followup=""), df)
        day30 = res.filter((pl.col("subject_id") == 9000001) & (pl.col("prediction_time") == datetime(2170, 3, 4, 8)))
        print(f"end_inclusive={end_inclusive}: rows={res.height} positives={int(res['label'].sum())} "
              f"day-30 label={day30['label'].to_list()}")
    no_fu = run_aces(READMISSION_CONFIG.format(end_inclusive=True, followup=""), df)
    with_fu = run_aces(READMISSION_CONFIG.format(end_inclusive=True, followup=FOLLOWUP_WINDOW), df)
    print(f"without follow-up window: rows={no_fu.height}; with follow-up window: rows={with_fu.height}")
    print(with_fu.sort("subject_id", "prediction_time"))


if __name__ == "__main__":
    main()
