"""Result figures (eval/figures.py): a demo preview carries the stamp at its top (analysis plan §3, fulldata.check)."""

import json
from pathlib import Path

import matplotlib.image
import pytest

from clinforma.eval import figures, fulldata
from clinforma.eval.report import summarize

NAMES = ("fig_correctness.png", "fig_outcomes.png", "fig_questions_cost.png")


def row(system: str, task: str, correct: bool) -> dict:
    return {"system": system, "task_id": task, "task_set": "dev", "run_index": 0,
            "status": "correct" if correct else "runs_but_wrong",
            "correct": correct, "runs": True, "must_ask": ["outcome.boundary"], "recall": 1.0, "precision": 0.5,
            "n_questions": 2, "tokens": 100_000, "calls": 10, "seconds": 60.0, "pre_audit_correct": False}


ROWS = [row("single", "a", True), row("single", "b", False), row("adaptive", "a", True), row("adaptive", "b", True)]


def batch(folder: Path, full: bool = False) -> Path:
    folder.mkdir(parents=True)
    rows = [dict(r, full_equal=r["correct"]) for r in ROWS] if full else ROWS
    (folder / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    if full:
        (folder / fulldata.PROVENANCE).write_text(json.dumps({"scores": {"dataset": fulldata.FULL_BUILD}}))
    return folder


def drawn(monkeypatch) -> dict:
    """The figures that write_figures draws, by file name; nothing is written."""
    out = {}
    monkeypatch.setattr(figures, "_save", lambda fig, path: out.__setitem__(Path(path).name, fig))
    return out


def stamps(fig) -> list:
    return [t for t in fig.texts if t.get_text().replace("\n", " ") == fulldata.PREVIEW_STAMP]


def test_a_preview_figure_carries_the_stamp_above_everything_else(tmp_path, monkeypatch):
    figs = drawn(monkeypatch)
    figures.write_figures(batch(tmp_path / "dev-x"), summarize(ROWS))
    assert set(figs) == set(NAMES)
    for fig in figs.values():
        [stamp] = stamps(fig)
        others = [ax.get_position().y1 for ax in fig.axes] + [t.get_position()[1] for t in fig.texts if t is not stamp]
        assert stamp.get_position()[1] >= max(others)


def test_a_figure_scored_on_the_full_data_carries_no_stamp(tmp_path, monkeypatch):
    figs = drawn(monkeypatch)
    figures.write_figures(batch(tmp_path / "heldout-full", full=True), summarize(ROWS))
    assert set(figs) == set(NAMES)
    assert not [t for fig in figs.values() for t in fig.texts if "DEMO PREVIEW" in t.get_text()]


def test_a_heldout_preview_is_refused_unless_asked_for(tmp_path, monkeypatch):
    figs = drawn(monkeypatch)
    d = batch(tmp_path / "heldout-x")
    with pytest.raises(fulldata.DemoPreviewRefused):
        figures.write_figures(d, summarize(ROWS))
    assert figs == {}
    figures.write_figures(d, summarize(ROWS), demo_preview=True)
    assert all(len(stamps(fig)) == 1 for fig in figs.values()) and set(figs) == set(NAMES)


def test_the_stamp_is_inside_the_saved_image(tmp_path):
    preview, full = batch(tmp_path / "dev-x"), batch(tmp_path / "dev-full", full=True)
    for d in (preview, full):
        figures.write_figures(d, summarize(ROWS))
    for name in NAMES:          # the saved area grows by the stamp's lines, at the top
        assert matplotlib.image.imread(preview / name).shape[0] > matplotlib.image.imread(full / name).shape[0]
        assert (preview / name).with_suffix(".pdf").is_file()
