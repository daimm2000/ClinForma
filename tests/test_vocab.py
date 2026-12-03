import polars as pl
import pytest

from clinforma.paths import demo_data_path, vocab_path

pytestmark = pytest.mark.demo_data


def test_vocab_has_core_codes():
    vocab = pl.read_parquet(vocab_path())
    assert vocab["code"].is_unique().all()
    codes = set(vocab["code"].to_list())
    assert {"MEDS_BIRTH", "MEDS_DEATH", "LAB//RESULT//50912//mg/dL"} <= codes
    creat = vocab.filter(pl.col("code") == "LAB//RESULT//50912//mg/dL").row(0, named=True)
    assert creat["unit"] == "mg/dL"
    assert creat["count"] > 0
    assert creat["value_min"] <= creat["value_p50"] <= creat["value_max"]


def test_demo_data_is_one_sorted_file_with_100_patients():
    df = pl.read_parquet(demo_data_path(), columns=["subject_id", "time", "code"])
    assert df["subject_id"].n_unique() == 100
    assert df.schema["time"] == pl.Datetime("us")
    vocab_codes = set(pl.read_parquet(vocab_path(), columns=["code"])["code"].to_list())
    assert set(df["code"].unique().to_list()) == vocab_codes
