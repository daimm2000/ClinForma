"""Result figures (M10), written next to table.md by the same command (``evaluate.py`` / ``--table``).

Static PNGs for the slides and the report; the table (table.md) is their table view. Each system keeps one
colour in every figure (fixed order, never by rank), and every mark is also named by its axis label, so
colour never carries identity alone.

``write_figures`` calls ``fulldata.check`` on the folder first (analysis plan §3): a folder that is not scored on the
full data is a demo preview, and every figure of a preview carries ``fulldata.PREVIEW_STAMP`` above everything else
in it, inside the saved image. A held-out folder that is not scored on the full data is refused unless the caller
passes ``demo_preview=True`` (``report.write_report`` passes its own flag).
"""

from __future__ import annotations

import math
import textwrap
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from clinforma.eval.fulldata import check  # noqa: E402

SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
FIXED_SLOT = {"single": 0, "fixed": 1, "adaptive": 2}
STATUS = [("correct", "Correct", "#0aac23", "#ffffff"), ("runs_but_wrong", "Runs but wrong", "#fbb315", "#0b0b0b"),
          ("failed", "Failed", "#dc3c3d", "#ffffff")]
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
PRETTY = {"single": "Single agent", "fixed": "Fixed workflow", "adaptive": "Adaptive (ClinForma)",
          "single-aligned": "Single agent, aligned"}
STAMP_INK = "#dc3c3d"

plt.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": ["Helvetica Neue", "Helvetica", "Arial", "DejaVu Sans"],
    "font.size": 10, "text.color": INK, "axes.labelcolor": INK2, "axes.edgecolor": AXIS,
    "xtick.color": INK2, "ytick.color": INK, "axes.titlesize": 11, "axes.titleweight": "bold",
    "axes.titlecolor": INK, "figure.dpi": 200, "pdf.fonttype": 42, "savefig.bbox": "tight", "axes.spines.top": False,
    "axes.spines.right": False,
})


def colors(labels: list[str]) -> dict[str, str]:
    """Fixed slots for the three systems; other labels (ablations, a second model) take the next free slots."""
    out, free = {}, [i for i in range(len(SERIES)) if i not in FIXED_SLOT.values()]
    for lab in labels:
        out[lab] = SERIES[FIXED_SLOT[lab]] if lab in FIXED_SLOT else SERIES[free.pop(0) if free else 7]
    return out


def pretty(label: str) -> str:
    return PRETTY.get(label, label)


def _clean(ax, xgrid: bool = True) -> None:
    ax.spines["left"].set_visible(False)
    ax.tick_params(axis="y", length=0)
    if xgrid:
        ax.grid(axis="x", color=GRID, linewidth=0.8)
        ax.set_axisbelow(True)


def _stamp(fig, stamp: str | None) -> None:
    """The preview stamp above everything else in the figure; the tight bounding box of ``_save`` keeps it."""
    if stamp:
        fig.text(0.0, 1.0 + 0.04 * 6.4 / fig.get_size_inches()[1], textwrap.fill(stamp, 96), ha="left",
                 va="bottom", fontsize=8.5, fontweight="bold", color=STAMP_INK)


def _save(fig, path: Path) -> None:
    """The PNG (slides, README) and a PDF copy with embedded fonts (the report)."""
    fig.savefig(path)
    fig.savefig(Path(path).with_suffix(".pdf"))


def fig_accuracy(summary: dict, path: Path, title: str = "", stamp: str | None = None) -> Path:
    labels = summary["labels"]
    col = colors(labels)
    fig, ax = plt.subplots(figsize=(6.4, 0.55 * len(labels) + 1.2))
    for i, lab in enumerate(labels):
        s = summary["systems"][lab]
        y = len(labels) - 1 - i
        if s["n_runs"] == 0 or math.isnan(s["accuracy"]):
            continue
        ax.plot([100 * s["ci_low"], 100 * s["ci_high"]], [y, y], color=col[lab], linewidth=2, solid_capstyle="round")
        ax.scatter([100 * s["accuracy"]], [y], s=64, color=col[lab], edgecolor="white", linewidth=2, zorder=3)
        ax.annotate(f"{s['correct']}/{s['n_runs']} = {100 * s['accuracy']:.0f}%", (100 * s["ci_high"], y),
                    xytext=(8, 0), textcoords="offset points", va="center", color=INK, fontsize=9)
    ax.set_yticks(range(len(labels)), [pretty(lab) for lab in reversed(labels)])
    ax.set_xlim(0, 115)
    ax.set_xticks(range(0, 101, 20), [f"{x}%" for x in range(0, 101, 20)])
    ax.set_ylim(-0.6, len(labels) - 0.4)
    ax.set_xlabel("Whole-task correctness (dot) with 95% Wilson interval")
    ax.set_title(title or "Whole-task correctness", loc="left")
    _clean(ax)
    _stamp(fig, stamp)
    _save(fig, path)
    plt.close(fig)
    return path


def fig_outcomes(summary: dict, path: Path, title: str = "", stamp: str | None = None) -> Path:
    labels = summary["labels"]
    fig, ax = plt.subplots(figsize=(6.4, 0.55 * len(labels) + 1.4))
    for i, lab in enumerate(labels):
        s = summary["systems"][lab]
        y = len(labels) - 1 - i
        shares = {"correct": s["accuracy"], "runs_but_wrong": s["runs_but_wrong"], "failed": s["failed"]}
        left = 0.0
        for key, _name, color, ink in STATUS:
            w = 100 * (shares[key] or 0.0)
            if w <= 0:
                continue
            ax.barh(y, w - 0.4, left=left + 0.2, height=0.5, color=color, linewidth=0)
            if w >= 9:
                ax.text(left + 1.5, y, f"{w:.0f}%", va="center", ha="left", color=ink, fontsize=9,
                        fontweight="bold")
            left += w
    ax.set_yticks(range(len(labels)), [pretty(lab) for lab in reversed(labels)])
    ax.set_xlim(0, 100)
    ax.set_xticks(range(0, 101, 20), [f"{x}%" for x in range(0, 101, 20)])
    ax.set_ylim(-0.6, len(labels) - 0.4)
    ax.set_xlabel("Share of runs")
    handles = [plt.Rectangle((0, 0), 1, 1, color=c) for _, _, c, _ in STATUS]
    ax.legend(handles, [n for _, n, _, _ in STATUS], loc="upper center", bbox_to_anchor=(0.5, -0.24), ncol=3,
              frameon=False, labelcolor=INK2)
    ax.set_title(title or "Outcome of each run", loc="left")
    _clean(ax, xgrid=False)
    _stamp(fig, stamp)
    _save(fig, path)
    plt.close(fig)
    return path


def fig_questions_cost(summary: dict, path: Path, title: str = "", stamp: str | None = None) -> Path:
    labels = summary["labels"]
    col = colors(labels)
    fig, axes = plt.subplots(1, 3, figsize=(9.6, 0.5 * len(labels) + 1.5), sharey=True)
    # plan §14 names key-matched recall "must-ask answers received (key-matched)"; the panel title is the short form
    panels = [("recall", "Answers received (key-matched)", True), ("precision", "Clarification precision", True),
              ("tokens", "Tokens per run (median, IQR)", False)]
    for ax, (key, name, pct) in zip(axes, panels):
        for i, lab in enumerate(labels):
            s = summary["systems"][lab]
            y = len(labels) - 1 - i
            if key == "tokens":
                lo, mid, hi = s["tokens_q1"] / 1000, s["tokens_median"] / 1000, s["tokens_q3"] / 1000
                if math.isnan(mid):
                    continue
                ax.plot([lo, hi], [y, y], color=col[lab], linewidth=2, solid_capstyle="round")
                ax.scatter([mid], [y], s=56, color=col[lab], edgecolor="white", linewidth=2, zorder=3)
                ax.annotate(f"{mid:.0f}k", (hi, y), xytext=(6, 0), textcoords="offset points", va="center",
                            fontsize=9, color=INK)
            else:
                v = s[key]
                if v is None or math.isnan(v):
                    ax.annotate("–", (2, y), va="center", color=INK2)
                    continue
                ax.scatter([100 * v], [y], s=56, color=col[lab], edgecolor="white", linewidth=2, zorder=3)
                ax.annotate(f"{100 * v:.0f}%", (100 * v, y), xytext=(7, 0), textcoords="offset points",
                            va="center", fontsize=9, color=INK)
        if pct:
            ax.set_xlim(0, 118)
            ax.set_xticks(range(0, 101, 50), [f"{x}%" for x in range(0, 101, 50)])
        else:
            ax.set_xlim(left=0)
            ax.margins(x=0.25)
            ax.set_xlabel("thousand tokens")
        ax.set_title(name, loc="left", fontsize=10)
        ax.set_ylim(-0.6, len(labels) - 0.4)
        _clean(ax)
    axes[0].set_yticks(range(len(labels)), [pretty(lab) for lab in reversed(labels)])
    if title:
        fig.suptitle(title, x=0.01, ha="left", fontweight="bold")
    fig.tight_layout()
    _stamp(fig, stamp)
    _save(fig, path)
    plt.close(fig)
    return path


def write_figures(eval_dir: str | Path, summary: dict, title: str = "", demo_preview: bool = False) -> list[Path]:
    """The three figures of the table, next to it; a preview's carry the stamp (module docstring)."""
    d = Path(eval_dir)
    stamp = check(d, demo_preview=demo_preview)
    if not summary.get("labels"):
        return []
    return [fig_accuracy(summary, d / "fig_correctness.png", title and f"{title}: whole-task correctness", stamp),
            fig_outcomes(summary, d / "fig_outcomes.png", title and f"{title}: outcome of each run", stamp),
            fig_questions_cost(summary, d / "fig_questions_cost.png", title, stamp)]
