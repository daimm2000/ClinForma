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
