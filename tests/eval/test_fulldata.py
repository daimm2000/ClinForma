"""The guard that keeps demo-based correctness out of the results (eval/fulldata.py; ROADMAP W2c.1)."""

import json

import pytest

from clinforma.eval import fulldata


def _batch(tmp_path, name, rows, provenance=False):
    d = tmp_path / name
    d.mkdir()
    (d / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    if provenance:
        (d / fulldata.PROVENANCE).write_text(json.dumps({"format": "clinforma-fullscore/1"}))
    return d


DEV = {"task_id": "t1", "system": "single", "label": "single", "run_index": 0, "task_set": "dev", "correct": True}
HELD = {**DEV, "task_set": "heldout"}


def test_a_full_data_folder_needs_no_stamp(tmp_path):
    d = _batch(tmp_path, "heldout-full", [{**HELD, "full_equal": True}], provenance=True)
    assert fulldata.scored_on_full_data(d)
    assert fulldata.check(d) is None
    assert fulldata.check(d, heldout=True) is None


def test_a_development_folder_is_a_stamped_preview(tmp_path):
    d = _batch(tmp_path, "dev-m8f", [DEV])
    assert not fulldata.scored_on_full_data(d)
    assert fulldata.check(d) == fulldata.PREVIEW_STAMP


@pytest.mark.parametrize("name, row", [("heldout", DEV), ("batch", HELD), ("heldout-r", HELD)])
def test_a_held_out_folder_without_full_data_scores_is_refused(tmp_path, name, row):
    d = _batch(tmp_path, name, [row])
    with pytest.raises(fulldata.DemoPreviewRefused) as e:
        fulldata.check(d)
    msg = str(e.value)
    assert "fullscore apply" in msg and fulldata.PREVIEW_OPTION in msg and "full MIMIC-IV" in msg
    assert fulldata.HELDOUT_EXPORT in msg                     # its export holds held-out references: never committed
    assert "never commit it" in fulldata.HELDOUT_EXPORT and "rsync" in fulldata.HELDOUT_EXPORT
    assert fulldata.check(d, demo_preview=True) == fulldata.PREVIEW_STAMP


def test_the_caller_can_only_add_held_out(tmp_path):
    d = _batch(tmp_path, "dev-copy", [DEV])
    with pytest.raises(fulldata.DemoPreviewRefused):
        fulldata.check(d, heldout=True)
    held = _batch(tmp_path, "heldout-x", [HELD])
    with pytest.raises(fulldata.DemoPreviewRefused):            # a held-out answer from the folder still counts
        fulldata.check(held, heldout=False)


def test_provenance_without_full_rows_is_not_full_data(tmp_path):
    d = _batch(tmp_path, "heldout-odd", [{**HELD, "full_equal": True}, {**HELD, "run_index": 1}], provenance=True)
    assert not fulldata.scored_on_full_data(d)
    with pytest.raises(fulldata.DemoPreviewRefused):
        fulldata.check(d)


def test_rows_given_by_the_caller_are_used(tmp_path):
    d = _batch(tmp_path, "b", [DEV], provenance=True)
    assert fulldata.check(d, rows=[{**DEV, "full_equal": False}]) is None
    assert fulldata.check(d, rows=[DEV]) == fulldata.PREVIEW_STAMP
