"""Smoke test: the architecture diagram script renders a PNG."""
import importlib.util
import sys

from clinforma.paths import REPO_ROOT


def test_architecture_figure_renders(tmp_path, monkeypatch):
    path = REPO_ROOT / "scripts" / "make_architecture_figure.py"
    spec = importlib.util.spec_from_file_location("make_architecture_figure", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "OUT", tmp_path / "architecture.png")
    out = mod.main()
    assert out == tmp_path / "architecture.png" and out.stat().st_size > 20_000
