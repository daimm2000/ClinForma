"""The YAML examples in docs/task_authoring.md must stay valid."""

import re

import pytest
import yaml

from clinforma.paths import REPO_ROOT
from clinforma.spec import HiddenSpec, MustAskItem, Timelines
from clinforma.tools.aces_runner import load_config, run_aces

DOC = (REPO_ROOT / "docs" / "task_authoring.md").read_text()
BLOCKS = re.findall(r"```yaml\n(.*?)```", DOC, flags=re.S)


def _block(start: str) -> str:
    found = [b for b in BLOCKS if b.lstrip().startswith(start)]
    assert len(found) >= 1, f"no yaml block starting with {start!r}"
    return found[0]


def test_hidden_spec_example():
    HiddenSpec.model_validate(yaml.safe_load(_block("task_id:")))


def test_must_ask_example():
    for item in yaml.safe_load(_block("- key:")):
        MustAskItem.model_validate(item)


def test_timelines_example():
    tl = Timelines.model_validate(yaml.safe_load(_block("patients:")))
    assert tl.patients[0].expected[0].label is True


def test_waiver_example():
    item = yaml.safe_load(_block("- mutant:"))[0]
    assert item["mutant"] and item["reason"]


@pytest.mark.demo_data
def test_aces_example_runs_on_demo():
    cfg = _block("predicates:")
    load_config(cfg)
    res = run_aces(cfg, "demo")
    assert res["ok"] and res["n_rows"] > 0 and 0 < res["n_positive"] < res["n_rows"]


def test_flow_style_has_trap_is_real():
    from clinforma.tools.aces_runner import AcesError

    cfg = yaml.safe_load(_block("predicates:"))
    cfg["windows"]["target"]["has"] = None
    text = yaml.safe_dump(cfg, sort_keys=False).replace("has: null", "has: {death: (None, 0)}")
    with pytest.raises(AcesError, match="Invalid constraint format"):
        load_config(text)
