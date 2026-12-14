"""Draw the report's two data figures at the ACM sigconf sizes, so the PDFs go in at 100%.

    python scripts/make_report_figures.py [--out DIR] [--font-dir DIR] [--table]   # writes results.pdf, errors.pdf

``results.pdf`` (text width): the held-out results of the clean first run (run 0, the systems as frozen) beside the
final systems (r6, revised after run 0, post hoc), read from the aggregate files of the two batches: tasks solved
and must-ask answers received with their 95% Wilson intervals over tasks, and tokens per run as median and
interquartile range. Each row is named and the appendix table of the report gives the exact values, so colour never
carries identity alone; the three system colours pass the colour-vision checks of the data-visualisation guide.
``errors.pdf`` (one column): every held-out run of run 0 and of the final systems as one square per task, grey when
the run was correct and coloured by the cause of its error otherwise, from the batches' ``error_counts.json``.

The figure is set in Linux Biolinum, the paper's sans-serif face, when its OpenType files are found (``--font-dir``,
``CLINFORMA_FONT_DIR``, or a TeX installation's copy of the libertine package); matplotlib gets them converted to
TrueType outlines, so the PDF embeds plain TrueType fonts. Without them the figure falls back to Helvetica. The
report's other figures (the architecture and the two patients) are TikZ sources in the paper's repository.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import tempfile
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402
from matplotlib.patches import FancyBboxPatch  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
RUN0 = ROOT / "results" / "eval" / "heldout-full" / "confirm_interim.json"
FINAL = ROOT / "results" / "eval" / "heldout-rev6a-full" / "confirm_interim.json"
RUN0_ERRORS = RUN0.with_name("error_counts.json")
FINAL_ERRORS = FINAL.with_name("error_counts.json")

COLUMN, TEXT = 241.14749 / 72.27, 506.295 / 72.27  # acmart sigconf \columnwidth and \textwidth, in inches
# the inks, hairlines and band of the paper's TikZ figures (figures/src/style.tex in the paper's repository)
INK, INK2, HAIR, BAND = "#1F2328", "#5B616B", "#D5D9DF", "#F4F6F9"
# ochre, teal and the agents' blue: all checks of the validator pass (lightness, chroma, CVD and normal-vision
# separation of every pair, contrast of at least 3:1 on white)
SYSTEMS = [("single", "Single agent", "#C07A2C"), ("fixed", "Fixed workflow", "#119E86"),
           ("adaptive", "Adaptive graph", "#2F5EA8")]
# the causes of a wrong run (clinforma.eval.errors), in the order of the report's text; their four colours pass the
# validator too (amber below 3:1 contrast, so the legend names every colour); a cause not listed, such as
# answer_not_applied, counts as other
CAUSES = [("missed_question", "missed question", "#C64F3C"), ("settled_wrong", "settled wrongly", "#CF9418"),
          ("asked_unmatched", "unmatched key", "#6F5AB8"), ("full_data_only", "full data only", "#17A07A"),
          ("other", "other", "#9AA1AA")]
CORRECT = "#E1E5EA"

FONT_FILES = ("LinBiolinum_R.otf", "LinBiolinum_RB.otf", "LinBiolinum_RI.otf")
FONT_SEARCH = (  # TeX installations that ship the libertine package's OpenType files
    "~/Library/Caches/TectonicProject.Tectonic/bundles/data/*",
    "~/.cache/Tectonic/bundles/data/*",
    "/usr/local/texlive/*/texmf-dist/fonts/opentype/public/libertine",
    "/Library/TeX/Root/texmf-dist/fonts/opentype/public/libertine",
    "/usr/share/texlive/texmf-dist/fonts/opentype/public/libertine",
    "/usr/share/texmf/fonts/opentype/public/libertine",
)
FALLBACK = ["Helvetica Neue", "Helvetica", "Arial", "DejaVu Sans"]


def tint(hex_color: str, share: float = 0.5) -> str:
    """The colour mixed with white: ``share`` of white."""
    rgb = [int(hex_color[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(c + (255 - c) * share):02x}" for c in rgb)


def find_font_dir(explicit: Path | None = None) -> Path | None:
    """The first folder that holds all three Biolinum files: ``explicit``, then ``CLINFORMA_FONT_DIR``, then the
    usual TeX locations. None when there is none."""
    candidates = [explicit] if explicit else []
    if os.environ.get("CLINFORMA_FONT_DIR"):
        candidates.append(Path(os.environ["CLINFORMA_FONT_DIR"]))
    for pattern in FONT_SEARCH:
        candidates += [Path(p) for p in sorted(glob.glob(os.path.expanduser(pattern)))]
    for folder in candidates:
        if folder and all((folder / name).is_file() for name in FONT_FILES):
            return folder
    return None


def otf_to_ttf(src: Path, dst: Path) -> Path:
    """Convert an OpenType font with CFF outlines to TrueType outlines (the fontTools otf2ttf recipe), so that
    matplotlib embeds it as an ordinary TrueType font."""
    from fontTools.pens.cu2quPen import Cu2QuPen
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    from fontTools.ttLib import TTFont, newTable

    font = TTFont(str(src))
    order = font.getGlyphOrder()
    font["loca"] = newTable("loca")
    font["glyf"] = glyf = newTable("glyf")
    glyf.glyphOrder, glyf.glyphs = order, {}
    glyph_set = font.getGlyphSet()
    for name in order:
        pen = TTGlyphPen(glyph_set)
        glyph_set[name].draw(Cu2QuPen(pen, 1.0, reverse_direction=True))
        glyf[name] = pen.glyph()
    font["head"].glyphDataFormat = 0
    del font["CFF "]
    if "VORG" in font:
        del font["VORG"]
    glyf.compile(font)  # computes each glyph's bounds
    hmtx = font["hmtx"]
    for name, glyph in glyf.glyphs.items():
        if hasattr(glyph, "xMin"):  # left side bearing = the TrueType outline's xMin
            hmtx[name] = (hmtx[name][0], glyph.xMin)
    font["maxp"] = maxp = newTable("maxp")
    maxp.tableVersion = 0x00010000
    maxp.maxZones, maxp.maxTwilightPoints, maxp.maxStorage = 1, 0, 0
    maxp.maxFunctionDefs = maxp.maxInstructionDefs = maxp.maxStackElements = maxp.maxSizeOfInstructions = 0
    maxp.maxComponentElements = max(len(getattr(g, "components", None) or []) for g in glyf.glyphs.values())
    maxp.compile(font)
    post = font["post"]
    post.formatType, post.extraNames, post.mapping, post.glyphOrder = 2.0, [], {}, order
    font.sfntVersion = "\000\001\000\000"
    dst.parent.mkdir(parents=True, exist_ok=True)
    font.save(str(dst))
    return dst


def paper_font(font_dir: Path | None = None) -> str | None:
    """Register Linux Biolinum (regular, bold, italic) with matplotlib and return its family name; None when the
    OpenType files are not found. The TrueType copies are cached in the system's temporary folder."""
    folder = find_font_dir(font_dir)
    if folder is None:
        return None
    cache = Path(tempfile.gettempdir()) / "clinforma-fonts"
    family = None
    for name in FONT_FILES:
        src = folder / name
        dst = cache / f"{src.stem}-{src.stat().st_size}.ttf"
        if not dst.is_file():
            otf_to_ttf(src, dst)
        font_manager.fontManager.addfont(str(dst))
        family = family or font_manager.FontProperties(fname=str(dst)).get_name()
    return family


def style(family: str | None) -> dict:
    """The rc settings of the figure; applied per figure (rc_context), so importing this module changes no global
    matplotlib state. The standard bounding box keeps the PDF at its exact size even when another module has set
    "tight"."""
    return {
        "font.family": "sans-serif", "font.sans-serif": ([family] if family else []) + FALLBACK,
        "font.size": 7.5, "text.color": INK, "axes.edgecolor": HAIR, "axes.labelcolor": INK2, "xtick.color": INK2,
        "ytick.color": INK, "xtick.labelsize": 7, "ytick.labelsize": 7.5, "pdf.fonttype": 42,
        "savefig.bbox": "standard", "axes.spines.top": False, "axes.spines.right": False,
        "axes.spines.left": False,
    }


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


def load_errors(path: Path) -> dict:
    """Per system, the wrong runs of run index 0 by cause (every cause of CAUSES, zero when absent)."""
    counts = json.loads(Path(path).read_text())["counts"]["0"]
    known = [key for key, _, _ in CAUSES]
    out = {}
    for key, _, _ in SYSTEMS:
        per = dict.fromkeys(known, 0)
        for cause, n in counts.get(key, {}).items():
            per[cause if cause in per else "other"] += n
        out[key] = per
    return out


def _errors(versions: list[tuple[str, dict, dict]], path: Path) -> Path:
    """One row of squares per system and version, one square per task: grey when the run was correct, else the
    colour of its cause; data coordinates are inches, so the layout is exact."""
    w, h = COLUMN, 1.56
    fig = plt.figure(figsize=(w, h))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, w)
    ax.set_ylim(0, h)
    ax.axis("off")
    x0, size, step = 1.24, 0.11, 0.1375

    def square(x: float, y: float, color: str, side: float = size) -> None:
        ax.add_patch(FancyBboxPatch((x, y - side / 2), side, side, facecolor=color, edgecolor="none",
                                    boxstyle=f"round,pad=0,rounding_size={side * 0.16:.4f}"))

    y = h - 0.1
    for key, name, _ in SYSTEMS:
        ax.text(0, y, name, fontsize=7.5, fontweight="bold", va="center", ha="left")
        for label, scores, errors in versions:
            wrong = [color for cause, _, color in CAUSES for _ in range(errors[key][cause])]
            units = [CORRECT] * scores[key]["correct"] + wrong
            if len(units) != scores[key]["n_tasks"]:
                raise ValueError(f"{label}, {key}: {scores[key]['correct']} correct and {len(wrong)} wrong runs "
                                 f"do not make {scores[key]['n_tasks']} tasks")
            ax.text(x0 - 0.07, y, label, fontsize=7, color=INK2, va="center", ha="right")
            for u, color in enumerate(units):
                square(x0 + u * step, y, color)
            y -= 0.158
        y -= 0.07
    legend = [("correct", CORRECT)] + [(words, color) for _, words, color in CAUSES]
    for i, (words, color) in enumerate(legend):
        lx, ly = (0, 1.03, 2.21)[i % 3], 0.2 - (i // 3) * 0.15
        square(lx, ly, color, 0.085)
        ax.text(lx + 0.13, ly, words, fontsize=7, color=INK2, va="center", ha="left")
    fig.savefig(path, facecolor="white", metadata={"CreationDate": None})  # same bytes on every run
    plt.close(fig)
    return path


def _results(run0: dict, final: dict, path: Path) -> Path:
    """Three panels side by side; per system a light band holds run 0 above (open circle, pale line) and the final
    systems below (filled circle), named once beside the first row of the first panel."""
    fig = plt.figure(figsize=(TEXT, 1.06))
    left, gap, width, bottom, height = 0.112, 0.042, 0.268, 0.19, 0.64
    panels = [("solved", "Tasks solved (%)", (0, 100), [0, 25, 50, 75, 100]),
              ("received", "Must-ask answers received (%)", (0, 100), [0, 25, 50, 75, 100]),
              ("tokens", "Tokens per run (thousands)", (0, 320), [0, 100, 200, 300])]
    for j, (key, title, xlim, ticks) in enumerate(panels):
        ax = fig.add_axes([left + j * (width + gap), bottom, width, height])
        for i, (sys_key, _, color) in enumerate(SYSTEMS):
            y = len(SYSTEMS) - 1 - i
            ax.axhspan(y - 0.43, y + 0.43, color=BAND, linewidth=0, zorder=0)
            for data, dy, face, line in ((run0, 0.17, "white", tint(color, 0.55)), (final, -0.17, color, color)):
                mid, lo, hi = data[sys_key][key]
                ax.plot([lo, hi], [y + dy, y + dy], color=line, linewidth=1.4, solid_capstyle="round", zorder=2)
                ax.scatter([mid], [y + dy], s=20, facecolor=face, edgecolor=color, linewidth=1.2, zorder=3)
                if j == 0 and i == 0:  # name the two versions once, beside the first row's marks
                    ax.annotate("run 0" if data is run0 else "final", (hi, y + dy), xytext=(4, 0),
                                textcoords="offset points", va="center", fontsize=7, color=INK2)
        ax.set_xlim(*xlim)
        ax.set_xticks(ticks)
        ax.set_ylim(-0.5, len(SYSTEMS) - 0.5)
        ax.grid(axis="x", color="white", linewidth=0.9)
        ax.set_axisbelow(True)
        ax.spines["bottom"].set_linewidth(0.6)
        ax.tick_params(axis="x", length=2, width=0.6, pad=1.5, color=HAIR)
        ax.tick_params(axis="y", length=0, pad=4)
        ax.set_yticks(range(len(SYSTEMS)), [name for _, name, _ in reversed(SYSTEMS)] if j == 0 else [])
        ax.set_title(title, loc="left", fontsize=7.5, fontweight="bold", color=INK, pad=4)
    fig.savefig(path, facecolor="white", metadata={"CreationDate": None})  # same bytes on every run
    plt.close(fig)
    return path


def fig_results(run0: dict, final: dict, path: Path, family: str | None = None) -> Path:
    with plt.rc_context(style(family)):
        return _results(run0, final, path)


def fig_errors(run0: dict, final: dict, err0: dict, err1: dict, path: Path, family: str | None = None) -> Path:
    with plt.rc_context(style(family)):
        return _errors([("run 0", run0, err0), ("final", final, err1)], path)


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
    p.add_argument("--font-dir", type=Path, default=None, help="folder with LinBiolinum_R/RB/RI.otf")
    p.add_argument("--table", action="store_true", help="also print the rows of the table of exact values")
    a = p.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    run0, final = load(a.run0), load(a.final)
    if a.table:
        print(table_rows(run0, final))
    family = paper_font(a.font_dir)
    if family is None:
        print("Linux Biolinum not found (--font-dir); the figure falls back to Helvetica")
    return [fig_results(run0, final, a.out / "results.pdf", family),
            fig_errors(run0, final, load_errors(a.run0.with_name("error_counts.json")),
                       load_errors(a.final.with_name("error_counts.json")), a.out / "errors.pdf", family)]


if __name__ == "__main__":
    for path in main():
        print(path)
