import shutil
from pathlib import Path

import pytest
import yaml

from clinforma.eval.compare_refs import compare_refs
from clinforma.eval.second_reference import (SecondReference, aces_primer, decisions_text, main,
                                              write_second_reference)
from clinforma.llm import FakeBackend, LLMClient, LLMConfig, LLMValidationError
from clinforma.paths import REPO_ROOT
from clinforma.spec import HiddenSpec

DEV = REPO_ROOT / "eval" / "tasks" / "dev"
TASK = "hf_readmission_30d"


def _copy(tmp_path: Path, task: str = TASK) -> Path:
    dst = tmp_path / task
    shutil.copytree(DEV / task, dst)
    return dst


def _llm(replies) -> LLMClient:
    return LLMClient(LLMConfig(provider="fake", model="fake-model"), backend=FakeBackend(replies), use_cache=False,
                     retry_delays=())


def test_primer_is_section_4_only():
    primer = aces_primer()
    assert primer.startswith("## 4. ACES in brief")
    assert "**Traps" in primer and "index_timestamp" in primer
    assert "check_task" not in primer and "## 2. The task folder" not in primer


def test_prompt_holds_the_hidden_decisions_and_nothing_else():
    hidden = HiddenSpec.model_validate(yaml.safe_load((DEV / TASK / "hidden_spec.yaml").read_text()))
    text = decisions_text(hidden)
    for key, f in hidden.fields.items():
        assert f"`{key}`" in text and f.note in text
    request = (DEV / TASK / "request.md").read_text().strip()
    assert request not in text
    assert "subject_id" not in text and "expected" not in text        # no timelines


@pytest.mark.demo_data
def test_writes_the_config_and_never_reads_the_reference(tmp_path):
    t = _copy(tmp_path)
    reference = (t / "reference.yaml").read_text()
    (t / "reference.yaml").unlink()                                      # the tool must not need it
    (t / "timelines.yaml").unlink()
    (t / "request.md").unlink()
    llm = _llm([SecondReference(config_yaml=reference, remarks="The censoring value could mean two things.")])
    out = write_second_reference(t, llm)
    assert out == t / "reference_g.yaml"
    text = out.read_text()
    assert text.startswith("# Second reference for hf_readmission_30d: written by fake-model")
    assert "# remark: The censoring value could mean two things." in text
    assert yaml.safe_load(text) == yaml.safe_load(reference)
    call = llm.backend.calls[0]
    assert "## 4. ACES in brief" in call["system"] and "settled decisions" in call["prompt"]


@pytest.mark.demo_data
def test_a_config_aces_rejects_goes_back_to_the_model(tmp_path):
    t = _copy(tmp_path)
    good = (t / "reference.yaml").read_text()
    bad = "predicates: {}\ntrigger: nothing\nwindows: {}\n"
    llm = _llm([SecondReference(config_yaml=bad), SecondReference(config_yaml="```yaml\n" + good + "```"),
                SecondReference(config_yaml=good)])
    write_second_reference(t, llm)
    prompts = [c["prompt"] for c in llm.backend.calls]
    assert len(prompts) == 3
    assert "ACES rejected the config" in prompts[1] and "without a code fence" in prompts[2]
    assert compare_refs(t, t / "reference_g.yaml").same


@pytest.mark.demo_data
def test_gives_up_after_three_rejected_replies(tmp_path):
    t = _copy(tmp_path)
    bad = SecondReference(config_yaml="predicates: {}\ntrigger: nothing\nwindows: {}\n")
    with pytest.raises(LLMValidationError):
        write_second_reference(t, _llm([bad, bad, bad]))
    assert not (t / "reference_g.yaml").exists()


@pytest.mark.demo_data
def test_cli_keeps_existing_files_and_reports_failures(tmp_path, capsys):
    a, b = _copy(tmp_path / "a"), _copy(tmp_path / "b")
    good = (a / "reference.yaml").read_text()
    (a / "reference_g.yaml").write_text("kept\n")
    (b / "hidden_spec.yaml").write_text("task_id: b\nfields: {not a key: {value: 1, note: nope}}\n")
    llm = _llm([SecondReference(config_yaml=good)])
    assert main([str(a), str(b)], llm=llm) == 1
    out = capsys.readouterr().out
    assert "reference_g.yaml exists, kept" in out and "FAILED: ValueError" in out
    assert (a / "reference_g.yaml").read_text() == "kept\n" and not llm.backend.calls
    assert main([str(a), "--force"], llm=llm) == 0
    assert "wrote" in capsys.readouterr().out and yaml.safe_load((a / "reference_g.yaml").read_text())


def test_never_overwrites_the_reference(tmp_path):
    t = _copy(tmp_path)
    with pytest.raises(ValueError, match="refusing to overwrite reference.yaml"):
        write_second_reference(t, _llm([]), out_name="reference.yaml")
