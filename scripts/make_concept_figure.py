"""Draw the problem figure for the slides: two patients whose label depends on an unstated decision.

    python scripts/make_concept_figure.py        # writes docs/figures/day30_patients.png and .pdf

Patient A is readmitted exactly 30 days after discharge (does day 30 count?); patient B dies at home on day 10
(negative, or left out?). Both definitions in each pair are reasonable; the request does not say which.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.rcParams["pdf.fonttype"] = 42  # embed TrueType fonts in the PDF

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyBboxPatch  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "figures" / "day30_patients.png"

INK, INK2, GRID = "#191919", "#666666", "#d9d9d9"
WINDOW = "#e8f1fc"     # light tint of the adaptive/single blue family for the outcome window
EVENT = "#257de0"

plt.rcParams.update({"font.family": "sans-serif",
                     "font.sans-serif": ["Helvetica Neue", "Helvetica", "Arial", "DejaVu Sans"]})

PATIENTS = [
    {"name": "Patient A", "events": [(0, "discharged"), (30, "readmitted\nexactly day 30")],
     "question": "Does a readmission on exactly day 30 count?",
     "labels": [("day 30 counts", "positive"), ("only before day 30", "negative")]},
    {"name": "Patient B", "events": [(0, "discharged"), (10, "dies at home\nday 10")],
     "question": "Death before day 30, no readmission:",
     "labels": [("keep as negative", "negative"), ("leave the sample out", "left out")]},
]


def main() -> Path:
    fig, ax = plt.subplots(figsize=(11, 4.4))
    ax.set_xlim(-16, 70)
    ax.set_ylim(-0.75, 4.6)
    ax.axis("off")
    ax.text(-16, 4.5, "Predict 30-day readmission among adults with heart failure", fontsize=12.5, color=INK,
            fontweight="bold", va="top")
    ax.add_patch(FancyBboxPatch((-16, 3.62), 2.2, 0.26, boxstyle="round,pad=0,rounding_size=0.05",
                                facecolor=WINDOW, edgecolor="none"))
    ax.text(-13.2, 3.75, "the 30-day outcome window after discharge", fontsize=8.5, color=INK2, va="center")
    rows = [2.35, 0.45]
    for p, y in zip(PATIENTS, rows):
        ax.add_patch(FancyBboxPatch((0, y - 0.3), 30, 0.6, boxstyle="round,pad=0,rounding_size=0.08",
                                    facecolor=WINDOW, edgecolor="none"))
        ax.plot([-3, 34], [y, y], color=INK2, linewidth=1.3, solid_capstyle="round")
        for d in (0, 10, 20, 30):
            ax.plot([d, d], [y - 0.36, y - 0.3], color=GRID, linewidth=1)
            ax.text(d, y - 0.48, f"day {d}", ha="center", va="top", fontsize=8.5, color=INK2)
        ax.text(-15.5, y, p["name"], ha="left", va="center", fontsize=10.5, color=INK, fontweight="bold")
        for d, label in p["events"]:
            ax.plot([d], [y], marker="o", markersize=9, color=EVENT, markeredgecolor="white", markeredgewidth=2,
                    zorder=3)
            ax.text(d, y + 0.42, label, ha="center", va="bottom", fontsize=9, color=INK, linespacing=1.15)
        # the decision and the label under each definition
        ax.text(39, y + 0.62, p["question"], fontsize=10, color=INK, va="center")
        for i, (definition, outcome) in enumerate(p["labels"]):
            yy = y + 0.12 - i * 0.48
            ax.text(40, yy, f"if {definition}", fontsize=9.5, color=INK2, va="center")
            ax.annotate("", xy=(59.2, yy), xytext=(56.6, yy),
                        arrowprops=dict(arrowstyle="-|>", color=INK2, linewidth=1.1, mutation_scale=9))
            ax.text(60, yy, outcome, fontsize=10, color=INK, va="center", fontweight="bold")
    ax.text(-16, -0.7, "Both definitions are reasonable and the request does not choose. A system that guesses "
            "gets these patients wrong whenever it guesses differently from the user.", fontsize=9, color=INK2,
            va="bottom")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT, dpi=200, bbox_inches="tight", facecolor="white")
    fig.savefig(OUT.with_suffix(".pdf"), bbox_inches="tight", facecolor="white")  # the report
    plt.close(fig)
    return OUT


if __name__ == "__main__":
    print(main())
