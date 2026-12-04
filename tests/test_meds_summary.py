"""scripts/downstream/c2b2/meds_summary.py: aggregate facts about a MEDS dataset, and nothing patient-level."""

import importlib.util
import json
from datetime import datetime
from pathlib import Path

import polars as pl

SPEC = importlib.util.spec_from_file_location(
    "meds_summary", Path(__file__).parents[1] / "scripts" / "downstream" / "c2b2" / "meds_summary.py")
ms = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ms)


def _root(tmp: Path, name: str, codes: list[str], subjects: list[int]) -> Path:
    root = tmp / name
    (root / "data" / "train").mkdir(parents=True)
    (root / "metadata").mkdir()
    (root / "metadata" / "dataset.json").write_text(json.dumps(
        {"dataset_name": "X", "dataset_version": "1:0.5.0", "etl_name": "e", "etl_version": "1", "meds_version": "0.4.1",
         "created_at": "2026-01-01", "secret_extra": "not copied"}))
    pl.DataFrame({"code": codes}).write_parquet(root / "metadata" / "codes.parquet")
    pl.DataFrame({"subject_id": subjects, "split": ["train"] * len(subjects)}).write_parquet(
        root / "metadata" / "subject_splits.parquet")
    rows = [(s, datetime(2150, 1, 1, 8, 30), c, 1.5) for s in subjects for c in codes]
    pl.DataFrame(rows, schema=["subject_id", "time", "code", "numeric_value"], orient="row").write_parquet(
        root / "data" / "train" / "0.parquet")
    return root


def test_summary_counts_and_compare(tmp_path):
    full = _root(tmp_path, "full", ["LAB//RESULT//50983//mEq/L", "LAB//RESULT//50971//mEq/L", "MEDS_BIRTH"], [91000001, 91000002])
    demo = _root(tmp_path, "demo", ["LAB//RESULT//50983//mEq/L", "ICU_CHART//220645//mEq/L"], [91000001])
    out = ms.summary(full, demo)
    assert out["n_shards"] == {"train": 1} and out["n_subjects"] == 2 and out["n_events"] == 6
    assert out["n_codes_in_code_table"] == 3 and out["dataset_version"] == "1:0.5.0"
    assert out["largest_code_families"] == {"LAB//RESULT": 2, "MEDS_BIRTH": 1}
    assert out["compare"] == {"other_codes": 2, "other_codes_present_here": 1}
    assert "secret_extra" not in out


def test_summary_holds_nothing_patient_level(tmp_path, capsys):
    root = _root(tmp_path, "full", ["LAB//RESULT//50983//mEq/L"], [91000001, 91000002])
    assert ms.main([str(root)]) == 0
    text = capsys.readouterr().out
    assert "91000001" not in text and "2150" not in text and "1.5" not in text
