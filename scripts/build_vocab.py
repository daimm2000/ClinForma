"""Concatenate the demo MEDS shards and build the code vocabulary table.

Writes:
- data/meds/demo_all.parquet: train + tuning + held_out shards in one file, sorted.
- data/meds/vocab.parquet: one row per code observed in the demo data with its
  description, counts, unit and numeric value range.

Only the public MIMIC-IV demo is read here.

Run: python scripts/build_vocab.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from clinforma.paths import demo_data_path, meds_dataset_dir, vocab_path  # noqa: E402

KEEP_COLUMNS = ["subject_id", "time", "code", "numeric_value", "text_value", "hadm_id", "icustay_id"]


def concat_shards(dataset_dir: Path) -> pl.DataFrame:
    files = sorted((dataset_dir / "data").glob("*/*.parquet"))
    if not files:
        raise SystemExit(f"No MEDS shards under {dataset_dir / 'data'}; run scripts/build_demo_data.sh first.")
    frames = []
    for f in files:
        df = pl.read_parquet(f)
        frames.append(df.select([c for c in KEEP_COLUMNS if c in df.columns]))
    return pl.concat(frames, how="diagonal_relaxed").sort("subject_id", "time", nulls_last=False, maintain_order=True)


def build_vocab(data: pl.DataFrame, codes_meta: pl.DataFrame) -> pl.DataFrame:
    stats = data.group_by("code").agg(
        pl.len().alias("count"),
        pl.col("subject_id").n_unique().alias("n_subjects"),
        pl.col("numeric_value").is_not_null().sum().alias("n_numeric"),
        pl.col("numeric_value").min().alias("value_min"),
        pl.col("numeric_value").median().alias("value_p50"),
        pl.col("numeric_value").max().alias("value_max"),
        pl.col("time").is_null().all().alias("static"),
    )
    meta = codes_meta.select("code", "description", "unit").unique(subset="code", keep="first")
    vocab = stats.join(meta, on="code", how="left").with_columns(
        pl.col("code").str.split("//").list.first().alias("prefix"),
        pl.col("description").fill_null(pl.col("code").str.replace_all("//", " ")),
    )
    return vocab.select(
        "code", "description", "prefix", "count", "n_subjects", "unit",
        "n_numeric", "value_min", "value_p50", "value_max", "static",
    ).sort("count", descending=True)


def main() -> None:
    dataset_dir = meds_dataset_dir()
    data = concat_shards(dataset_dir)
    out = demo_data_path()
    out.parent.mkdir(parents=True, exist_ok=True)
    data.write_parquet(out)
    codes_meta = pl.read_parquet(dataset_dir / "metadata" / "codes.parquet")
    vocab = build_vocab(data, codes_meta)
    vocab.write_parquet(vocab_path())
    print(f"demo data: {data.height} events, {data['subject_id'].n_unique()} subjects -> {out}")
    print(f"vocabulary: {vocab.height} codes -> {vocab_path()}")


if __name__ == "__main__":
    main()
