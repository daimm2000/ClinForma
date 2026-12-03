"""Downstream experiment (brief §5.7): what label errors do to a model trained on full MIMIC-IV.

For one task, every label definition (the reference config and each system's final config) gets a MEDS-Tab
label folder: train and tuning labels come from the definition, held_out labels from the reference. A model
trained on each folder is then tested on the same reference labels, so a lower test AUC measures what the
definition's label errors cost.

    # here, after the formal run (no data needed): the configs to take to the credentialed machine
    python -m clinforma.downstream export --batch results/eval/heldout --task <id> --out results/downstream/<id>

    # on the credentialed machine, outside Claude Code and with no LLM involved (scripts/downstream/README.md)
    python -m clinforma.downstream labels --meds-root <FULL_MEDS_ROOT> --task-dir results/downstream/<id> --work <WORK>
    bash scripts/downstream/run_meds_tab.sh <FULL_MEDS_ROOT> <WORK> [n_trials]
    python -m clinforma.downstream summarize --work <WORK> --out results/downstream/<id>

``labels`` and ``summarize`` print and write aggregate numbers only (rows, subjects, positives, overlap, AUC);
the label files stay in ``<WORK>``, which must not be inside the repository or shared with an LLM.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import polars as pl

from clinforma.paths import REPO_ROOT, runs_dir

REFERENCE = "reference"
LABEL_SCHEMA = {"subject_id": pl.Int64, "prediction_time": pl.Datetime("us"), "boolean_value": pl.Boolean}
SPLITS = ("train", "tuning", "held_out")
KEY = ["subject_id", "prediction_time"]


def safe_name(label: str) -> str:
    """A definition name usable as a file name and a Hydra override value (e.g. adaptive@gemini -> adaptive_gemini)."""
    return re.sub(r"[^A-Za-z0-9_-]+", "_", label).strip("_") or "definition"


# -- export --------------------------------------------------------------------------------------------------

def export(batch_dir: str | Path, task_id: str, out_dir: str | Path, run_index: int = 0) -> dict:
    """Write configs/reference.yaml and configs/<system>.yaml (each system's final config) plus a manifest."""
    rows = [json.loads(line) for line in (Path(batch_dir) / "scores.jsonl").read_text().splitlines() if line.strip()]
    rows = [r for r in rows if r["task_id"] == task_id and r.get("run_index", 0) == run_index]
    if not rows:
        raise SystemExit(f"no runs of task {task_id!r} (run index {run_index}) in {batch_dir}/scores.jsonl")
    cfg_dir = Path(out_dir) / "configs"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    task_set = rows[0].get("task_set", "heldout")
    ref = REPO_ROOT / "eval" / "tasks" / task_set / task_id / "reference.yaml"
    (cfg_dir / f"{REFERENCE}.yaml").write_text(ref.read_text())
    manifest = {"task_id": task_id, "task_set": task_set, "run_index": run_index, "batch": str(batch_dir),
                "definitions": {REFERENCE: {"source": str(ref.relative_to(REPO_ROOT))}}}
    for r in sorted(rows, key=lambda r: r.get("label", r["system"])):
        name = safe_name(r.get("label") or r["system"])
        state = json.loads((runs_dir() / r["run_id"] / "state.json").read_text())
        entry = {"run_id": r["run_id"], "status": r["status"]}
        if state.get("final_config"):
            (cfg_dir / f"{name}.yaml").write_text(state["final_config"])
        else:
            entry["skipped"] = "the run produced no final config"
        manifest["definitions"][name] = entry
    (Path(out_dir) / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


# -- labels --------------------------------------------------------------------------------------------------

def data_shards(meds_root: str | Path) -> list[tuple[str, str, Path]]:
    """(split, shard name, path) for every ``data/<split>/<shard>.parquet`` of a MEDS dataset."""
    shards = []
    for split in SPLITS:
        for fp in sorted((Path(meds_root) / "data" / split).glob("*.parquet")):
            shards.append((split, fp.stem, fp))
    if not shards:
        raise SystemExit(f"no MEDS shards under {meds_root}/data/<split>/*.parquet")
    return shards


def _as_labels(df: pl.DataFrame) -> pl.DataFrame:
    if df.height == 0:
        return pl.DataFrame(schema=LABEL_SCHEMA)
    return df.select(pl.col("subject_id").cast(pl.Int64), pl.col("prediction_time").cast(pl.Datetime("us")),
                     pl.col("label").cast(pl.Boolean).alias("boolean_value"))


def _run_aces(config_yaml: str, shard: Path) -> pl.DataFrame:
    from clinforma.tools.aces_runner import run_aces_df

    return run_aces_df(config_yaml, shard)


def _label_job(job: tuple) -> tuple[str, str, str | None]:
    """Label one shard with one definition; return (name, shard, error type or None). Never returns data."""
    name, cfg, fp, out, run = job
    try:
        _as_labels(run(cfg, fp)).write_parquet(out)
        return name, str(fp), None
    except Exception as e:  # an ACES error on full data: report the type only, never data
        return name, str(fp), type(e).__name__


class _Inline:
    """A stand-in for a process pool: runs jobs one by one in this process."""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    @staticmethod
    def map(fn, jobs):
        return (fn(j) for j in jobs)


def make_labels(meds_root: str | Path, task_dir: str | Path, work: str | Path,
                run: Callable[[str, Path], pl.DataFrame] = _run_aces, log=print, workers: int = 1) -> pl.DataFrame:
    """Run every definition on every shard (``workers`` shards at a time); write raw labels and the MEDS-Tab
    label folders; return the aggregate counts."""
    work = Path(work)
    configs = {fp.stem: fp.read_text() for fp in sorted((Path(task_dir) / "configs").glob("*.yaml"))}
    if REFERENCE not in configs:
        raise SystemExit(f"{task_dir}/configs/{REFERENCE}.yaml is missing")
    shards = data_shards(meds_root)
    jobs = []
    for name, cfg in configs.items():
        for split, shard, fp in shards:
            out = work / "raw" / name / split / f"{shard}.parquet"
            out.parent.mkdir(parents=True, exist_ok=True)
            jobs.append((name, cfg, fp, out, run))
    errors: dict[str, str] = {}
    results = []
    with ProcessPoolExecutor(max_workers=workers) if workers > 1 else _Inline() as pool:
        for res in pool.map(_label_job, jobs):
            results.append(res)
            if len(results) % 25 == 0 or len(results) == len(jobs):
                log(f"labelled {len(results)}/{len(jobs)} shard-definition pairs")
    for name, shard, err in results:
        if err and name not in errors:
            errors[name] = err
            log(f"{name}: ACES failed on {Path(shard).parent.name}/{Path(shard).stem} ({err}); definition skipped")
    for name in configs:
        if name not in errors:
            log(f"{name}: labels written for {len(shards)} shards")
    if REFERENCE in errors:
        raise SystemExit("the reference config failed; nothing to compare against")
    for name in configs:
        if name in errors:
            continue
        for split, shard, _ in shards:
            src = work / "raw" / (REFERENCE if split == "held_out" else name) / split / f"{shard}.parquet"
            dst = work / "tasks" / name / split / f"{shard}.parquet"
            dst.parent.mkdir(parents=True, exist_ok=True)
            pl.read_parquet(src).write_parquet(dst)
    summary = label_summary(work, [n for n in configs if n not in errors], errors)
    summary.write_csv(work / "labels_summary.csv")
    return summary


def _read_raw(work: Path, name: str, splits=SPLITS) -> pl.DataFrame:
    parts = [pl.read_parquet(fp) for s in splits for fp in sorted((work / "raw" / name / s).glob("*.parquet"))]
    return pl.concat(parts) if parts else pl.DataFrame(schema=LABEL_SCHEMA)


def _by_key(df: pl.DataFrame) -> pl.DataFrame:
    """One label per (subject, prediction time), positive if any row is: ACES can emit duplicate rows."""
    return df.group_by(KEY).agg(pl.col("boolean_value").any())


def label_summary(work: str | Path, names: list[str], errors: dict[str, str] | None = None) -> pl.DataFrame:
    """Per definition: rows, subjects, positives and prevalence (all splits and train), and overlap with the
    reference on unique (subject, prediction time) keys: shared keys, Jaccard, and label agreement on them."""
    work = Path(work)
    ref = _by_key(_read_raw(work, REFERENCE))
    out = []
    for name in names:
        df, train = _read_raw(work, name), _read_raw(work, name, ("train",))
        keys = _by_key(df)
        both = keys.join(ref, on=KEY, how="inner", suffix="_ref")
        union = keys.height + ref.height - both.height
        out.append({
            "definition": name, "rows": df.height, "subjects": df["subject_id"].n_unique(),
            "positives": int(df["boolean_value"].sum() or 0),
            "prevalence": (df["boolean_value"].sum() or 0) / df.height if df.height else None,
            "train_rows": train.height,
            "train_prevalence": (train["boolean_value"].sum() or 0) / train.height if train.height else None,
            "shared_rows": both.height, "jaccard": both.height / union if union else None,
            "label_agreement": (both["boolean_value"] == both["boolean_value_ref"]).mean() if both.height else None,
            "error": None,
        })
    for name, err in (errors or {}).items():
        out.append({"definition": name, "error": err})
    return pl.DataFrame(out, infer_schema_length=None)


# -- summarize -----------------------------------------------------------------------------------------------

def best_trial(work: str | Path, name: str) -> dict | None:
    """The MEDS-Tab sweep's best trial (by tuning AUC) of the latest model run for one definition."""
    runs = sorted((Path(work) / f"tab_{name}" / "model").glob("*/sweep_results_summary.parquet"))
    if not runs:
        return None
    top = pl.read_parquet(runs[-1]).sort("tuning_auc", descending=True, nulls_last=True).row(0, named=True)
    return {"tuning_auc": top["tuning_auc"], "test_auc": top["test_auc"]}


def summarize(work: str | Path) -> pl.DataFrame:
    counts = pl.read_csv(Path(work) / "labels_summary.csv")
    rows = []
    for r in counts.iter_rows(named=True):
        bt = best_trial(work, r["definition"]) if not r.get("error") else None
        rows.append({**r, "tuning_auc": bt and bt["tuning_auc"], "test_auc": bt and bt["test_auc"]})
    order = {REFERENCE: 0}
    return pl.DataFrame(rows, infer_schema_length=None).sort(
        pl.col("definition").replace_strict(order, default=1, return_dtype=pl.Int8), "definition")


def _f(x, fmt: str) -> str:
    return "n/a" if x is None else fmt.format(x)


def markdown(df: pl.DataFrame, title: str = "") -> str:
    lines = [f"## Downstream{': ' + title if title else ''}", "",
             "Train and tuning labels from each definition; every model is tested on the reference labels of the "
             "held_out split.", "",
             "| Definition | Rows | Positives | Prevalence | Shared with reference | Jaccard | Label agreement "
             "| Tuning AUC | Test AUC |", "|---|---|---|---|---|---|---|---|---|"]
    for r in df.iter_rows(named=True):
        if r.get("error"):
            lines.append(f"| {r['definition']} | ACES failed ({r['error']}) | | | | | | | |")
            continue
        lines.append(f"| {r['definition']} | {r['rows']} | {r['positives']} | {_f(r['prevalence'], '{:.1%}')} "
                     f"| {r['shared_rows']} | {_f(r['jaccard'], '{:.2f}')} | {_f(r['label_agreement'], '{:.1%}')} "
                     f"| {_f(r.get('tuning_auc'), '{:.3f}')} | {_f(r.get('test_auc'), '{:.3f}')} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m clinforma.downstream", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export", help="copy the reference and each system's final config (no data needed)")
    e.add_argument("--batch", required=True)
    e.add_argument("--task", required=True)
    e.add_argument("--out", required=True)
    e.add_argument("--run-index", type=int, default=0)
    lab = sub.add_parser("labels", help="run every definition on a MEDS dataset; write MEDS-Tab label folders")
    lab.add_argument("--meds-root", required=True, help="MEDS dataset root (holds data/<split>/*.parquet)")
    lab.add_argument("--task-dir", required=True, help="the export folder (holds configs/)")
    lab.add_argument("--work", required=True, help="output folder for labels and models, outside the repo")
    lab.add_argument("--workers", type=int, default=1, help="shards labelled in parallel (each loads one shard)")
    s = sub.add_parser("summarize", help="aggregate counts and test AUC per definition")
    s.add_argument("--work", required=True)
    s.add_argument("--out", help="write downstream.md and downstream.csv here (aggregates only)")
    args = ap.parse_args(argv)

    if args.cmd == "export":
        m = export(args.batch, args.task, args.out, args.run_index)
        print(f"{args.out}/configs: " + ", ".join(m["definitions"]))
    elif args.cmd == "labels":
        work = Path(args.work).resolve()
        if REPO_ROOT.resolve() in (work, *work.parents):
            ap.error("--work must be outside the repository: label files are patient-level")
        summary = make_labels(args.meds_root, args.task_dir, work, workers=args.workers)
        with pl.Config(tbl_rows=-1, tbl_cols=-1, tbl_width_chars=200):
            print(summary)
    else:
        df = summarize(args.work)
        md = markdown(df, Path(args.out).name if args.out else "")
        sys.stdout.write(md)
        if args.out:
            Path(args.out).mkdir(parents=True, exist_ok=True)
            (Path(args.out) / "downstream.md").write_text(md)
            df.write_csv(Path(args.out) / "downstream.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
