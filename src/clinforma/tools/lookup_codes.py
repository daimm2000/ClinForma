"""lookup_codes: search the MIMIC-IV demo vocabulary.

Returns vocabulary entries and aggregate counts only (code, description, number of
events and patients, unit and value range). It never returns patient rows.

CLI: python -m clinforma.tools.lookup_codes "creatinine" [--limit 20] [--prefix LAB]
"""

from __future__ import annotations

import argparse
import json
import math
from functools import lru_cache

import polars as pl

from clinforma.paths import vocab_path

FIELDS = ["code", "description", "count", "n_subjects", "unit", "value_min", "value_p50", "value_max"]


@lru_cache(maxsize=1)
def load_vocab() -> pl.DataFrame:
    path = vocab_path()
    if not path.exists():
        raise FileNotFoundError(f"Vocabulary not found at {path}; run: bash scripts/build_demo_data.sh")
    return pl.read_parquet(path).with_columns(
        (pl.col("code").str.to_lowercase() + " " + pl.col("description").fill_null("").str.to_lowercase()).alias("_text")
    )


@lru_cache(maxsize=1)
def known_codes() -> frozenset[str]:
    """Every code observed in the demo data."""
    return frozenset(load_vocab()["code"].to_list())


def _clean(v):
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    if isinstance(v, float):
        return round(v, 4)
    return v


def lookup_codes(query: str, limit: int = 20, prefix: str | None = None) -> dict:
    """Search codes in the demo vocabulary.

    Args:
        query: words or code fragments, all of which must appear (case-insensitive) in the
            code or its description, e.g. "creatinine serum" or "I50". A query starting with
            "^" is a regular expression over the code, e.g. "^DIAGNOSIS//ICD//(9CM//428|10CM//I50)",
            which shows exactly which demo codes an ACES regex predicate would match.
        limit: maximum number of matches returned (most frequent first).
        prefix: optional code prefix filter, e.g. "LAB", "DIAGNOSIS", "MEDICATION".

    Returns:
        {"query", "total_matches", "matches": [{code, description, count, n_subjects, unit,
        value_min, value_p50, value_max}], "error"}.
    """
    vocab = load_vocab()
    query = (query or "").strip()
    limit = max(1, min(int(limit), 500))
    out = {"query": query, "total_matches": 0, "matches": [], "error": None}
    if prefix:
        vocab = vocab.filter(pl.col("code").str.starts_with(prefix.rstrip("/").upper() + "//") | (pl.col("code") == prefix.upper()))
    if not query:
        out["error"] = "empty query"
        return out
    if query.startswith("^"):
        try:
            hits = vocab.filter(pl.col("code").str.contains(query))
        except Exception as e:  # invalid regex
            out["error"] = f"invalid regex: {e}"
            return out
        hits = hits.with_columns(pl.lit(0).alias("_rank"))
    else:
        tokens = [t.lower() for t in query.split() if t]
        cond = pl.lit(True)
        for t in tokens:
            cond = cond & pl.col("_text").str.contains(t, literal=True)
        hits = vocab.filter(cond)
        # Rank codes whose own text contains every token ahead of description-only matches.
        code_cond = pl.lit(True)
        for t in tokens:
            code_cond = code_cond & pl.col("code").str.to_lowercase().str.contains(t, literal=True)
        hits = hits.with_columns(pl.when(code_cond).then(0).otherwise(1).alias("_rank"))
    hits = hits.sort(["_rank", "count"], descending=[False, True])
    out["total_matches"] = hits.height
    out["matches"] = [{k: _clean(row[k]) for k in FIELDS} for row in hits.head(limit).iter_rows(named=True)]
    return out


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Search the MIMIC-IV demo code vocabulary.")
    ap.add_argument("query")
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--prefix", default=None)
    ap.add_argument("--json", action="store_true", help="print JSON instead of a table")
    args = ap.parse_args(argv)
    res = lookup_codes(args.query, limit=args.limit, prefix=args.prefix)
    if args.json:
        print(json.dumps(res, indent=2))
        return
    if res["error"]:
        print("error:", res["error"])
    print(f"{res['total_matches']} matches for {res['query']!r} (showing {len(res['matches'])})")
    for m in res["matches"]:
        rng = ""
        if m["value_p50"] is not None:
            rng = f"  values {m['value_min']}..{m['value_max']} (median {m['value_p50']})"
        print(f"{m['count']:>7}  {m['n_subjects']:>3} pts  {m['code']}  |  {m['description']}{rng}")


if __name__ == "__main__":
    main()
