"""Guard: the single-agent baseline's inputs stay byte-identical to r3's base (7ea88b7) while the multi-agent systems
change (r3 P1, the decision catalogue). The hashes were computed at 7ea88b7; a failure here means a change reached
the single agent's prompt files, its decision-point key text, or the schemas of what it reads and returns."""

import hashlib
import json

import pytest

from clinforma import prompts
from clinforma.agents.schemas import AuditPatient, FieldValue, NotAsked, QuestionDraft, SingleAgentFinal

PROMPT_FILES = {
    "single_agent": "9f80184c4f1e878f33302869a4b8a4409436121a5988b8ce17c683b705ac26a8",
    "aces_guide": "92f65a9eac7ee9c54554121fd59ec2b85a94b5b7d22732c737f563c58eb5d56d",
    "data_guide": "950326f7760693803857e7347ce8e7ec91a35299db4ec67e254b920054004e11",
}
SCHEMAS = {
    SingleAgentFinal: "3c341b2b67bfd2b39366a68b4c19104ed98aafe49b79400c2685a43a44f2e6f6",
    QuestionDraft: "39cecfd9066ea0c919055e611fffb735082290c0158ca7ed83225864c805206a",
    NotAsked: "3934824ab094b71487a7e1c02fc96900d15aeac4fe50ac643043c9a95f336e12",
    FieldValue: "8290a295ed7778181c31c4dc651ef6df06bad6cb811a6c4ee0e74686097bba89",
    AuditPatient: "e1bf1630b0e0ff9a95f43d9a41bf12c01c2d4a840058e48c271a1ef7a04499e3",
}
KEYS_TEXT = "6cc21e8ed6bd951132af01fd85ac92d312e9ad4e85e0fec650955e337f809e1b"
# the knowledge-matched ablation arm (single agent + every specialist note) copies the planner checklist and the notes
SPECIALIST_NOTES = "5414e9f962026c25f5267e3990332a558e772dc7036a36417723a09c7aa6ded4"


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@pytest.mark.parametrize("name", sorted(PROMPT_FILES))
def test_single_agent_prompt_files_are_unchanged(name):
    assert hashlib.sha256((prompts.PROMPT_DIR / f"{name}.md").read_bytes()).hexdigest() == PROMPT_FILES[name]


def test_the_decision_point_key_text_is_unchanged():
    assert _sha(prompts.keys_text()) == KEYS_TEXT


@pytest.mark.parametrize("model", list(SCHEMAS), ids=lambda m: m.__name__)
def test_the_single_agent_schemas_are_unchanged(model):
    assert _sha(json.dumps(model.model_json_schema(), sort_keys=True)) == SCHEMAS[model]


def test_the_ablation_notes_are_unchanged():
    assert _sha(prompts.specialist_notes()) == SPECIALIST_NOTES
