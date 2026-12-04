import json
import shutil
from pathlib import Path

import pytest
import yaml

from clinforma.eval.compare_refs import compare_refs, main
from clinforma.paths import REPO_ROOT

pytestmark = pytest.mark.demo_data

DEV = REPO_ROOT / "eval" / "tasks" / "dev"


def _copy(tmp_path: Path, task: str = "hf_readmission_30d") -> Path:
    dst = tmp_path / task
    shutil.copytree(DEV / task, dst)
    return dst


def _variant(t: Path, name: str, fn) -> Path:
    cfg = yaml.safe_load((t / "reference.yaml").read_text())
    fn(cfg)
    out = t / name
    out.write_text(yaml.safe_dump(cfg, sort_keys=False))
    return out


def test_identical_configs_are_the_same(tmp_path, capsys):
    t = _copy(tmp_path)
    shutil.copy(t / "reference.yaml", t / "reference_b.yaml")
    cmp = compare_refs(t)
    assert cmp.same and cmp.error is None
    assert cmp.demo_rows[0] == cmp.demo_rows[1] > 0 and cmp.demo_positive[0] == cmp.demo_positive[1]
    assert main([str(t)]) == 0
    out = capsys.readouterr().out
    assert "reference.yaml vs reference_b.yaml: SAME" in out
    assert "demo data:" in out and "identical" in out


def test_a_renamed_window_changes_nothing(tmp_path):
    """Structure may differ; only the rows count."""
    t = _copy(tmp_path)
    text = (t / "reference.yaml").read_text().replace("index_stay", "stay")
    (t / "reference_b.yaml").write_text(text)
    assert compare_refs(t).same


def test_boundary_difference_is_listed_per_patient(tmp_path, capsys):
    t = _copy(tmp_path)
    _variant(t, "reference_b.yaml", lambda c: c["windows"]["target"].update(end_inclusive=False))
    cmp = compare_refs(t)
    assert not cmp.same and cmp.error is None
    assert cmp.hidden_diffs, "the day-30 hidden patient must tell the two configs apart"
    d = cmp.hidden_diffs[0]
    assert d.reference != d.other and d.expected == d.reference       # the reference agrees with the expected rows
    assert main([str(t)]) == 1
    out = capsys.readouterr().out
    assert "DIFFERENT" in out and f"patient {d.subject_id}:" in out and "expected:" in out


def test_demo_only_difference_is_found(tmp_path):
    """A config that keeps one more code differs on demo patients even when every hidden patient agrees."""
    t = _copy(tmp_path)

    def widen(c):                      # every diagnosis counts as heart failure
        c["predicates"]["heart_failure"] = {"code": {"regex": "^DIAGNOSIS//ICD//.*"}}

    _variant(t, "reference_b.yaml", widen)
    cmp = compare_refs(t)
    assert cmp.demo_diffs and cmp.demo_rows[1] > cmp.demo_rows[0]
    assert all(d.expected is None for d in cmp.demo_diffs)
    assert not cmp.same


def test_other_file_name_and_json(tmp_path, capsys):
    t = _copy(tmp_path)
    shutil.copy(t / "reference.yaml", t / "reference_g.yaml")
    assert main([str(t), "--other", "reference_g.yaml", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["same"] is True and data["other"] == "reference_g.yaml" and data["hidden_patients"] > 0


def test_missing_or_broken_second_config(tmp_path, capsys):
    t = _copy(tmp_path)
    assert main([str(t)]) == 2
    assert "missing file(s)" in capsys.readouterr().out
    (t / "reference_b.yaml").write_text("predicates: {}\ntrigger: nothing\nwindows: {}\n")
    assert main([str(t)]) == 2
    assert "reference_b.yaml does not run" in capsys.readouterr().out


def test_several_folders_exit_with_the_worst_code(tmp_path):
    a, b = _copy(tmp_path / "a"), _copy(tmp_path / "b")
    shutil.copy(a / "reference.yaml", a / "reference_b.yaml")
    _variant(b, "reference_b.yaml", lambda c: c["windows"]["target"].update(end_inclusive=False))
    assert main([str(a), str(b)]) == 1
