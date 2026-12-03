"""The simulated user (brief §5.5): deterministic, evaluation only.

A question about decision point K gets the one-sentence ``note`` of the matching
``hidden_spec.yaml`` field (keys matched with ``spec.match_key``, aliases included).
Anything the hidden spec does not settle gets "No preference; use the usual definition."
It never volunteers other details. Every question -> key -> answer is logged.
"""

from __future__ import annotations

from clinforma.agents.questions import NO_PREFERENCE
from clinforma.agents.schemas import QuestionDraft
from clinforma.spec import HiddenSpec, match_key


class SimulatedUser:
    def __init__(self, hidden: HiddenSpec):
        self.hidden = hidden
        self.log: list[dict] = []

    def ask(self, question: QuestionDraft) -> str:
        matched = match_key(question.key, self.hidden.aliases())
        answer = self.hidden.fields[matched].note if matched else NO_PREFERENCE
        self.log.append({"key": question.key, "matched_key": matched, "question": question.question, "answer": answer})
        return answer
