import json
import re

import pytest

from clinforma.eval.report import summarize
from clinforma.eval.slides import (BAR, _bar, _nice, chart_correctness, chart_questions_cost, ci, fill_sheet, main, pair,
                                   pooled_audit, table_correctness, table_questions_cost, write_into)
from clinforma.paths import REPO_ROOT

DECK = REPO_ROOT / "docs" / "slides" / "project"


def row(system, task, status, **kw):
    r = {"system": system, "task_id": task, "run_index": 0, "status": status, "correct": status == "correct",
         "runs": status != "failed", "must_ask": ["outcome.boundary"], "recall": 1.0, "precision": 0.5,
         "n_questions": 2, "n_rejected": 0, "audit_agree": 0.9, "pre_audit_correct": False, "repaired": False,
         "regressed": False, "repair_rounds": 1, "tokens": 100_000, "calls": 10, "seconds": 60.0, "usd_list": 0.4,
         "usd_billed": 0.0, "stopped": "audit_pass"}
    r.update(kw)
    return r


ROWS = [
    row("single", "a", "correct", pre_audit_correct=True, recall=0.5, tokens=150_000),
    row("single", "b", "runs_but_wrong", recall=0.0, tokens=210_000),
    row("single", "c", "failed", recall=0.0, tokens=90_000),
    row("fixed", "a", "correct", pre_audit_correct=True, tokens=120_000),
    row("fixed", "b", "runs_but_wrong", pre_audit_correct=True, regressed=True, tokens=130_000),
    row("fixed", "c", "correct", repaired=True, tokens=110_000),
    row("adaptive", "a", "correct", pre_audit_correct=True, tokens=80_000, seconds=40.0, usd_list=0.2),
    row("adaptive", "b", "correct", repaired=True, tokens=90_000, seconds=30.0, usd_list=0.2),
    row("adaptive", "c", "runs_but_wrong", tokens=70_000, seconds=50.0, usd_list=0.2),
]
SUMMARY = summarize(ROWS, order=["single", "fixed", "adaptive"])


def test_pair_follows_the_argument_order():
    a = pair(SUMMARY, "adaptive", "single")
    b = pair(SUMMARY, "single", "adaptive")
    assert (a["only_x"], a["only_y"]) == (b["only_y"], b["only_x"]) == (1, 0)
    assert pair(SUMMARY, "adaptive", "nonexistent") is None


def test_pooled_audit_adds_fixed_and_adaptive():
    pa = pooled_audit(SUMMARY)
    assert pa == {"n_runs": 6, "correct": 4, "pre_audit_right": 3, "pre_audit_wrong": 3, "repaired": 2,
                  "regressed": 1}


def test_fill_sheet_has_every_slide_value():
    md = fill_sheet(SUMMARY, "heldout")
    assert md.startswith("# Slide values: heldout")
    assert "- [N]: 3" in md
    assert "- [k/N] adaptive: 2/3 · single agent: 1/3" in md
    assert "- [tokens]: 80k · [$]: $0.20 · [s]: 40 s" in md
    assert "| Single agent | 1/3 | 6–79% | 1 | 1 |" in md
    assert "- adaptive vs single: p = 1.000 (only adaptive correct on 1 task, only single on 0; 3 tasks in all)" in md
    assert "| System | Must-ask answers received (key-matched) | Questions under an unmatched key |" in md
    assert "| Adaptive graph | 100% | n/a | 50% | 80k | $0.20 |" in md      # rows without n_unmatched
    assert "recall" not in md.lower()
    assert "- H3, adaptive vs fixed: correct 2/3 vs 2/3; median tokens 80k vs 120k" in md
    assert ("- repaired 2/3 · regressed 1/3 · correct before the audit 3/6, after it 4/6" in md)


def _pins(html: str) -> list[str]:
    return re.findall(r'<p class="([^"]+)" style="position:absolute', html)


def test_charts_are_one_svg_with_few_pinned_labels():
    for html in (chart_correctness(SUMMARY), chart_questions_cost(SUMMARY)):
        assert html.count("<svg") == 1 and html.startswith('<div class="chart" style="width:856px;')
        pins = _pins(html)
        assert 0 < len(pins) <= 24  # Slides keeps at most 24 pinned children per div
        assert set(pins) <= {"chart-cat", "chart-tick", "chart-title"}
        for name in ("Single agent", "Fixed workflow", "Adaptive graph"):
            assert f">{name}</p>" in html
        assert "#257DE0" in html and "#F47230" in html and "#00B894" in html


def test_the_questions_cost_slide_uses_the_plan_s_name_for_key_matched_recall():
    html = chart_questions_cost(SUMMARY) + table_questions_cost(SUMMARY)
    assert ">Received (key-matched)</p>" in html and "<th style=\"width:17%\">Received (key-matched)</th>" in html
    assert 'aria-label="Must-ask answers received (key-matched) and median tokens' in html
    assert "recall" not in html.lower()
    unmatched = summarize([row("single", "a", "correct", n_questions=3, n_unmatched=1)], order=["single"])
    assert "| Single agent | 100% | 1 of 3 |" in fill_sheet(unmatched)


def test_bar_lengths_follow_the_values():
    html = chart_correctness(SUMMARY)
    # single 1/3 -> 246 + 580/3 = 439.3; fixed and adaptive 2/3 -> 632.7 (bar end; the rounded corner starts 4 px before)
    assert html.count('H435.3 Q439.3') == 1 and html.count('H628.7 Q632.7') == 2
    zero = summarize([row("single", "a", "failed", recall=0.0)], order=["single"])
    assert 'fill="#257DE0"' not in chart_correctness(zero)  # a zero share draws no bar


def test_bar_shape():
    path = _bar(100, 200, 50, "#000000")
    assert path.startswith(f'<path d="M100.0,{50 - BAR / 2:.1f} H196.0 Q200.0') and path.endswith('fill="#000000"/>')
    assert _bar(100, 100, 50, "#000000") == ""


def test_nice_token_axis():
    assert _nice(213_000) == (100_000.0, 300_000.0)
    assert _nice(60_000) == (25_000.0, 75_000.0)
    assert _nice(600_000) == (200_000.0, 600_000.0)


def test_main_prints_the_sheet_and_writes_charts(tmp_path, capsys):
    (tmp_path / "summary.json").write_text(json.dumps(SUMMARY))
    assert main([str(tmp_path), "--charts", str(tmp_path / "charts")]) == 0
    assert "# Slide values" in capsys.readouterr().out
    assert (tmp_path / "charts" / "chart_correctness.html").read_text().startswith('<div class="chart"')
    assert (tmp_path / "charts" / "chart_questions_cost.html").exists()


def test_deck_styles_the_charts_and_keeps_text_at_24px_or_more():
    css = (DECK / "deck.css").read_text()
    for cls in ("chart", "chart-col", "chart-cat", "chart-tick", "chart-title", "chart-note"):
        assert re.search(rf"^\.{cls} \{{", css, re.M), cls
    sizes = [int(x) for x in re.findall(r"font-size: *(\d+)px", css)]
    for slide in (DECK / "slides").glob("*.html"):
        sizes += [int(x) for x in re.findall(r"font-size: *(\d+)px", slide.read_text())]
    assert sizes and min(sizes) >= 24


def test_deck_order_matches_the_slide_files():
    deck = json.loads((DECK / "deck.json").read_text())
    files = {p.stem for p in (DECK / "slides").glob("*.html")}
    assert set(deck["order"]) == files and deck["cover"] in files
    for sid in deck["order"]:
        html = (DECK / "slides" / f"{sid}.html").read_text()
        assert html.count("<section") == 1 and f'<section id="{sid}"' in html
        assert re.search(r"</aside>\s*</section>\s*$", html), f"{sid}: speaker notes must be the last child"


def test_ci_format():
    assert ci(0.2152, 0.7848) == "22–78%" and ci(float("nan"), 0.5) == "n/a"


def test_tables_fill_every_cell():
    tc, tq = table_correctness(SUMMARY), table_questions_cost(SUMMARY)
    assert '<tr><td class="rowh">Single agent</td><td>1/3</td><td>6–79%</td><td>1</td><td>1</td></tr>' in tc
    assert '<tr><td class="rowh">Adaptive graph</td><td>100%</td><td>50%</td><td>80k</td><td>$0.20</td></tr>' in tq
    assert "[" not in tc + tq and 'class="cell-ph"' not in tc + tq


def test_write_into_fills_the_deck_slides_and_can_run_again(tmp_path):
    for sid in ("correctness", "questions-cost"):
        (tmp_path / f"{sid}.html").write_text((DECK / "slides" / f"{sid}.html").read_text())
    write_into(tmp_path, SUMMARY)
    first = {sid: (tmp_path / f"{sid}.html").read_text() for sid in ("correctness", "questions-cost")}
    write_into(tmp_path, SUMMARY)  # a re-run replaces the chart and table instead of failing or duplicating
    for sid, html in first.items():
        assert (tmp_path / f"{sid}.html").read_text() == html
        assert html.count('<div class="chart"') == 1 and 'class="frame' not in html and 'class="cell-ph"' not in html
        assert html.count("<table") == 1 and re.search(r"</aside>\s*</section>\s*$", html)


def test_into_refuses_a_dev_batch(tmp_path):
    (tmp_path / "dev-x").mkdir()
    (tmp_path / "dev-x" / "summary.json").write_text(json.dumps(SUMMARY))
    with pytest.raises(SystemExit):
        main([str(tmp_path / "dev-x"), "--into", str(tmp_path)])
