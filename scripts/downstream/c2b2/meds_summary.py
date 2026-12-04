"""Aggregate facts about a MEDS dataset, safe to read anywhere: no subject id, no time, no value.

    python meds_summary.py <MEDS root> [--compare <other MEDS root>] [--out FILE]

Writes the dataset's name and version fields (``metadata/dataset.json``), the number of shards per split, of
subjects, of events and of distinct codes in the code table, and the number of code families (the first two
parts of a code, digits masked). With ``--compare`` it adds how many codes of the other dataset's code table
are in this one's: a full build made with the demo's ETL version should hold nearly all of the demo's codes.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

import polars as pl

KEEP = ("dataset_name", "dataset_version", "etl_name", "etl_version", "meds_version", "created_at")


def codes_of(root: Path) -> set[str]:
    return set(pl.read_parquet(root / "metadata" / "codes.parquet", columns=["code"])["code"].drop_nulls().to_list())


def family(code: str) -> str:
    return "//".join(re.sub(r"[0-9]+", "#", p) if i else p for i, p in enumerate(code.split("//")[:2]))


def summary(root: Path, compare: Path | None = None) -> dict:
    meta = json.loads((root / "metadata" / "dataset.json").read_text())
    shards = sorted((root / "data").glob("*/*.parquet"))
    per_split = Counter(p.parent.name for p in shards)
    n_events = sum(pl.scan_parquet(p).select(pl.len()).collect().item() for p in shards)
    splits = root / "metadata" / "subject_splits.parquet"
    codes = codes_of(root)
    out = {
        **{k: meta.get(k) for k in KEEP},
        "n_shards": dict(per_split), "n_events": n_events,
        "n_subjects": pl.scan_parquet(splits).select(pl.len()).collect().item() if splits.is_file() else None,
        "n_codes_in_code_table": len(codes),
        "largest_code_families": dict(Counter(family(c) for c in codes).most_common(25)),
    }
    if compare is not None:
        other = codes_of(compare)
        out["compare"] = {"other_codes": len(other), "other_codes_present_here": len(other & codes)}
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("root")
    ap.add_argument("--compare")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    text = json.dumps(summary(Path(a.root), Path(a.compare) if a.compare else None), indent=2)
    if a.out:
        Path(a.out).write_text(text + "\n")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
