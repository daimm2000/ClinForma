"""Filesystem locations used across ClinForma.

Relative paths are resolved against the repository root, so commands work from any
working directory. ``DEMO_DATA`` and ``CLINFORMA_VOCAB`` in the environment override
the defaults.
"""

from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _resolve(value: str) -> Path:
    p = Path(value).expanduser()
    return p if p.is_absolute() else REPO_ROOT / p


def demo_data_path() -> Path:
    """The MIMIC-IV demo in MEDS, all splits concatenated into one parquet file."""
    return _resolve(os.environ.get("DEMO_DATA", "data/meds/demo_all.parquet"))


def vocab_path() -> Path:
    """One row per code observed in the demo data (built by ``scripts/build_vocab.py``)."""
    return _resolve(os.environ.get("CLINFORMA_VOCAB", "data/meds/vocab.parquet"))


def meds_dataset_dir() -> Path:
    """The sharded MEDS dataset written by the ETL."""
    return REPO_ROOT / "data" / "meds" / "mimiciv_demo"


def runs_dir() -> Path:
    """Run traces: ``results/runs/<run_id>/``."""
    return _resolve(os.environ.get("CLINFORMA_RUNS_DIR", "results/runs"))


def cache_dir() -> Path:
    """On-disk LLM response cache."""
    return _resolve(os.environ.get("CLINFORMA_CACHE_DIR", ".cache/llm"))
