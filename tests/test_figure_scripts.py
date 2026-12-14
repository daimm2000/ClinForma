"""Smoke test: the figure scripts for the slides and the report render a PNG."""
import importlib.util
import sys

import pytest

from clinforma.paths import REPO_ROOT


@pytest.mark.parametrize("script", ["make_architecture_figure", "make_concept_figure"])
def test_figure_script_renders(script, tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location(script, REPO_ROOT / "scripts" / f"{script}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "OUT", tmp_path / "figure.png")
    out = mod.main()
    assert out == tmp_path / "figure.png" and out.stat().st_size > 20_000


def _report_figures():
    spec = importlib.util.spec_from_file_location("make_report_figures",
                                                  REPO_ROOT / "scripts" / "make_report_figures.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_report_figures_render_at_the_paper_widths(tmp_path):
    """Both PDFs are written, one text width and one column wide, so they go into the paper at 100%."""
    mod = _report_figures()
    results, errors = mod.main(["--out", str(tmp_path)])
    for path, width in ((results, mod.TEXT), (errors, mod.COLUMN)):
        data = path.read_bytes()
        assert data.startswith(b"%PDF") and len(data) > 5_000
        box = data.split(b"/MediaBox")[1].split(b"]")[0].strip(b" [").split()
        assert abs(float(box[2]) - width * 72) < 1.0


def test_report_error_counts_fill_every_task():
    """Each system's wrong runs by cause and its correct runs make the 15 tasks; answer_not_applied counts as other."""
    mod = _report_figures()
    for scores, errors, wrong in ((mod.RUN0, mod.RUN0_ERRORS, [10, 12, 13]), (mod.FINAL, mod.FINAL_ERRORS, [7, 5, 5])):
        data, counts = mod.load(scores), mod.load_errors(errors)
        assert [sum(counts[k].values()) for k in ("single", "fixed", "adaptive")] == wrong
        assert all(data[k]["correct"] + sum(counts[k].values()) == data[k]["n_tasks"] == 15 for k in counts)
    run0 = mod.load_errors(mod.RUN0_ERRORS)
    assert run0["adaptive"]["other"] == 1 and run0["fixed"]["missed_question"] == 3
    assert sum(run0[k]["missed_question"] for k in run0) == 13 and sum(run0[k]["settled_wrong"] for k in run0) == 9


def test_report_fonts_fall_back_without_biolinum(tmp_path, monkeypatch):
    """No Biolinum files anywhere: no family, so the figure keeps the Helvetica fallback."""
    mod = _report_figures()
    monkeypatch.setattr(mod, "FONT_SEARCH", ())
    monkeypatch.delenv("CLINFORMA_FONT_DIR", raising=False)
    assert mod.find_font_dir(tmp_path) is None and mod.paper_font(tmp_path) is None
    assert mod.style(None)["font.sans-serif"] == mod.FALLBACK


def test_report_fonts_convert_to_truetype(tmp_path):
    """Where a TeX installation has Biolinum, the OpenType (CFF) file becomes a TrueType font with the same glyphs."""
    from fontTools.ttLib import TTFont

    mod = _report_figures()
    folder = mod.find_font_dir()
    if folder is None:
        pytest.skip("Linux Biolinum not installed")
    src = folder / mod.FONT_FILES[0]
    font = TTFont(str(mod.otf_to_ttf(src, tmp_path / "biolinum.ttf")))
    assert font.sfntVersion == "\x00\x01\x00\x00" and "glyf" in font and "CFF " not in font
    assert font.getGlyphOrder() == TTFont(str(src)).getGlyphOrder()


def test_report_table_matches_the_aggregate_files():
    """The rows of the paper's value table come from the two batches' aggregate files (run 0 and r6)."""
    mod = _report_figures()
    run0, final = mod.load(mod.RUN0), mod.load(mod.FINAL)
    assert [run0[k]["correct"] for k in ("single", "fixed", "adaptive")] == [5, 3, 2]
    assert [final[k]["correct"] for k in ("single", "fixed", "adaptive")] == [8, 10, 10]
    rows = mod.table_rows(run0, final).splitlines()
    assert rows[1] == r"Single & 5 & 15--58 & 67 & 37--87 & 119 & 103--184 \\"
    assert rows[7] == r"Adaptive & 10 & 42--85 & 92 & 62--99 & 156 & 126--175 \\"
    assert rows[0].startswith(r"\multicolumn{7}") and "Run 0" in rows[0] and "post hoc" in rows[4]
