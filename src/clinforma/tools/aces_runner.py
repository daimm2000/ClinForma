"""run_aces: execute an ACES task config on MEDS data.

``dataset`` is "demo" (the MIMIC-IV demo, all splits) or a path to a MEDS parquet file
such as a synthetic timeline written by ``build_timeline``. ACES error messages are
returned verbatim so agents can repair the config.
"""

from __future__ import annotations

import logging
import tempfile
import time
from pathlib import Path

import polars as pl

from clinforma.paths import demo_data_path

for _name in ("aces", "aces.config", "aces.predicates", "aces.query", "aces.constraints", "aces.extract_subtree"):
    logging.getLogger(_name).setLevel(logging.WARNING)

RESULT_SCHEMA = {"subject_id": pl.Int64, "prediction_time": pl.Datetime("us"), "label": pl.Boolean}


class AcesError(Exception):
    """ACES could not load or execute a config. The message is ACES's own, prefixed by the exception type."""


def _empty() -> pl.DataFrame:
    return pl.DataFrame(schema=RESULT_SCHEMA)


def resolve_dataset(dataset: str | Path) -> Path:
    if str(dataset) == "demo":
        return demo_data_path()
    return Path(dataset)


def load_config(config_yaml: str):
    """Parse a config with ACES. Raises AcesError with ACES's message on failure."""
    from aces import config as aces_config

    with tempfile.TemporaryDirectory() as tmp:
        fp = Path(tmp) / "task.yaml"
        fp.write_text(config_yaml)
        try:
            return aces_config.TaskExtractorConfig.load(config_path=fp)
        except Exception as e:  # ACES raises ValueError/KeyError/yaml errors/...
            raise AcesError(f"{type(e).__name__}: {e}") from e


def run_aces_df(config_yaml: str, data_path: str | Path) -> pl.DataFrame:
    """Run a config; return one row per (subject_id, prediction_time) with a boolean label.

    ACES's ``label`` is the count of label-predicate events in the label window; like
    the ACES CLI we report ``label > 0``.
    """
    from aces import predicates, query
    from omegaconf import DictConfig

    cfg = load_config(config_yaml)
    data_path = Path(data_path)
    if not data_path.exists():
        raise AcesError(f"FileNotFoundError: dataset not found: {data_path}")
    data_cfg = DictConfig({"path": str(data_path), "standard": "meds", "ts_format": "%Y-%m-%d %H:%M", "prune": True})
    try:
        preds = predicates.get_predicates_df(cfg, data_cfg)
        result = query.query(cfg, preds)
    except Exception as e:
        raise AcesError(f"{type(e).__name__}: {e}") from e
    if result.height == 0:
        return _empty()
    missing = [c for c in ("subject_id", "index_timestamp", "label") if c not in result.columns]
    if missing:
        hint = {
            "index_timestamp": "no window sets `index_timestamp` (start or end), so there is no prediction time",
            "label": "no window sets `label: <predicate>`, so there is no outcome",
        }
        raise AcesError("ConfigError: " + "; ".join(hint.get(c, f"missing column {c}") for c in missing))
    return (
        result.select(
            pl.col("subject_id").cast(pl.Int64),
            pl.col("index_timestamp").cast(pl.Datetime("us")).alias("prediction_time"),
            (pl.col("label").cast(pl.Int64) > 0).alias("label"),
        )
        .sort("subject_id", "prediction_time")
    )


def rows_to_records(df: pl.DataFrame) -> list[dict]:
    return [
        {
            "subject_id": int(r["subject_id"]),
            "prediction_time": r["prediction_time"].isoformat() if r["prediction_time"] is not None else None,
            "label": bool(r["label"]),
        }
        for r in df.iter_rows(named=True)
    ]


def run_aces(config_yaml: str, dataset: str = "demo", max_rows: int = 20) -> dict:
    """Run an ACES config and summarise the result.

    Returns {"ok", "error", "n_rows", "n_positive", "n_subjects", "rows", "seconds"}.
    ``rows`` holds at most ``max_rows`` rows (subject_id, ISO prediction_time, label).
    On demo data the rows are aggregate-safe public demo rows; never call this on
    credentialed data from an agent.
    """
    t0 = time.perf_counter()
    out = {"ok": False, "error": None, "n_rows": 0, "n_positive": 0, "n_subjects": 0, "rows": [], "seconds": 0.0}
    try:
        df = run_aces_df(config_yaml, resolve_dataset(dataset))
    except AcesError as e:
        out["error"] = str(e)
    except Exception as e:  # never raise from a tool
        out["error"] = f"{type(e).__name__}: {e}"
    else:
        out.update(
            ok=True,
            n_rows=df.height,
            n_positive=int(df["label"].sum()) if df.height else 0,
            n_subjects=df["subject_id"].n_unique() if df.height else 0,
            rows=rows_to_records(df.head(max(0, int(max_rows)))),
        )
    out["seconds"] = round(time.perf_counter() - t0, 3)
    return out


def main(argv: list[str] | None = None) -> int:
    """CLI: python -m clinforma.tools.aces_runner config.yaml [--data demo|<parquet>] [--rows N] [--json]"""
    import argparse
    import json

    ap = argparse.ArgumentParser(description="Run an ACES config on the demo data or a MEDS parquet file.")
    ap.add_argument("config", help="path to an ACES task config (YAML)")
    ap.add_argument("--data", default="demo", help='"demo" (default) or a MEDS parquet file, e.g. from build_timeline')
    ap.add_argument("--rows", type=int, default=20, help="rows to show (default 20)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    res = run_aces(Path(args.config).read_text(), args.data, max_rows=args.rows)
    if args.json:
        print(json.dumps(res, indent=2))
    elif not res["ok"]:
        print(f"ERROR: {res['error']}")
    else:
        print(f"{res['n_rows']} rows, {res['n_positive']} positive, {res['n_subjects']} patients ({res['seconds']} s)")
        for r in res["rows"]:
            print(f"  {r['subject_id']}  {r['prediction_time']}  {r['label']}")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    import sys

    sys.exit(main())
