"""The guard that keeps demo-based correctness out of the results (eval/fulldata.py; ROADMAP W2c.1)."""

import json

import pytest

from clinforma.eval import fulldata


# The dataset that the scores file of compare records (fullscore.compare: the name and version fields of the build's
# metadata/dataset.json, n_shards, n_subjects), for the accepted full build and for the demo build (ROADMAP W1).
FULL = {"dataset_name": "MIMIC-IV", "dataset_version": "3.1:0.5.0", "etl_name": "MEDS_transforms",
        "etl_version": "0.7.4", "meds_version": "0.4.1", "n_shards": 366, "n_subjects": 364627}
DEMO_BUILD = {**FULL, "dataset_version": "2.2:0.5.0", "n_shards": 3, "n_subjects": 100}
NO_DATASET = object()


def _batch(tmp_path, name, rows, provenance=False, dataset=FULL):
    """A batch folder; with ``provenance``, the fullscore.json that apply writes, whose scores came from ``dataset``
    (``NO_DATASET``: the file records none)."""
    d = tmp_path / name
    d.mkdir()
    (d / "scores.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    if provenance:
        scores = {} if dataset is NO_DATASET else {"dataset": dataset}
        (d / fulldata.PROVENANCE).write_text(json.dumps({"format": "clinforma-fullscore/1", "scores": scores}))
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


def test_the_accepted_full_build_is_mimic_iv_3_1_with_etl_0_5_0():
    # ROADMAP §2 and W1: $C/data/mimiciv_full, 366 shards, 364,627 subjects; the demo build records 2.2:0.5.0
    assert fulldata.FULL_BUILD == {"dataset_name": "MIMIC-IV", "dataset_version": "3.1:0.5.0", "n_shards": 366,
                                   "n_subjects": 364627}
    assert fulldata.is_full_build(FULL) and not fulldata.is_full_build(DEMO_BUILD)    # other fields do not count
    assert not fulldata.is_full_build(None) and not fulldata.is_full_build({})


OTHER_BUILDS = [{**FULL, "dataset_name": "MIMIC-IV-demo"}, {**FULL, "dataset_version": "2.2:0.5.0"},
                {**FULL, "n_shards": 365}, {**FULL, "n_subjects": 100}, DEMO_BUILD]


@pytest.mark.parametrize("dataset", OTHER_BUILDS, ids=["name", "version", "shards", "subjects", "demo build"])
def test_scores_of_another_build_make_a_preview_that_says_which(tmp_path, dataset):
    dev = _batch(tmp_path, "dev-x-full", [{**DEV, "full_equal": True}], provenance=True, dataset=dataset)
    assert not fulldata.scored_on_full_data(dev)
    stamp = fulldata.check(dev)
    first, line = stamp.split("\n")                                # the stamp, and next to it the dataset
    assert first == fulldata.PREVIEW_STAMP
    assert fulldata.described(dataset) in line and fulldata.described(fulldata.FULL_BUILD) in line
    held = _batch(tmp_path, "heldout-x-full", [{**HELD, "full_equal": True}], provenance=True, dataset=dataset)
    with pytest.raises(fulldata.DemoPreviewRefused) as e:
        fulldata.check(held)
    msg = str(e.value)
    assert fulldata.described(dataset) in msg and "fullscore apply" in msg and fulldata.PREVIEW_OPTION in msg
    assert "mimiciv_full" in msg                                    # the build to label and compare on
    assert fulldata.check(held, demo_preview=True) == stamp


@pytest.mark.parametrize("written", [{"format": "clinforma-fullscore/1"}, {"scores": {}}, {"scores": {"dataset": None}},
                                     None], ids=["no scores", "no dataset", "null dataset", "unreadable"])
def test_scores_that_record_no_dataset_make_a_preview(tmp_path, written):
    dev = _batch(tmp_path, "dev-x-full", [{**DEV, "full_equal": True}], provenance=True, dataset=NO_DATASET)
    (dev / fulldata.PROVENANCE).write_text("{" if written is None else json.dumps(written))
    assert not fulldata.scored_on_full_data(dev) and fulldata.scores_dataset(dev) is None
    first, line = fulldata.check(dev).split("\n")
    assert first == fulldata.PREVIEW_STAMP and "no dataset" in line and fulldata.described(fulldata.FULL_BUILD) in line
    held = _batch(tmp_path, "heldout-x-full", [{**HELD, "full_equal": True}], provenance=True, dataset=NO_DATASET)
    with pytest.raises(fulldata.DemoPreviewRefused) as e:
        fulldata.check(held)
    assert "no dataset" in str(e.value) and fulldata.PREVIEW_OPTION in str(e.value)


def test_a_preview_that_apply_did_not_write_gets_the_stamp_alone(tmp_path):
    # the line about the dataset is for a folder that apply wrote from another build; rows without full_equal are
    # a preview whatever fullscore.json says
    d = _batch(tmp_path, "dev-odd", [{**DEV, "full_equal": True}, DEV], provenance=True, dataset=DEMO_BUILD)
    assert fulldata.check(d) == fulldata.PREVIEW_STAMP
