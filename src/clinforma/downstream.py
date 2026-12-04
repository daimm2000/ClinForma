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

The label files stay in ``<WORK>``, which must not be inside the repository or shared with an LLM, and so does
``<WORK>/labels_summary.csv``, the exact counts per definition (``EXACT``). ``labels`` and ``summarize`` print and
write only the published table (``published``), the one that leaves the machine: per definition its labels' size,
their comparison with the reference's, and the AUCs.

What the published table withholds (analysis plan §3: no count from 1 to 9 from the full data leaves the cluster,
nor anything that gives one back or narrows it; the rule of the scores file, ``eval/fullscore.py``, review G1). Its
counts are of unique (subject, prediction time) keys, a key positive when any of its rows is (ACES can emit duplicate
rows, and a count of rows beside one of keys would tell how many). Per definition it writes the keys, subjects and
positive keys and their share, the same for the train split, and against the reference the keys both have, their
Jaccard index and the share of them with the same label (both rounded down to three decimals). Together with the
reference's row these give back the definition's cells (``own_cells``, ``comparison_cells``): its positive and
negative keys in the train split and outside it, its subjects and its keys beyond one per subject, and the keys only
it has, only the reference has, and both have with the same label or another. A definition with any cell from 1 to 9
shows "withheld" in every count and index; when the reference has one, every definition does, since each comparison
involves the reference (``withheld``). The AUCs are rounded down to three decimals; a tuning AUC is withheld when
the definition's tuning labels have 1 to 9 positive or negative rows, and every test AUC when the reference's held_out
labels do (an AUC over few rows of one class takes few values). Open: that a definition is withheld says that one of
its cells, or one of the reference's, is from 1 to 9, but not which.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from collections.abc import Callable, Mapping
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


EXACT = ("rows", "keys", "subjects", "positives", "train_keys", "train_positives", "shared", "agree", "tuning_rows",
         "tuning_positive_rows", "held_out_rows", "held_out_positive_rows")
"""The exact counts per definition in ``<WORK>/labels_summary.csv``, which never leaves the machine: its label rows;
of its unique (subject, prediction time) keys the number, their subjects and the positive ones, the same in the train
split, and those the reference has too (``shared``) and of them those with the reference's label (``agree``); and the
rows and positive rows of its tuning and held_out labels (the AUCs are computed on rows)."""


def _positives(df: pl.DataFrame) -> int:
    return int(df["boolean_value"].sum() or 0)


def label_summary(work: str | Path, names: list[str], errors: dict[str, str] | None = None) -> pl.DataFrame:
    """Per definition, the exact counts ``EXACT`` (the rows of a definition that failed: its error alone)."""
    work = Path(work)
    ref = _by_key(_read_raw(work, REFERENCE))
    out = []
    for name in names:
        df = _read_raw(work, name)
        keys, train = _by_key(df), _by_key(_read_raw(work, name, ("train",)))
        tuning, held_out = _read_raw(work, name, ("tuning",)), _read_raw(work, name, ("held_out",))
        both = keys.join(ref, on=KEY, how="inner", suffix="_ref")
        out.append({
            "definition": name, "rows": df.height, "keys": keys.height, "subjects": keys["subject_id"].n_unique(),
            "positives": _positives(keys), "train_keys": train.height, "train_positives": _positives(train),
            "shared": both.height, "agree": int((both["boolean_value"] == both["boolean_value_ref"]).sum()),
            "tuning_rows": tuning.height, "tuning_positive_rows": _positives(tuning),
            "held_out_rows": held_out.height, "held_out_positive_rows": _positives(held_out),
            "error": None,
        })
    for name, err in (errors or {}).items():
        out.append({"definition": name, "error": err})
    return pl.DataFrame(out, infer_schema_length=None)


# -- the published table -------------------------------------------------------------------------------------

WITHHELD = "withheld"
COUNTS = ("rows", "subjects", "positives", "prevalence", "train_rows", "train_prevalence", "shared_rows", "jaccard",
          "label_agreement")
"""The published columns computed from a definition's counts (of keys: ``rows`` is its keys, ``train_rows`` those of
the train split, ``shared_rows`` those the reference has too); "withheld" for a definition in ``withheld``."""
AUCS = ("tuning_auc", "test_auc")
COLUMNS = ("definition", *COUNTS, *AUCS, "error")
"""The columns of the published table (``downstream.csv``)."""


def _small(n: int) -> bool:
    return 1 <= n <= 9


def floor3(num: int, den: int) -> float:
    """``num / den`` rounded down to three decimals in whole numbers, as the scores file writes its indices
    (``eval/fullscore.py``, ``floor3``): 1.0 only for equal sets."""
    return (num * 1000 // den) / 1000


def own_cells(row: Mapping) -> dict[str, int]:
    """The cells of a definition's own keys that its published counts give back: its positive and negative keys in
    the train split and outside it, its subjects, and its keys beyond one per subject."""
    k, p, tk, tp, s = (int(row[f]) for f in ("keys", "positives", "train_keys", "train_positives", "subjects"))
    return {"train_positive": tp, "train_negative": tk - tp, "other_positive": p - tp,
            "other_negative": (k - p) - (tk - tp), "subjects": s, "keys_beyond_one_per_subject": k - s}


def comparison_cells(row: Mapping, ref: Mapping) -> dict[str, int]:
    """The cells of a definition's comparison with the reference that the published counts give back, with the
    reference's: the keys only it has, only the reference has, and both have with the same label or another."""
    k, shared, agree = (int(row[f]) for f in ("keys", "shared", "agree"))
    return {"only_definition": k - shared, "only_reference": int(ref["keys"]) - shared, "same_label": agree,
            "other_label": shared - agree}


def _reference(rows: list[Mapping]) -> Mapping:
    ref = [r for r in rows if r["definition"] == REFERENCE and not r.get("error")]
    if not ref:
        raise SystemExit("the summary has no reference row without an error: nothing to compare against")
    return ref[0]


def withheld(rows: list[Mapping]) -> set[str]:
    """The definitions (without an error) whose counts the published table withholds: those with a cell from 1 to 9
    (``own_cells``, ``comparison_cells``), and every one when the reference has one."""
    ok = [r for r in rows if not r.get("error")]
    ref = _reference(ok)
    if any(map(_small, own_cells(ref).values())):
        return {r["definition"] for r in ok}
    return {r["definition"] for r in ok
            if any(map(_small, (*own_cells(r).values(), *comparison_cells(r, ref).values())))}


def _classes_small(row: Mapping, split: str) -> bool:
    """Whether the definition's labels of ``split`` have 1 to 9 positive or negative rows."""
    n, pos = int(row.get(f"{split}_rows") or 0), int(row.get(f"{split}_positive_rows") or 0)
    return _small(pos) or _small(n - pos)


def floor_auc(x) -> float | None:
    """An AUC rounded down to three decimals (None for none, or NaN)."""
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return None
    return math.floor(round(float(x) * 1000, 6)) / 1000


def published(rows: list[Mapping]) -> list[dict]:
    """The table that leaves the machine, one row per definition (``COLUMNS``) from the exact rows (``EXACT``, and
    ``tuning_auc`` and ``test_auc`` when the models exist): the counts of a definition in ``withheld`` are
    "withheld"; the indices and AUCs are rounded down to three decimals; a tuning AUC is "withheld" when the
    definition's tuning labels have 1 to 9 positive or negative rows, and every test AUC when the reference's
    held_out labels do. A definition that failed gives its error and nothing else."""
    ref = _reference(rows)
    hidden, test_hidden = withheld(rows), _classes_small(ref, "held_out")
    out = []
    for r in rows:
        if r.get("error"):
            out.append({"definition": r["definition"], **{c: None for c in (*COUNTS, *AUCS)}, "error": r["error"]})
            continue
        if r["definition"] in hidden:
            counts = {c: WITHHELD for c in COUNTS}
        else:
            k, shared, tk = int(r["keys"]), int(r["shared"]), int(r["train_keys"])
            union = k + int(ref["keys"]) - shared
            counts = {"rows": k, "subjects": int(r["subjects"]), "positives": int(r["positives"]),
                      "prevalence": int(r["positives"]) / k if k else None, "train_rows": tk,
                      "train_prevalence": int(r["train_positives"]) / tk if tk else None, "shared_rows": shared,
                      "jaccard": floor3(shared, union) if union else None,
                      "label_agreement": floor3(int(r["agree"]), shared) if shared else None}
        tuning, test = floor_auc(r.get("tuning_auc")), floor_auc(r.get("test_auc"))
        out.append({"definition": r["definition"], **counts,
                    "tuning_auc": WITHHELD if tuning is not None and _classes_small(r, "tuning") else tuning,
                    "test_auc": WITHHELD if test is not None and test_hidden else test, "error": None})
    return out


def write_csv(rows: list[Mapping], path: str | Path) -> None:
    """The published table as CSV (``COLUMNS``; an empty cell for none)."""
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({c: "" if r.get(c) is None else r[c] for c in COLUMNS})


# -- summarize -----------------------------------------------------------------------------------------------

def best_trial(work: str | Path, name: str) -> dict | None:
    """The MEDS-Tab sweep's best trial (by tuning AUC) of the latest model run for one definition."""
    runs = sorted((Path(work) / f"tab_{name}" / "model").glob("*/sweep_results_summary.parquet"))
    if not runs:
        return None
    top = pl.read_parquet(runs[-1]).sort("tuning_auc", descending=True, nulls_last=True).row(0, named=True)
    return {"tuning_auc": top["tuning_auc"], "test_auc": top["test_auc"]}


def exact_rows(work: str | Path) -> list[dict]:
    """The exact counts of ``<WORK>/labels_summary.csv`` with each definition's best trial (``tuning_auc``,
    ``test_auc``; None before the models exist), the reference first. Never leaves the machine."""
    counts = pl.read_csv(Path(work) / "labels_summary.csv", infer_schema_length=None)
    if "keys" not in counts.columns:
        raise SystemExit(f"{Path(work) / 'labels_summary.csv'} was written before the published table's rule (it has "
                         "no keys): run labels again")
    rows = []
    for r in counts.iter_rows(named=True):
        bt = best_trial(work, r["definition"]) if not r.get("error") else None
        rows.append({**r, "tuning_auc": bt and bt["tuning_auc"], "test_auc": bt and bt["test_auc"]})
    return sorted(rows, key=lambda r: (r["definition"] != REFERENCE, r["definition"]))


def summarize(work: str | Path) -> list[dict]:
    """The published table (``published``) of a work folder: what leaves the machine."""
    return published(exact_rows(work))


def _f(x, fmt: str) -> str:
    if x is None:
        return "n/a"
    return x if isinstance(x, str) else fmt.format(x)


def markdown(rows: list[Mapping], title: str = "") -> str:
    """The published table (``published``) as markdown."""
    lines = [f"## Downstream{': ' + title if title else ''}", "",
             "Train and tuning labels from each definition; every model is tested on the reference labels of the "
             "held_out split. Counts are of unique (subject, prediction time) keys; \"withheld\": a count of the "
             "definition, of the reference or of their comparison is from 1 to 9, or, for an AUC, the rows of one "
             "class of its split (analysis plan §3).", "",
             "| Definition | Rows | Positives | Prevalence | Shared with reference | Jaccard | Label agreement "
             "| Tuning AUC | Test AUC |", "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        if r.get("error"):
            lines.append(f"| {r['definition']} | ACES failed ({r['error']}) | | | | | | | |")
            continue
        lines.append(f"| {r['definition']} | {_f(r['rows'], '{}')} | {_f(r['positives'], '{}')} "
                     f"| {_f(r['prevalence'], '{:.1%}')} | {_f(r['shared_rows'], '{}')} | {_f(r['jaccard'], '{:.3f}')} "
                     f"| {_f(r['label_agreement'], '{:.1%}')} | {_f(r.get('tuning_auc'), '{:.3f}')} "
                     f"| {_f(r.get('test_auc'), '{:.3f}')} |")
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
    s = sub.add_parser("summarize", help="the published table: counts, overlap and AUCs per definition, withheld "
                                         "where a count is from 1 to 9")
    s.add_argument("--work", required=True)
    s.add_argument("--out", help="write downstream.md and downstream.csv here (the published table only)")
    args = ap.parse_args(argv)

    if args.cmd == "export":
        m = export(args.batch, args.task, args.out, args.run_index)
        print(f"{args.out}/configs: " + ", ".join(m["definitions"]))
    elif args.cmd == "labels":
        work = Path(args.work).resolve()
        if REPO_ROOT.resolve() in (work, *work.parents):
            ap.error("--work must be outside the repository: label files are patient-level")
        summary = make_labels(args.meds_root, args.task_dir, work, workers=args.workers)
        sys.stdout.write(markdown(published(summary.to_dicts())))      # the exact counts stay in labels_summary.csv
    else:
        rows = summarize(args.work)
        md = markdown(rows, Path(args.out).name if args.out else "")
        sys.stdout.write(md)
        if args.out:
            Path(args.out).mkdir(parents=True, exist_ok=True)
            (Path(args.out) / "downstream.md").write_text(md)
            write_csv(rows, Path(args.out) / "downstream.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
