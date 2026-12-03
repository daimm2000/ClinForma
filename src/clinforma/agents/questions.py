"""ask_user: the one way any system asks the user something (brief §4.3 rule 4).

Code validates every question before the user sees it and enforces the shared question cap.
A rejected question costs nothing against the cap; the reason goes back to the agent.
"""

from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel

from clinforma.agents.schemas import NotAsked, QuestionDraft
from clinforma.spec import match_key, parse_dt
from clinforma.trace import Trace

NO_PREFERENCE = "No preference; use the usual definition."


class UserChannel(Protocol):
    def ask(self, question: QuestionDraft) -> str: ...


class AskedQuestion(BaseModel):
    draft: QuestionDraft
    asked_by: str
    answer: str


class RejectedQuestion(BaseModel):
    draft: dict
    asked_by: str
    reason: str


def question_problems(q: QuestionDraft, known_codes: frozenset[str] | None = None) -> list[str]:
    """Problems with the question itself (independent of what was asked before)."""
    out = []
    a1, a2 = (s.strip().lower() for s in q.alternatives)
    if not a1 or not a2 or a1 == a2:
        out.append("the two alternatives must be different and non-empty")
    if q.outcomes[0] == q.outcomes[1]:
        out.append(f"the example patient is {q.outcomes[0]} under both alternatives, so the answer would not "
                   "change a label; pick a patient whose outcome differs, or do not ask")
    if known_codes is not None:
        unknown = sorted({e.code for e in q.patient.events if e.code not in known_codes})
        if unknown:
            out.append("example patient uses codes not in the demo vocabulary: " + ", ".join(unknown))
    return out


def user_source_problems(fields: list, answered: set[str]) -> list[str]:
    """Source 'user' is only for keys the user was asked about; an agent may not claim the user's authority (it
    would also hide a guess from the coverage rule, and stop the question about that key from being asked)."""
    bad = [f.key for f in fields if f.source == "user" and f.key not in answered]
    if not bad:
        return []
    return [f"source 'user' on {', '.join(bad)}, but the user was not asked about {'it' if len(bad) == 1 else 'them'}"
            ": use request, default or agent (a value that follows from an answer to another key is 'agent')"]


def coverage_problems(asked: list[str], not_asked: list[NotAsked], must_cover: list[str], allowance: int,
                      ask_hint: str = "ask a question") -> list[str]:
    """Every key in ``must_cover`` (open keys, and keys settled with a usual definition) needs a question or a
    ``not_asked`` reason. 'Question budget' is a reason only once ``allowance`` questions are asked: code checks
    the claim instead of trusting it."""
    out = []
    covered = set(asked) | {n.key for n in not_asked}
    missing = [k for k in dict.fromkeys(must_cover) if k not in covered]
    if missing:
        out.append(f"open keys {', '.join(missing)}: for each, {ask_hint} or list it in not_asked with the reason "
                   "no patient's label depends on it (or 'question budget')")
    budget = [n.key for n in not_asked if "budget" in n.reason.lower()]
    if budget and len(asked) < allowance:
        out.append(f"not_asked gives 'question budget' for {', '.join(budget)}, but only {len(asked)} of "
                   f"{allowance} questions are used: ask about the most label-changing of these keys, or give "
                   "for each the reason no patient's label depends on it")
    return out


class QuestionDesk:
    def __init__(self, user: UserChannel, cap: int = 4, *, known_codes: frozenset[str] | None = None,
                 trace: Trace | None = None):
        self.user = user
        self.cap = cap
        self.known_codes = known_codes
        self.trace = trace
        self.asked: list[AskedQuestion] = []
        self.rejected: list[RejectedQuestion] = []

    @property
    def remaining(self) -> int:
        return max(0, self.cap - len(self.asked))

    def asked_keys(self) -> list[str]:
        return [q.draft.key for q in self.asked]

    def problems(self, q: QuestionDraft) -> list[str]:
        out = []
        if len(self.asked) >= self.cap:
            out.append(f"the question cap ({self.cap}) is used up; decide with the usual definition")
        prior = [a.draft.key for a in self.asked]
        if q.key in prior or match_key(q.key, prior):
            out.append(f"{q.key} was already asked; use the answer you have")
        return out + question_problems(q, self.known_codes)

    def ask(self, q: QuestionDraft, asked_by: str) -> tuple[str | None, str | None]:
        """Returns (answer, None) or (None, rejection reason)."""
        problems = self.problems(q)
        if problems:
            reason = "; ".join(problems)
            self.rejected.append(RejectedQuestion(draft=q.model_dump(), asked_by=asked_by, reason=reason))
            if self.trace:
                self.trace.event("question_rejected", asked_by=asked_by, key=q.key, question=q.question, reason=reason)
            return None, reason
        if self.trace:
            self.trace.event("question", asked_by=asked_by, key=q.key, question=q.model_dump())
        answer = self.user.ask(q)
        self.asked.append(AskedQuestion(draft=q, asked_by=asked_by, answer=answer))
        if self.trace:
            self.trace.event("answer", asked_by=asked_by, key=q.key, answer=answer)
        return answer, None


class ScriptedUser:
    """Answers from a fixed key -> answer map (tests, demo rehearsal)."""

    def __init__(self, answers: dict[str, str] | None = None, default: str = NO_PREFERENCE):
        self.answers = answers or {}
        self.default = default
        self.log: list[dict] = []

    def ask(self, question: QuestionDraft) -> str:
        k = match_key(question.key, list(self.answers)) if self.answers else None
        ans = self.answers[k] if k else self.default
        self.log.append({"key": question.key, "matched": k, "answer": ans})
        return ans
