"""Draw the report's two data and concept figures at the ACM sigconf sizes, so the PDFs go in at 100%.

    python scripts/make_report_figures.py [--out DIR]   # writes patients.pdf and results.pdf (default docs/figures/)

``patients.pdf`` (one column): two patients whose label depends on a decision that a request leaves open.
``results.pdf`` (text width): the held-out results of the clean first run (run 0, the systems as frozen) beside the
final systems (r6, revised after run 0, post hoc), read from the aggregate files of the two batches: tasks solved
and must-ask answers received with their 95% Wilson intervals over tasks, and tokens per run as median and
interquartile range. Each system keeps the colour it has in every other figure; each row is also named, and the
appendix table of the report gives the exact values, so colour never carries identity alone.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyBboxPatch  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
RUN0 = ROOT / "results" / "eval" / "heldout-full" / "confirm_interim.json"
FINAL = ROOT / "results" / "eval" / "heldout-rev6a-full" / "confirm_interim.json"

COLUMN, TEXT = 241.14749 / 72.27, 506.295 / 72.27  # acmart sigconf \columnwidth and \textwidth, in inches
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
WINDOW = "#e8f1fc"
SYSTEMS = [("single", "Single agent", "#257de0"), ("fixed", "Fixed workflow", "#f47230"),
           ("adaptive", "Adaptive graph", "#00b894")]

# applied per figure (rc_context), so importing this module changes no global matplotlib state; the standard bounding
# box keeps each PDF at its exact size even when another module has set "tight"
STYLE = {
    "font.family": "sans-serif", "font.sans-serif": ["Helvetica Neue", "Helvetica", "Arial", "DejaVu Sans"],
    "font.size": 7, "text.color": INK, "axes.edgecolor": AXIS, "axes.labelcolor": INK2, "xtick.color": INK2,
    "ytick.color": INK, "xtick.labelsize": 6.5, "ytick.labelsize": 7, "pdf.fonttype": 42, "savefig.bbox": "standard",
    "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False,
}


def tint(hex_color: str, share: float = 0.5) -> str:
    """The colour mixed with white: ``share`` of white."""
    rgb = [int(hex_color[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(c + (255 - c) * share):02x}" for c in rgb)


def load(path: Path) -> dict:
    """Per system: tasks solved, must-ask answers received (both with their Wilson interval) and tokens per run."""
    sec = json.loads(Path(path).read_text())["secondary"]
    out = {}
    for key, _, _ in SYSTEMS:
        acc, rec, tok = sec["accuracy"][key], sec["recall"]["systems"][key], sec["tokens"]["systems"][key]
        out[key] = {"solved": (100 * acc["mean"], 100 * acc["low"], 100 * acc["high"]),
                    "received": (100 * rec["mean"], 100 * rec["low"], 100 * rec["high"]),
                    "tokens": (tok["median"] / 1000, tok["q1"] / 1000, tok["q3"] / 1000),
                    "correct": acc["correct"], "n_tasks": acc["n_tasks"]}
    return out


def _results(run0: dict, final: dict, path: Path) -> Path:
    """Three panels side by side; per system, run 0 above (open circle) and the final systems below (filled),
    named once beside the first row of the first panel."""
    fig = plt.figure(figsize=(TEXT, 1.06))
    left, gap, width, bottom, height = 0.115, 0.045, 0.262, 0.19, 0.64
    panels = [("solved", "Tasks solved (%)", (0, 100), [0, 25, 50, 75, 100]),
              ("received", "Must-ask answers received (%)", (0, 100), [0, 25, 50, 75, 100]),
              ("tokens", "Tokens per run (thousands)", (0, 320), [0, 100, 200, 300])]
    for j, (key, title, xlim, ticks) in enumerate(panels):
        ax = fig.add_axes([left + j * (width + gap), bottom, width, height])
        for i, (sys_key, _, color) in enumerate(SYSTEMS):
            y = len(SYSTEMS) - 1 - i
            for data, dy, face, line in ((run0, 0.19, "white", tint(color)), (final, -0.19, color, color)):
                mid, lo, hi = data[sys_key][key]
                ax.plot([lo, hi], [y + dy, y + dy], color=line, linewidth=1.5, solid_capstyle="round", zorder=2)
                ax.scatter([mid], [y + dy], s=22, facecolor=face, edgecolor=color, linewidth=1.3, zorder=3)
                if j == 0 and i == 0:  # name the two versions once, beside the first row's marks
                    ax.annotate("run 0" if data is run0 else "final", (hi, y + dy), xytext=(4, 0),
                                textcoords="offset points", va="center", fontsize=6.5, color=INK2)
        ax.set_xlim(*xlim)
        ax.set_xticks(ticks)
        ax.set_ylim(-0.62, len(SYSTEMS) - 0.38)
        ax.grid(axis="x", color=GRID, linewidth=0.6)
        ax.set_axisbelow(True)
        ax.spines["bottom"].set_linewidth(0.6)
        ax.tick_params(axis="x", length=2, width=0.6, pad=1.5)
        ax.tick_params(axis="y", length=0, pad=4)
        ax.set_yticks(range(len(SYSTEMS)), [name for _, name, _ in reversed(SYSTEMS)] if j == 0 else [])
        ax.set_title(title, loc="left", fontsize=7, fontweight="bold", color=INK, pad=4)
    fig.savefig(path, facecolor="white")
    plt.close(fig)
    return path


def _patients(path: Path) -> Path:
    """Two patients of a 30-day readmission request; data coordinates are inches, so the layout is exact."""
    w, h = COLUMN, 1.0
    fig = plt.figure(figsize=(w, h))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, w)
    ax.set_ylim(0, h)
    ax.axis("off")
    x0, per_day, right = 0.15, 1.6 / 30, 2.02

    def at(day: float) -> float:
        return x0 + day * per_day

    patients = [("Patient A", 30, "readmitted on day 30", "right", "Does day 30 count?",
                 [("yes", "positive"), ("no", "negative")]),
                ("Patient B", 10, "dies at home on day 10", "left", "Keep deaths before day 30?",
                 [("yes", "negative"), ("no", "excluded")])]
    for k, (name, day, event, align, question, answers) in enumerate(patients):
        top = h - 0.05 - k * 0.5
        line_y = top - 0.24
        ax.text(0, top, name, fontsize=7.5, fontweight="bold", va="top", ha="left")
        ax.add_patch(FancyBboxPatch((at(0), line_y - 0.045), at(30) - at(0), 0.09,
                                    boxstyle="round,pad=0,rounding_size=0.015", facecolor=WINDOW, edgecolor="none"))
        ax.plot([at(0), at(32.5)], [line_y, line_y], color=INK2, linewidth=0.9, solid_capstyle="round")
        for d in (0, 10, 20, 30):
            ax.plot([at(d), at(d)], [line_y - 0.07, line_y - 0.05], color=AXIS, linewidth=0.6)
            ax.text(at(d), line_y - 0.09, "day 0" if d == 0 else str(d), fontsize=6.5, color=INK2, ha="center",
                    va="top")
        for d in (0, day):
            ax.plot([at(d)], [line_y], marker="o", markersize=5, color="#257de0", markeredgecolor="white",
                    markeredgewidth=1.2, zorder=3)
        ax.text(at(day) + (-0.03 if align == "left" else 0.04), line_y + 0.075, event, fontsize=7, color=INK,
                ha=align, va="bottom")
        ax.text(right, top, question, fontsize=7, color=INK, va="top", ha="left")
        for i, (answer, label) in enumerate(answers):
            y = top - 0.2 - i * 0.15
            ax.text(right + 0.06, y, answer, fontsize=7, color=INK2, va="center", ha="left")
            ax.annotate("", xy=(right + 0.5, y), xytext=(right + 0.27, y),
                        arrowprops=dict(arrowstyle="-|>", color=INK2, linewidth=0.7, mutation_scale=5))
            ax.text(right + 0.55, y, label, fontsize=7, color=INK, fontweight="bold", va="center", ha="left")
    fig.savefig(path, facecolor="white")
    plt.close(fig)
    return path


def fig_results(run0: dict, final: dict, path: Path) -> Path:
    with plt.rc_context(STYLE):
        return _results(run0, final, path)


def fig_patients(path: Path) -> Path:
    with plt.rc_context(STYLE):
        return _patients(path)


def table_rows(run0: dict, final: dict) -> str:
    """The rows of the report's table of exact values behind the results figure (LaTeX, booktabs)."""
    out = []
    for title, data in (("Run 0, systems as frozen", run0), ("Final systems (r6), post hoc", final)):
        out.append(rf"\multicolumn{{7}}{{@{{}}l}}{{\emph{{{title}}}}} \\")
        for key, name, _ in SYSTEMS:
            d = data[key]
            (_, slo, shi), (rmid, rlo, rhi), (tmid, tlo, thi) = d["solved"], d["received"], d["tokens"]
            out.append(f"{name.split()[0]} & {d['correct']} & {slo:.0f}--{shi:.0f} & {rmid:.0f} & {rlo:.0f}--{rhi:.0f}"
                       f" & {tmid:.0f} & {tlo:.0f}--{thi:.0f} \\\\")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> list[Path]:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", type=Path, default=ROOT / "docs" / "figures")
    p.add_argument("--run0", type=Path, default=RUN0)
    p.add_argument("--final", type=Path, default=FINAL)
    p.add_argument("--table", action="store_true", help="also print the rows of the table of exact values")
    a = p.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    run0, final = load(a.run0), load(a.final)
    if a.table:
        print(table_rows(run0, final))
    return [fig_patients(a.out / "patients.pdf"), fig_results(run0, final, a.out / "results.pdf")]


if __name__ == "__main__":
    for path in main():
        print(path)
