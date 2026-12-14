"""The tasks that no arm got right, kept and left out (post hoc; Howie, Dec 6).

    python -m clinforma.eval.unsolved BATCH --versions DIR [DIR ...] [--also DIR ...] [--out DIR] [--demo-preview]

Howie (Dec 6) asked whether the held-out tasks that no system had got right in any version should be deleted or
analysed apart, since they cannot tell the systems apart. Once the batch has started no task is removed (analysis
plan §13), so the primary results keep every task. This module gives the other view beside them, labelled post hoc
in both of its files:

- ``never_right``: the tasks that no row got right in BATCH, the ``--versions`` folders (the systems' versions) and
  the ``--also`` folders (for example the ablation arms). Every label counts, so a task that only an ablation arm got
  right is not among them;
- the interim analysis of BATCH (``confirm.analyse`` on run 0, as ``confirm --interim`` computes it), with every task
  and without those tasks. A task that every system gets wrong has the value 0 in every comparison of correctness and
  drops out of its test (plan §5), so P and the paired splits do not move and only the shares of correct runs grow.
  Key-matched recall (H2) and tokens (H3) are not correctness: those tasks still count there, and leaving them out can
  change H2's and H3's k and p;
- the runs on those tasks, set beside the wrong runs on the other tasks. These runs come from BATCH and from the
  single, fixed and adaptive runs of every ``--versions`` folder (an ``--also`` folder's rows count for "got right"
  only, because an ablation folder can hold replays of another batch's runs). For each run: did its config run? Did it
  give the reference's rows on the demo data and pass every hidden patient, so that it is wrong on the full data only?
  Do its rows equal those of one alternative of a must-ask decision (``full_equal_alternatives``: that decision taken
  the other way)? Does S1 make it right? How close are its rows (median row Jaccard and label agreement on the full
  data)?
- the median tokens of a run (``tokens_spent``, without system failures, as H3 counts them) on those tasks and on the
  others.

Every output is aggregate: no task is named, listed or given a value of its own. The files of a held-out batch can
therefore be committed. Correctness is each folder's own. A held-out folder not scored on the full data is refused
unless ``--demo-preview`` is given (``fulldata.check``), and the files of a preview start with its stamp.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from fractions import Fraction
from pathlib import Path

from clinforma.eval import confirm, fulldata
from clinforma.eval.rows import is_heldout, load_rows, stamped, stamped_json

STEM = "unsolved"
SYSTEMS = confirm.SYSTEMS
VIEWS = ("all", "without")
PAIRS = ("adaptive vs single", "fixed vs single", "adaptive vs fixed")
POST_HOC = ("Post hoc (Howie, Dec 6), chosen after the results had been seen. The primary results keep every task "
            "(analysis plan §13: once the batch has started no task is removed); this is a second view beside them.")


def never_right(row_sets: Iterable[Iterable[Mapping]]) -> set[str]:
    """The tasks of the rows that no row got right, in any set, label or run index."""
    tasks, right = set(), set()
    for rows in row_sets:
        for r in rows:
            tasks.add(r["task_id"])
            if r.get("correct"):
                right.add(r["task_id"])
    return tasks - right


def _num(x) -> float | None:
    return None if x is None else float(x)


def member(m: Mapping) -> dict:
    """What a member of the family shows: its verdict, k, estimate (a share difference; H3 also its token ratio), p,
    and its split (H2: one split per comparison with the single agent)."""
    if not m.get("computed"):
        return {"computed": False, "reason": m.get("reason")}
    out = {"computed": True, "verdict": m.get("verdict"), "k": m.get("k"), "p": _num(m.get("p")),
           "estimate": _num(m.get("estimate"))}
    if m.get("ratio") is not None:
        out["ratio"] = float(m["ratio"])
    if isinstance(m.get("comparisons"), Mapping):
        out["splits"] = {lab: list(c["split"]) for lab, c in m["comparisons"].items()}
    elif m.get("split") is not None:
        out["split"] = list(m["split"])
    return out


def view(res: Mapping) -> dict:
    """The aggregate parts of one ``confirm.analyse`` result: number of tasks, correct runs per system with their
    interval, the paired splits of correctness, and the four members. Nothing that names a task."""
    acc = res["secondary"]["accuracy"]
    return {
        "n_tasks": res["n_tasks"], "n_underspecified": res["n_underspecified"],
        "accuracy": {lab: {"correct": a["solved"], "n_tasks": a["n_tasks"], "share": _num(a["mean"]),
                           "low": _num(a["low"]), "high": _num(a["high"])} for lab, a in acc.items()},
        "paired": {pair: list(d["split"]) for pair, d in res["secondary"]["differences"].items()},
        "members": {name: member(res["hypotheses"][name]) for name in confirm.MEMBERS},
    }


def analyses_of(inputs: confirm.Inputs, exclude: set[str], labels: Sequence[str] = SYSTEMS,
                s2_reason: str | None = None) -> dict[str, dict | None]:
    """``view`` of the interim analysis with every task ("all") and without ``exclude`` ("without"; None when no task
    is left). The batch's crashed, unresolved and unscored cells and its coverage are filtered with its rows."""
    def analyse(keep: Callable[[str], bool]) -> dict | None:
        rows = [r for r in inputs.rows if keep(r["task_id"])]
        if not rows:
            return None
        cov = None if inputs.coverage is None else [c for c in inputs.coverage if keep(c["task_id"])]
        return view(confirm.analyse(
            rows, labels=labels, interim=True, coverage=cov, s2_reason=s2_reason,
            crashed={c for c in inputs.crashed if keep(c[1])},
            unresolved={c for c in inputs.unresolved if keep(c[1])},
            unscored={c for c in inputs.unscored if keep(c[1])},
            not_scored={c for c in inputs.not_scored if keep(c[1])}))
    return {"all": analyse(lambda t: True), "without": analyse(lambda t: t not in exclude)}


def analyses(batch: str | Path, exclude: set[str], labels: Sequence[str] = SYSTEMS) -> dict[str, dict | None]:
    """``analyses_of`` on the batch's run 0, read as ``confirm --interim`` reads it."""
    inputs = confirm.read_batch(batch, labels, interim=True)
    reason = confirm.s2_not_from_these_rows(batch, inputs.coverage,
                                            fulldata.scored_on_full_data(batch, inputs.score_rows))
    return analyses_of(inputs, exclude, labels, reason)


def _median(xs: Sequence[float]) -> float | None:
    return statistics.median(xs) if xs else None


def profile(rows: Iterable[Mapping]) -> dict:
    """Counts over runs: by status; demo rows equal; every hidden patient passed; wrong with both (wrong on the full
    data only); wrong with the rows of one alternative of a must-ask decision; wrong and right under S1; and the
    medians of the row Jaccard and the label agreement on the full data (None on a folder without them)."""
    rows = list(rows)
    wrong = [r for r in rows if not r.get("correct")]
    jac = [r["full_jaccard_keys"] for r in rows if r.get("full_jaccard_keys") is not None]
    agree = [r["full_label_agreement"] for r in rows if r.get("full_label_agreement") is not None]
    return {
        "runs": len(rows),
        "correct": len(rows) - len(wrong),
        "runs_but_wrong": sum(1 for r in wrong if r.get("status") == "runs_but_wrong"),
        "failed": sum(1 for r in wrong if r.get("status") == "failed"),
        "demo_equal": sum(1 for r in rows if r.get("demo_equal")),
        "hidden_pass": sum(1 for r in rows if r.get("hidden_pass")),
        "full_data_only": sum(1 for r in wrong if r.get("demo_equal") and r.get("hidden_pass")),
        "alternative": sum(1 for r in wrong if r.get("full_equal_alternatives")),
        "right_under_s1": sum(1 for r in wrong if r.get("full_equal_s1")),
        "jaccard_median": _median(jac),
        "label_agreement_median": _median(agree),
    }


def tokens(rows: Iterable[Mapping], exclude: set[str], labels: Sequence[str] = SYSTEMS) -> dict:
    """Median ``tokens_spent`` of a run per system on the excluded tasks and on the others, without system failures
    (as H3 counts tokens, ``confirm.run_from_row``)."""
    runs = [confirm.run_from_row(r) for r in rows]
    out = {}
    for lab in labels:
        usable = [r for r in runs if r.label == lab and not r.system_failure and r.tokens is not None]
        out[lab] = {"unsolved": _median([r.tokens for r in usable if r.task_id in exclude]),
                    "other": _median([r.tokens for r in usable if r.task_id not in exclude])}
    return out


def _unique(folders: Iterable[str | Path], seen: set[Path]) -> list[Path]:
    out = []
    for f in map(Path, folders):
        if f.resolve() not in seen:
            seen.add(f.resolve())
            out.append(f)
    return out


def run(batch: str | Path, versions: Sequence[str | Path] = (), also: Sequence[str | Path] = (), *,
        demo_preview: bool = False) -> tuple[dict, str | None]:
    """The result (aggregates only) and BATCH's stamp (``fulldata.check``; None when it is scored on the full data).

    Raises ``fulldata.DemoPreviewRefused`` for a held-out folder not scored on the full data without
    ``demo_preview``, and ``ValueError`` for a folder without score rows or with other tasks than BATCH."""
    batch = Path(batch)
    seen: set[Path] = set()
    version_folders = _unique([batch, *versions], seen)
    also_folders = _unique(also, seen)
    rows = {f: load_rows(f) for f in version_folders + also_folders}
    for f, rs in rows.items():
        if not rs:
            raise ValueError(f"{f}: no score rows")
    heldout = any(is_heldout(rs, f) for f, rs in rows.items())
    stamps = {f: fulldata.check(f, rs, heldout=heldout, demo_preview=demo_preview) for f, rs in rows.items()}
    tasks = {r["task_id"] for r in rows[batch]}
    for f, rs in rows.items():
        theirs = {r["task_id"] for r in rs}
        if theirs != tasks:
            raise ValueError(f"{f} holds {len(theirs - tasks)} tasks that {batch.name} does not hold and lacks "
                             f"{len(tasks - theirs)} of its {len(tasks)}: every folder must hold the batch's tasks")
    unsolved = never_right(rows.values())
    systems = {f: confirm.read_score_rows(f, SYSTEMS, interim=True) for f in version_folders}
    every = [r for f in version_folders for r in systems[f]]
    on_unsolved = [r for r in every if r["task_id"] in unsolved]
    res = {
        "post_hoc": POST_HOC,
        "batch": batch.name,
        "heldout": heldout,
        "versions": [f.name for f in version_folders],
        "also": [f.name for f in also_folders],
        "n_tasks": len(tasks),
        "n_unsolved": len(unsolved),
        "views": analyses(batch, unsolved),
        "profile": {
            "batch": profile(r for r in systems[batch] if r["task_id"] in unsolved),
            "versions": {**{lab: profile(r for r in on_unsolved if r["label"] == lab) for lab in SYSTEMS},
                         "all": profile(on_unsolved)},
            "versions_wrong_other": profile(r for r in every if r["task_id"] not in unsolved and not r.get("correct")),
        },
        "tokens": tokens(systems[batch], unsolved),
        "previews": {f.name: s for f, s in stamps.items() if s and f != batch},
    }
    return res, stamps[batch]


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------

def _pct(x: float | None) -> str:
    return "-" if x is None else f"{100 * x:.0f}%"


def _accuracy_cell(a: Mapping) -> str:
    return f"{a['correct']}/{a['n_tasks']} = {_pct(a['share'])} ({_pct(a['low'])}-{_pct(a['high'])})"


def _member_cell(m: Mapping) -> str:
    if not m["computed"]:
        return f"not computed ({m.get('reason')})"
    est = f"ratio {m['ratio']:.2f}" if m.get("ratio") is not None else f"{100 * m['estimate']:+.1f} points"
    if "splits" in m:
        split = ", ".join(f"{lab} {a}-{b}" for lab, (a, b) in m["splits"].items())
    else:
        split = "-".join(map(str, m["split"])) if m.get("split") is not None else "-"
    return f"{m['verdict']}; k = {m['k']}; {est}; split {split}; p = {m['p']:.4f}"


def _tok(x: float | None) -> str:
    return "-" if x is None else f"{x / 1e3:.0f}k"


def _num_cell(x: float | None, digits: int) -> str:
    return "-" if x is None else f"{x:.{digits}f}"


PROFILE_COLUMNS = (("runs", "runs"), ("runs_but_wrong", "ran, wrong"), ("failed", "failed"),
                   ("demo_equal", "demo rows equal"), ("hidden_pass", "every hidden patient passed"),
                   ("full_data_only", "wrong on the full data only"),
                   ("alternative", "wrong: rows of one must-ask alternative"), ("right_under_s1", "wrong: right under S1"))


def markdown(res: Mapping) -> str:
    u, n = res["n_unsolved"], res["n_tasks"]
    a, w = res["views"]["all"], res["views"]["without"]
    folders = len(res["versions"]) + len(res["also"])
    lines = [f"# {res['batch']}: the tasks that no arm got right, kept and left out", "", POST_HOC, "",
             f"Tasks: {n}. No row of the {folders} folders read got right: {u} (every label counts; versions: "
             f"{', '.join(res['versions'])}" + (f"; also: {', '.join(res['also'])}" if res["also"] else "") + "). "
             f"Run 0 of {res['batch']} is analysed as `confirm --interim` analyses it, with every task and without "
             f"those {u}. No task is named here."]
    if res["previews"]:
        lines += ["", "Folders read that are previews: " + "; ".join(
            f"{name}: {stamp.splitlines()[0]}" for name, stamp in res["previews"].items())]
    heads = [f"all {n} tasks", f"without the {u}"]
    views = [a, w]
    lines += ["", "## Correct runs (run 0; 95% interval)", "", "| | " + " | ".join(SYSTEMS) + " |",
              "|---|" + "---|" * len(SYSTEMS)]
    for head, v in zip(heads, views):
        cells = [_accuracy_cell(v["accuracy"][lab]) if v else "-" for lab in SYSTEMS]
        lines.append(f"| {head} | " + " | ".join(cells) + " |")
    lines += ["", "A task that every system got wrong drops out of every paired comparison of correctness (plan §5), "
              "so the splits below cannot move; only the shares above grow.", "",
              "## Paired comparisons of correctness (tasks where only the first is right - only the second)", "",
              "| | " + " | ".join(heads) + " |", "|---|---|---|"]
    for pair in PAIRS:
        cells = ["-".join(map(str, v["paired"][pair])) if v else "-" for v in views]
        lines.append(f"| {pair} | " + " | ".join(cells) + " |")
    lines += ["", "## The confirmatory family (confirm --interim)", "",
              "Recall (H2) and tokens (H3) are not correctness: the tasks every system got wrong still count there.",
              "", "| | " + " | ".join(heads) + " |", "|---|---|---|"]
    for name in confirm.MEMBERS:
        cells = [_member_cell(v["members"][name]) if v else "-" for v in views]
        lines.append(f"| {name} | " + " | ".join(cells) + " |")
    if a and w:
        lines += ["", f"Underspecified tasks (H2): {a['n_underspecified']} of {a['n_tasks']}, and "
                      f"{w['n_underspecified']} of {w['n_tasks']} without the {u}."]
    p = res["profile"]
    rows = [(f"{res['batch']}, the {u} tasks", p["batch"])]
    rows += [(f"every version, the {u} tasks, {lab}", p["versions"][lab]) for lab in SYSTEMS]
    rows += [(f"every version, the {u} tasks", p["versions"]["all"]),
             (f"every version, the wrong runs on the other {n - u} tasks", p["versions_wrong_other"])]
    lines += ["", f"## The runs on the {u} tasks, beside the wrong runs on the other tasks", "",
              "Every version: the single, fixed and adaptive runs of the version folders. Wrong on the full data "
              "only: demo rows equal and every hidden patient passed. Must-ask alternative: the run's rows equal "
              "those of `alternatives/<K>.yaml` for a must-ask decision K, that decision taken the other way.", "",
              "| | " + " | ".join(h for _, h in PROFILE_COLUMNS) + " | median row Jaccard | median label agreement |",
              "|---|" + "---|" * (len(PROFILE_COLUMNS) + 2)]
    for head, pr in rows:
        lines.append(f"| {head} | " + " | ".join(str(pr[k]) for k, _ in PROFILE_COLUMNS)
                     + f" | {_num_cell(pr['jaccard_median'], 3)} | {_num_cell(pr['label_agreement_median'], 4)} |")
    t = res["tokens"]
    lines += ["", f"## Tokens of a run in {res['batch']} (median, tokens_spent, without system failures)", "",
              "| | " + " | ".join(SYSTEMS) + " |", "|---|" + "---|" * len(SYSTEMS),
              f"| the {u} tasks | " + " | ".join(_tok(t[lab]["unsolved"]) for lab in SYSTEMS) + " |",
              f"| the other {n - u} | " + " | ".join(_tok(t[lab]["other"]) for lab in SYSTEMS) + " |", ""]
    return "\n".join(lines)


def summary_lines(res: Mapping) -> list[str]:
    """Counts and aggregate results only: what stdout shows."""
    u, n = res["n_unsolved"], res["n_tasks"]
    a, w = res["views"]["all"], res["views"]["without"]
    lines = [f"{res['batch']}: {n} tasks; no row of {len(res['versions']) + len(res['also'])} folders got right: {u} "
             "(post hoc; the primary results keep every task)"]
    if a and w:
        lines.append("correct, all | without: " + "; ".join(
            f"{lab} {a['accuracy'][lab]['correct']}/{a['n_tasks']} | {w['accuracy'][lab]['correct']}/{w['n_tasks']}"
            for lab in SYSTEMS))
        for name in confirm.MEMBERS:
            lines.append(f"{name}: {_member_cell(a['members'][name])} | {_member_cell(w['members'][name])}")
    return lines


def write(res: Mapping, stamp: str | None, folder: str | Path) -> tuple[Path, Path]:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    md, js = folder / f"{STEM}.md", folder / f"{STEM}.json"
    md.write_text(stamped(markdown(res), stamp))
    js.write_text(json.dumps(stamped_json(dict(res), stamp), indent=1) + "\n")
    return md, js


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m clinforma.eval.unsolved", description=__doc__.split("\n\n")[0])
    ap.add_argument("batch", help="the batch analysed, e.g. results/eval/heldout-rev6a-full")
    ap.add_argument("--versions", nargs="+", default=[], metavar="DIR",
                    help="the systems' version folders: their rows count for 'got right' and their single, fixed and "
                         "adaptive runs are profiled (the batch is one of them)")
    ap.add_argument("--also", nargs="+", default=[], metavar="DIR",
                    help="more folders, e.g. ablation arms: their rows count for 'got right' only")
    ap.add_argument("--out", metavar="DIR", help="write the files here instead of into the batch folder")
    ap.add_argument("--demo-preview", action="store_true",
                    help="let a held-out folder that is not scored on the full data through, stamped as a preview")
    args = ap.parse_args(argv)
    try:
        res, stamp = run(args.batch, args.versions, args.also, demo_preview=args.demo_preview)
    except fulldata.DemoPreviewRefused as e:
        print(f"refused: {e}", file=sys.stderr)
        return 3
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    md, js = write(res, stamp, args.out or args.batch)
    if stamp:
        print(stamp.splitlines()[0])
    print("\n".join(summary_lines(res)))
    print(f"wrote {md} and {js}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
