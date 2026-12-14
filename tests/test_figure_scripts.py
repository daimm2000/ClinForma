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
    """Both PDFs are written, one column and one text width wide, so they go into the paper at 100%."""
    mod = _report_figures()
    patients, results = mod.main(["--out", str(tmp_path)])
    for path, width in ((patients, mod.COLUMN), (results, mod.TEXT)):
        data = path.read_bytes()
        assert data.startswith(b"%PDF") and len(data) > 5_000
        box = data.split(b"/MediaBox")[1].split(b"]")[0].strip(b" [").split()
        assert abs(float(box[2]) - width * 72) < 1.0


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
