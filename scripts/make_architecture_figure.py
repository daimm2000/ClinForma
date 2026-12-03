"""Draw the ClinForma architecture diagram (adaptive system) for the slides and the report.

    python scripts/make_architecture_figure.py        # writes docs/figures/architecture.png and .pdf

Boxes: LLM agents (blue), deterministic code (gray), tools and data (green). Arrows: the adaptive flow.
"""

from __future__ import annotations

from pathlib import Path as FsPath

import matplotlib

matplotlib.rcParams["pdf.fonttype"] = 42  # embed TrueType fonts in the PDF

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402
from matplotlib.path import Path as Path  # noqa: E402

ROOT = FsPath(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "figures" / "architecture.png"

INK, INK2 = "#191919", "#666666"
KIND = {  # fill, edge
    "agent": ("#cce3fd", "#257de0"),
    "code": ("#efefef", "#8a8a8a"),
    "tool": ("#d5f3ea", "#00a888"),
    "person": ("#ffffff", "#191919"),
}

plt.rcParams.update({"font.family": "sans-serif",
                     "font.sans-serif": ["Helvetica Neue", "Helvetica", "Arial", "DejaVu Sans"]})


def box(ax, x, y, w, h, title, sub="", kind="agent", fs=11):
    fill, edge = KIND[kind]
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.12", facecolor=fill,
                                edgecolor=edge, linewidth=1.4))
    ty = y + h - 0.27 if sub else y + h / 2
    ax.text(x + w / 2, ty, title, ha="center", va="center", fontsize=fs, color=INK, fontweight="bold")
    if sub:
        ax.text(x + w / 2, ty - 0.25, sub, ha="center", va="top", fontsize=fs - 1.2, color=INK2, linespacing=1.25)
    return (x, y, w, h)


def anchor(b, side, f=0.5):
    x, y, w, h = b
    return {"l": (x, y + h * f), "r": (x + w, y + h * f), "t": (x + w * f, y + h), "b": (x + w * f, y)}[side]


def arrow(ax, p, q, label="", color=INK2, rad=0.0, lpos=0.5, loff=(0, 0.14), ls="-", fs=9.8, both=False,
          path=None):
    kw = dict(arrowstyle="<|-|>" if both else "-|>", mutation_scale=12, color=color, linewidth=1.3, linestyle=ls,
              shrinkA=2, shrinkB=2)
    if path is not None:
        ax.add_patch(FancyArrowPatch(path=Path(path, [Path.MOVETO] + [Path.LINETO] * (len(path) - 1)), **kw))
    else:
        ax.add_patch(FancyArrowPatch(p, q, connectionstyle=f"arc3,rad={rad}", **kw))
    if label:
        mx, my = p[0] + (q[0] - p[0]) * lpos + loff[0], p[1] + (q[1] - p[1]) * lpos + loff[1]
        ax.text(mx, my, label, ha="center", va="center", fontsize=fs, color=color, linespacing=1.2,
                bbox=dict(facecolor="white", edgecolor="none", pad=1.2))


def main() -> FsPath:
    fig, ax = plt.subplots(figsize=(13.33, 7.5))
    ax.set_xlim(0, 16)
    ax.set_ylim(0, 9)
    ax.axis("off")
    red = "#c0392b"

    # Row A: request -> triage -> proposers -> spec <-> ask_user <-> user
    req = box(ax, 0.2, 6.85, 2.1, 1.55, "Request", "plain language, e.g.\n30-day readmission\nin heart failure",
              "person", fs=10.5)
    tri = box(ax, 2.75, 7.1, 2.0, 1.25, "Triage", "open decisions;\nspecialists to call")
    pla = box(ax, 5.3, 7.65, 2.5, 0.85, "Planner", "cohort, timing, outcome", fs=10.5)
    spc = box(ax, 5.3, 6.25, 2.5, 1.2, "Specialists", "only those needed:\ncodes and criteria", fs=10.5)
    spec = box(ax, 8.8, 6.5, 2.35, 1.9, "Task spec", "one field per\ndecision point, with\nwho decided; code\nowns all writes",
               "code")
    qd = box(ax, 12.15, 6.95, 2.0, 1.45, "ask_user", "two options and a\npatient whose label\ndiffers (cap 4)",
             "code", fs=10.5)
    usr = box(ax, 14.6, 7.1, 1.25, 1.15, "User", "simulated in\nevaluation", "person", fs=10.5)
    arrow(ax, anchor(req, "r"), anchor(tri, "l"))
    arrow(ax, anchor(tri, "r", 0.7), anchor(pla, "l"), rad=-0.15)
    arrow(ax, anchor(tri, "r", 0.3), anchor(spc, "l", 0.7), rad=0.15)
    arrow(ax, anchor(pla, "r"), anchor(spec, "l", 0.8), "propose", lpos=0.5, loff=(0, 0.2))
    arrow(ax, anchor(spc, "r"), anchor(spec, "l", 0.3), "propose", lpos=0.5, loff=(0, -0.2))
    arrow(ax, anchor(spec, "r", 0.62), anchor(qd, "l"), "questions", both=True, loff=(0, 0.24))
    arrow(ax, anchor(qd, "r"), anchor(usr, "l"), both=True)

    # Row B: implementer and auditor build from the spec, in parallel; the audit run compares
    imp = box(ax, 5.3, 3.75, 2.5, 1.45, "Implementer", "spec -> ACES config;\nmust run on the\ndemo data")
    run = box(ax, 8.8, 3.95, 2.35, 1.25, "Audit run", "config on every patient;\ncompare rows", "code", fs=10.5)
    aud = box(ax, 12.2, 3.75, 2.9, 1.55, "Auditor", "boundary patients with\nexpected labels; never\nsees the config")
    arrow(ax, anchor(spec, "b", 0.25), anchor(imp, "t", 0.75), "spec", rad=0.1, lpos=0.5, loff=(-0.2, 0.1))
    arrow(ax, anchor(spec, "b", 0.8), anchor(aud, "t", 0.35), "spec", rad=-0.12, lpos=0.5, loff=(0.25, 0.1))
    arrow(ax, anchor(imp, "r", 0.6), anchor(run, "l", 0.5), "config", loff=(0, 0.3))
    arrow(ax, anchor(aud, "l", 0.45), anchor(run, "r", 0.5), "patients", loff=(0, 0.3))

    # Row C: failure review and the repair routes code picks from its label
    rev = box(ax, 8.8, 1.4, 2.35, 1.45, "Failure review", "config bug |\nspec ambiguity |\nexpectation error",
              fs=10.5)
    arrow(ax, anchor(run, "b"), anchor(rev, "t"), "failures", loff=(0.45, 0))
    arrow(ax, anchor(rev, "l", 0.75), anchor(imp, "b", 0.6), "config bug", color=red, rad=-0.2, lpos=0.5,
          loff=(-0.35, -0.12))
    route = [anchor(rev, "l", 0.25), (4.6, anchor(rev, "l", 0.25)[1]), (4.6, 6.75), (5.3, 6.75)]
    arrow(ax, route[0], route[-1], color=red, path=route)
    ax.text(4.8, 3.05, "spec ambiguity:\nthe field's owner\nrevises it (may\nask the user)", fontsize=9.8,
            color=red, va="center", ha="left", linespacing=1.2)
    arrow(ax, anchor(rev, "r", 0.6), anchor(aud, "b", 0.3), "expectation error:\nauditor fixes it\n(once per patient)",
          color=red, rad=0.25, lpos=0.55, loff=(0.95, -0.2))
    ax.text(9.95, 1.2, "After each repair every audit patient runs again. Stop when all pass, after 3 repair\n"
            "rounds, or at the token cap; the best config so far is the result.", fontsize=9.8, color=INK2,
            ha="center", va="top", linespacing=1.3)

    # Tools, legend, principle
    box(ax, 0.2, 0.2, 4.2, 1.5, "MCP tools", "lookup_codes · run_aces · build_timeline\nover the MIMIC-IV demo (MEDS)\n"
        "and synthetic timelines", "tool", fs=10.5)
    ly = 5.9
    for i, (k, name) in enumerate([("agent", "LLM agent"), ("code", "deterministic code"), ("tool", "tools and data")]):
        fill, edge = KIND[k]
        ax.add_patch(FancyBboxPatch((0.3, ly - i * 0.45), 0.35, 0.28, boxstyle="round,pad=0.01,rounding_size=0.06",
                                    facecolor=fill, edgecolor=edge, linewidth=1.2))
        ax.text(0.8, ly - i * 0.45 + 0.14, name, va="center", fontsize=10.5, color=INK)
    ax.add_patch(FancyArrowPatch((0.3, ly - 1.2), (0.65, ly - 1.2), arrowstyle="-|>", mutation_scale=12, color=red,
                                 linewidth=1.3))
    ax.text(0.8, ly - 1.2, "repair route (code picks it)", va="center", fontsize=10.5, color=INK)
    ax.text(0.3, 3.75, "LLM agents propose;\ncode decides routing,\nbudgets, pass/fail\nand retries.", fontsize=11,
            color=INK2, va="top", linespacing=1.3)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT, dpi=200, bbox_inches="tight", facecolor="white")
    fig.savefig(OUT.with_suffix(".pdf"), bbox_inches="tight", facecolor="white")  # the report
    plt.close(fig)
    return OUT


if __name__ == "__main__":
    print(main())
