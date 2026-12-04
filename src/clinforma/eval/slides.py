"""Numbers and native charts for the Dec 7 slides, from a batch's ``summary.json`` (aggregates only).

    python -m clinforma.eval.slides results/eval/heldout                   # the fill sheet (markdown)
    python -m clinforma.eval.slides results/eval/heldout --into docs/slides/project/slides
    python -m clinforma.eval.slides results/eval/dev-m8f --charts <dir>    # chart fragments only (previews)

The fill sheet gives the value of every placeholder in ``docs/slides/project/slides/`` (where each comes
from: ``docs/slides_outline.md``). The charts are HTML fragments for the 856-pixel chart column of the
``correctness`` and ``questions-cost`` slides: one SVG holds the marks and pinned paragraphs hold the text
(styles in ``deck.css``). The table beside each chart is its table view, so the marks carry no value labels;
every bar is named by the label in its row, so colour never carries identity alone.

``--into`` writes the charts and the two filled tables into those slides (re-running replaces them); the other
placeholders are filled by hand from the fill sheet. It refuses a batch whose name lacks "heldout" unless
``--allow-dev`` is given for a preview copy: dev numbers never go on the slides as the result.
"""

from __future__ import annotations

import argparse
import json
import math
import re
from pathlib import Path

NAMES = {"single": "Single agent", "fixed": "Fixed workflow", "adaptive": "Adaptive graph"}
COLOR = {"single": "#257DE0", "fixed": "#F47230", "adaptive": "#00B894"}  # the figures' fixed slots
OTHER = "#5F6673"
INK, GRID, BASELINE = "#171A21", "#D8D4CA", "#9A958A"
AUDITED = ("fixed", "adaptive")  # the systems with the independent auditor
WIDTH = 856  # chart column on the slides: 1664 - 760 (table column) - 48 (gap)
BAR = 24  # bar thickness cap
RECEIVED = "Must-ask answers received (key-matched)"  # plan §14: the name of key-matched recall
RECEIVED_SHORT = "Received (key-matched)"  # the same, where a chart title or a table header has no room
NOTES = {"correctness": "Share of tasks correct per system. Lines: Wilson 95% intervals.",
         "questions-cost": f"{RECEIVED_SHORT}: must-ask answers received (key-matched), the share of a task's "
                           "must-ask decisions whose sentence a logged answer contains. Lines: interquartile range "
                           "of the tokens per task."}


def pct(x: float) -> str:
    return "n/a" if x is None or math.isnan(x) else f"{100 * x:.0f}%"


def ktok(x: float) -> str:
    return "n/a" if x is None or math.isnan(x) else f"{x / 1000:.0f}k"


def ci(lo: float, hi: float) -> str:
    """A 95% interval as '22–78%'."""
    if any(v is None or math.isnan(v) for v in (lo, hi)):
        return "n/a"
    return f"{100 * lo:.0f}–{100 * hi:.0f}%"


def _name(label: str) -> str:
    return NAMES.get(label, label)


def _labels(summary: dict) -> list[str]:
    return [lab for lab in summary["labels"] if lab in summary["systems"]]


def pair(summary: dict, x: str, y: str) -> dict | None:
    """The paired sign test of systems x and y, oriented so that only_x / only_y follow the arguments."""
    for p in summary.get("paired", []):
        if (p["a"], p["b"]) == (x, y):
            return {"only_x": p["only_a"], "only_y": p["only_b"], "tasks": p["tasks"], "p": p["p"]}
        if (p["a"], p["b"]) == (y, x):
            return {"only_x": p["only_b"], "only_y": p["only_a"], "tasks": p["tasks"], "p": p["p"]}
    return None


def pooled_audit(summary: dict, labels: tuple[str, ...] = AUDITED) -> dict:
    """Repaired / regressed and correct before and after the audit, added over the audited systems."""
    sy = [summary["systems"][lab] for lab in labels if lab in summary["systems"]]
    return {key: sum(s[key] for s in sy)
            for key in ("n_runs", "correct", "pre_audit_right", "pre_audit_wrong", "repaired", "regressed")}


def _tasks(n: int) -> str:
    return f"{n} task" if n == 1 else f"{n} tasks"


def _unmatched(s: dict) -> str:
    """Questions under an unmatched key, out of all questions (plan §14: given beside the answers received)."""
    return "n/a" if s.get("unmatched") is None else f"{s['unmatched']} of {s.get('questions_total', 'n/a')}"


def _count(share: float, n: int) -> int:
    return 0 if share is None or math.isnan(share) else round(share * n)


def fill_sheet(summary: dict, title: str = "") -> str:
    labs, sy = _labels(summary), summary["systems"]
    out = [f"# Slide values{': ' + title if title else ''}", ""]
    tasks = max(s["n_tasks"] for s in sy.values())
    out += [f"N = {tasks} tasks; runs per system: "
            + ", ".join(f"{lab} {sy[lab]['n_runs']}" for lab in labs) + ".", ""]

    def corr(lab: str) -> str:
        return f"{sy[lab]['correct']}/{sy[lab]['n_runs']}" if lab in sy else "n/a"

    out += ["## question, evaluation, takeaways (limits row); backup: limitations, use", "", f"- [N]: {tasks}", ""]
    if "adaptive" in sy:
        a = sy["adaptive"]
        out += ["## correctness gain line, questions-cost IN USE strip (adaptive graph); backup: use", "",
                f"- [k/N] adaptive: {corr('adaptive')} · single agent: {corr('single')}",
                f"- [tokens]: {ktok(a['tokens_median'])} · [$]: ${a['usd_list_mean']:.2f} · "
                f"[s]: {a['seconds_p50']:.0f} s", ""]

    out += ["## correctness", "", "| System | Correct | 95% CI | Runs but wrong | Failed |", "|---|---|---|---|---|"]
    for lab in labs:
        s = sy[lab]
        out.append(f"| {_name(lab)} | {corr(lab)} | {ci(s['ci_low'], s['ci_high'])} "
                   f"| {_count(s['runs_but_wrong'], s['n_runs'])} | {_count(s['failed'], s['n_runs'])} |")
    out.append("")
    for x, y in (("adaptive", "single"), ("fixed", "single"), ("adaptive", "fixed")):
        p = pair(summary, x, y)
        if p:
            out.append(f"- {x} vs {y}: p = {p['p']:.3f} (only {x} correct on {_tasks(p['only_x'])}, "
                       f"only {y} on {p['only_y']}; {_tasks(p['tasks'])} in all)")
    out.append("")

    out += ["## questions-cost", "", f"| System | {RECEIVED} | Questions under an unmatched key | Precision "
            "| Median tokens | $ / task |", "|---|---|---|---|---|---|"]
    for lab in labs:
        s = sy[lab]
        out.append(f"| {_name(lab)} | {pct(s['recall'])} | {_unmatched(s)} | {pct(s['precision'])} "
                   f"| {ktok(s['tokens_median'])} | ${s['usd_list_mean']:.2f} |")
    if "adaptive" in sy and "fixed" in sy:
        out += ["", f"- H3, adaptive vs fixed: correct {corr('adaptive')} vs {corr('fixed')}; median tokens "
                    f"{ktok(sy['adaptive']['tokens_median'])} vs {ktok(sy['fixed']['tokens_median'])}"]
    out.append("")

    audited = [lab for lab in AUDITED if lab in sy]
    if audited:
        pa = pooled_audit(summary, tuple(audited))
        out += [f"## auditor ({' and '.join(audited)} together)", "",
                f"- repaired {pa['repaired']}/{pa['pre_audit_wrong']} · regressed {pa['regressed']}/"
                f"{pa['pre_audit_right']} · correct before the audit {pa['pre_audit_right']}/{pa['n_runs']}, "
                f"after it {pa['correct']}/{pa['n_runs']}"]
        for lab in audited:
            s = sy[lab]
            out.append(f"- {lab}: repaired {s['repaired']}/{s['pre_audit_wrong']}, regressed {s['regressed']}/"
                       f"{s['pre_audit_right']}, before {s['pre_audit_right']}/{s['n_runs']}, "
                       f"after {s['correct']}/{s['n_runs']}")
        out.append("")
    return "\n".join(out)


# -- charts --------------------------------------------------------------------------------------------------

def _bar(x0: float, xe: float, yc: float, color: str) -> str:
    """A bar from the baseline x0 to xe: BAR px thick, 4-px rounded data end, square at the baseline."""
    w = xe - x0
    if w <= 0.5:
        return ""
    r = min(4.0, w)
    y0, y1 = yc - BAR / 2, yc + BAR / 2
    return (f'<path d="M{x0:.1f},{y0:.1f} H{xe - r:.1f} Q{xe:.1f},{y0:.1f} {xe:.1f},{y0 + r:.1f} V{y1 - r:.1f} '
            f'Q{xe:.1f},{y1:.1f} {xe - r:.1f},{y1:.1f} H{x0:.1f} Z" fill="{color}"/>')


def _whisker(xa: float, xb: float, yc: float) -> str:
    if any(math.isnan(v) for v in (xa, xb)):
        return ""
    return (f'<path d="M{xa:.1f},{yc - 10:.1f} V{yc + 10:.1f} M{xa:.1f},{yc:.1f} H{xb:.1f} M{xb:.1f},{yc - 10:.1f} '
            f'V{yc + 10:.1f}" stroke="{INK}" stroke-width="2" fill="none" stroke-linecap="round"/>')


def _vline(x: float, y0: float, y1: float, color: str = GRID) -> str:
    return f'<line x1="{x:.1f}" y1="{y0:.1f}" x2="{x:.1f}" y2="{y1:.1f}" stroke="{color}" stroke-width="1"/>'


def _pin(cls: str, text: str, left: float, top: float, width: float) -> str:
    return (f'<p class="{cls}" style="position:absolute; left:{left:.0f}px; top:{top:.0f}px; '
            f'width:{width:.0f}px">{text}</p>')


def _ticks(values: list[float], fmt, scale, top: float) -> list[str]:
    return [_pin("chart-tick", fmt(v), scale(v) - 50, top, 100) for v in values]


def _host(height: int, label: str, marks: list[str], pins: list[str]) -> str:
    svg = (f'<svg aria-label="{label}" style="position:absolute; left:0; top:0" width="{WIDTH}" '
           f'height="{height}" viewBox="0 0 {WIDTH} {height}">\n' + "\n".join(m for m in marks if m) + "\n</svg>")
    return f'<div class="chart" style="width:{WIDTH}px; height:{height}px">\n{svg}\n' + "\n".join(pins) + "\n</div>"


def chart_correctness(summary: dict) -> str:
    """Share of tasks correct per system, as bars from zero, with Wilson 95% intervals."""
    labs, sy = _labels(summary), summary["systems"]
    x0, x1, label_w, pitch, top = 246.0, 826.0, 226, 110, 40

    def sx(v: float) -> float:
        return x0 + (x1 - x0) * v

    rows_end = top + pitch * (len(labs) - 1) + 40
    marks = [_vline(sx(v), 0, rows_end, BASELINE if v == 0 else GRID) for v in (0, 0.25, 0.5, 0.75, 1)]
    pins = []
    for i, lab in enumerate(labs):
        s, yc = sy[lab], top + pitch * i
        marks += [_bar(x0, sx(s["accuracy"]), yc, COLOR.get(lab, OTHER)), _whisker(sx(s["ci_low"]), sx(s["ci_high"]), yc)]
        pins.append(_pin("chart-cat", _name(lab), 0, yc - 15, label_w))
    pins += _ticks([0, 0.25, 0.5, 0.75, 1], lambda v: f"{100 * v:.0f}%", sx, rows_end + 12)
    desc = "; ".join(f"{_name(lab)} {pct(sy[lab]['accuracy'])} (95% CI {pct(sy[lab]['ci_low'])} to "
                     f"{pct(sy[lab]['ci_high'])})" for lab in labs)
    return _host(int(rows_end + 52), f"Share of tasks correct per system: {desc}.", marks, pins)


def _nice(vmax: float) -> tuple[float, float]:
    """(step, axis max) giving at most 4 intervals that cover vmax."""
    if not vmax or math.isnan(vmax):
        return 100_000.0, 300_000.0
    for step in (10_000, 25_000, 50_000, 100_000, 200_000, 250_000, 500_000, 1_000_000):
        if vmax / step <= 4:
            return float(step), float(step * max(1, math.ceil(vmax / step)))
    step = 10 ** math.ceil(math.log10(vmax / 4))
    return float(step), float(step * math.ceil(vmax / step))


def chart_questions_cost(summary: dict) -> str:
    """Two small multiples sharing the rows: must-ask answers received, key-matched (0-100%; titled with the short
    name, which the note under the chart spells out), and median tokens with the IQR."""
    labs, sy = _labels(summary), summary["systems"]
    label_w, pitch, top = 196, 100, 80
    a0, a1 = 216.0, 486.0  # recall panel
    b0, b1 = 576.0, 836.0  # tokens panel
    step, tmax = _nice(max((sy[lab]["tokens_q3"] for lab in labs if not math.isnan(sy[lab]["tokens_q3"])),
                           default=math.nan))

    def ra(v: float) -> float:
        return a0 + (a1 - a0) * v

    def rb(v: float) -> float:
        return b0 + (b1 - b0) * v / tmax

    rows_end = top + pitch * (len(labs) - 1) + 40
    ticks_b = [step * i for i in range(int(round(tmax / step)) + 1)]
    marks = [_vline(ra(v), 50, rows_end, BASELINE if v == 0 else GRID) for v in (0, 0.5, 1)]
    marks += [_vline(rb(v), 50, rows_end, BASELINE if v == 0 else GRID) for v in ticks_b]
    pins = [_pin("chart-title", RECEIVED_SHORT, a0, 0, a1 - a0 + 20),
            _pin("chart-title", "Median tokens (IQR)", b0, 0, b1 - b0 + 20)]
    for i, lab in enumerate(labs):
        s, yc, col = sy[lab], top + pitch * i, COLOR.get(lab, OTHER)
        if not math.isnan(s["recall"]):
            marks.append(_bar(a0, ra(s["recall"]), yc, col))
        if not math.isnan(s["tokens_median"]):
            marks += [_bar(b0, rb(s["tokens_median"]), yc, col), _whisker(rb(s["tokens_q1"]), rb(s["tokens_q3"]), yc)]
        pins.append(_pin("chart-cat", _name(lab), 0, yc - 15, label_w))
    pins += _ticks([0, 0.5, 1], lambda v: f"{100 * v:.0f}%", ra, rows_end + 12)
    pins += _ticks(ticks_b, lambda v: "0" if v == 0 else ktok(v), rb, rows_end + 12)
    desc = "; ".join(f"{_name(lab)}: received {pct(sy[lab]['recall'])}, median tokens {ktok(sy[lab]['tokens_median'])} "
                     f"(IQR {ktok(sy[lab]['tokens_q1'])} to {ktok(sy[lab]['tokens_q3'])})" for lab in labs)
    return _host(int(rows_end + 52), f"{RECEIVED} and median tokens per system: {desc}.", marks, pins)


def _table(head: list[tuple[str, int]], rows: list[list[str]]) -> str:
    th = "".join(f'<th style="width:{w}%">{h}</th>' for h, w in head)
    trs = "".join(f'\n<tr><td class="rowh">{r[0]}</td>' + "".join(f"<td>{c}</td>" for c in r[1:]) + "</tr>" for r in rows)
    return f'<table class="tbl">\n<tr class="tbl-hd">{th}</tr>{trs}\n</table>'


def table_correctness(summary: dict) -> str:
    sy = summary["systems"]
    rows = [[_name(lab), f"{sy[lab]['correct']}/{sy[lab]['n_runs']}",
             ci(sy[lab]["ci_low"], sy[lab]["ci_high"]),
             str(_count(sy[lab]["runs_but_wrong"], sy[lab]["n_runs"])), str(_count(sy[lab]["failed"], sy[lab]["n_runs"]))]
            for lab in _labels(summary)]
    return _table([("System", 30), ("Correct", 16), ("95% CI", 20), ("Runs but wrong", 20), ("Failed", 14)], rows)


def table_questions_cost(summary: dict) -> str:
    sy = summary["systems"]
    rows = [[_name(lab), pct(sy[lab]["recall"]), pct(sy[lab]["precision"]), ktok(sy[lab]["tokens_median"]),
             f"${sy[lab]['usd_list_mean']:.2f}"] for lab in _labels(summary)]
    return _table([("System", 30), (RECEIVED_SHORT, 17), ("Precision", 19), ("Median tokens", 19), ("$ / task", 15)],
                  rows)


_COLUMN = re.compile(r'<div class="frame res-chart">.*?</div>\n'
                     r'|<div class="res-chart chart-col">.*?<p class="chart-note">.*?</p>\n</div>\n', re.S)
_TABLE = re.compile(r'<table class="tbl">.*?</table>', re.S)


def write_into(slides_dir: str | Path, summary: dict) -> list[Path]:
    """Put the charts and filled tables into the correctness and questions-cost slides (idempotent)."""
    done = []
    for sid, chart, table in (("correctness", chart_correctness, table_correctness),
                              ("questions-cost", chart_questions_cost, table_questions_cost)):
        path = Path(slides_dir) / f"{sid}.html"
        html = path.read_text()
        col = f'<div class="res-chart chart-col">\n{chart(summary)}\n<p class="chart-note">{NOTES[sid]}</p>\n</div>\n'
        html, n_col = _COLUMN.subn(lambda m: col, html, count=1)
        html, n_tab = _TABLE.subn(lambda m: table(summary), html, count=1)
        if (n_col, n_tab) != (1, 1):
            raise ValueError(f"{path}: chart column or table not found")
        path.write_text(html)
        done.append(path)
    return done


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("eval_dir", help="a batch folder with summary.json, e.g. results/eval/heldout")
    ap.add_argument("--charts", metavar="DIR", help="also write the chart fragments to DIR")
    ap.add_argument("--into", metavar="SLIDES_DIR", help="write charts and tables into the slides in SLIDES_DIR")
    ap.add_argument("--allow-dev", action="store_true", help="allow --into from a batch that is not held-out")
    args = ap.parse_args(argv)
    d = Path(args.eval_dir)
    if args.into and "heldout" not in d.resolve().name and not args.allow_dev:
        ap.error(f"{d.name} is not a held-out batch; dev numbers never go on the slides (--allow-dev for a preview copy)")
    summary = json.loads((d / "summary.json").read_text())
    print(fill_sheet(summary, d.name))
    if args.charts:
        out = Path(args.charts)
        out.mkdir(parents=True, exist_ok=True)
        (out / "chart_correctness.html").write_text(chart_correctness(summary) + "\n")
        (out / "chart_questions_cost.html").write_text(chart_questions_cost(summary) + "\n")
        print(f"charts: {out}/chart_correctness.html, {out}/chart_questions_cost.html")
    if args.into:
        for path in write_into(args.into, summary):
            print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
