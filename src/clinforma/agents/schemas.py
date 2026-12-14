"""Structured objects that agents return (brief §4.3: agents exchange pydantic objects).

Times are strings 'YYYY-MM-DD HH:MM' in agent output; validators reject anything else, so the
LLM wrapper's validation retry shows the model what to fix.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator

from clinforma.spec import FIXED_KEYS, parse_dt, parse_key

SAVED_STATE = "saved_state"  # validation context key: the object is a run's saved state, loaded as the run kept it

Outcome = Literal["positive", "negative", "excluded"]
Source = Literal["request", "user", "default", "agent"]


def _check_time(v: str | None, allow_null: bool) -> str | None:
    if v is None or v == "":
        if allow_null:
            return None
        raise ValueError("time is required ('YYYY-MM-DD HH:MM')")
    parse_dt(v)
    return str(v).strip()


class TimelineEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    time: str | None = Field(description="'YYYY-MM-DD HH:MM'; null only for static codes such as GENDER//F")
    code: str = Field(description="An exact code from the demo vocabulary (check with lookup_codes)")
    value: float | None = Field(default=None, description="Numeric value for lab results and vitals, else null")

    @field_validator("time", mode="before")
    @classmethod
    def _time(cls, v):
        return _check_time(v, allow_null=True)


class ExamplePatient(BaseModel):
    """A small synthetic timeline used to make a question concrete."""
    model_config = ConfigDict(extra="forbid")
    note: str = Field(description="One sentence describing the situation")
    events: list[TimelineEvent] = Field(min_length=1)


class ExpectedLabel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prediction_time: str = Field(description="'YYYY-MM-DD HH:MM': the prediction time the config should produce")
    label: bool

    @field_validator("prediction_time", mode="before")
    @classmethod
    def _time(cls, v):
        return _check_time(v, allow_null=False)


class AuditPatient(BaseModel):
    """A synthetic test patient with the rows the config must produce for it."""
    model_config = ConfigDict(extra="forbid")
    probes: list[str] = Field(default_factory=list, description="Decision-point keys this patient tests")
    note: str = Field(description="One sentence: the situation, and why the expected rows follow from the request, the user's answers or the spec")
    events: list[TimelineEvent] = Field(min_length=1)
    expected: list[ExpectedLabel] = Field(
        description="One row per prediction time the config must produce for this patient; [] = excluded from the cohort")

    @field_validator("probes")
    @classmethod
    def _probes(cls, v: list[str]) -> list[str]:
        for k in v:
            parse_key(k)
        return v

    @field_validator("expected")
    @classmethod
    def _unique(cls, v: list[ExpectedLabel], info: ValidationInfo) -> list[ExpectedLabel]:
        # A saved run state is loaded as the run kept it (``RunState.load``): an auditor's corrected rows
        # (expectation_error) are stored unvalidated and may repeat a row that the config itself gives twice.
        if (info.context or {}).get(SAVED_STATE):
            return v
        times = [parse_dt(r.prediction_time) for r in v]
        if len(times) != len(set(times)):
            raise ValueError("expected rows must have distinct prediction times")
        return v


class QuestionDraft(BaseModel):
    """ask_user input (brief §4.3 rule 4). Code rejects it unless the two outcomes differ."""
    model_config = ConfigDict(extra="forbid")
    key: str = Field(description="The decision-point key the question settles")
    question: str = Field(description="The question, in plain language a clinician understands")
    alternatives: list[str] = Field(min_length=2, max_length=2, description="Exactly two alternatives")
    patient: ExamplePatient = Field(description="A concrete synthetic patient whose outcome depends on the answer")
    outcomes: list[Outcome] = Field(min_length=2, max_length=2,
                                    description="The patient's outcome under alternative 1 and under alternative 2 (must differ)")

    @field_validator("key")
    @classmethod
    def _key(cls, v: str) -> str:
        parse_key(v)
        return v


class FieldValue(BaseModel):
    """One decision in the spec."""
    model_config = ConfigDict(extra="forbid")
    key: str = Field(description="Decision-point key")
    value: str = Field(description="The decision in plain language, precise enough to implement: codes or regexes, "
                                   "durations, anchors, and whether each bound is inclusive")
    source: Source = Field(description="request: stated in the request; user: answered by the user; "
                                       "default: the usual definition, chosen without asking; agent: chosen from evidence")
    rationale: str = Field(default="", description="One sentence: why")
    evidence: list[str] = Field(default_factory=list, description="Codes or lookup results that support the value")

    @field_validator("key")
    @classmethod
    def _key(cls, v: str) -> str:
        parse_key(v)
        return v


class NotAsked(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(description="An open decision-point key (yours) that is not asked about")
    reason: str = Field(description="Why no patient's label or cohort membership depends on it, or 'question budget'")


class SingleAgentFinal(BaseModel):
    """What the single agent returns when it finishes."""
    model_config = ConfigDict(extra="forbid")
    spec: list[FieldValue] = Field(description="One entry per decision point that matters for this task")
    config_yaml: str = Field(description="The final ACES task config (YAML)")
    summary: str = Field(description="Two or three sentences: the cohort, prediction time and label")
    not_asked: list[NotAsked] = Field(default_factory=list,
                                      description="Every spec key with source default that you did not ask about, "
                                                  "with the reason")


# ---------------------------------------------------------------------------
# Multi-agent node outputs (fixed and adaptive systems)
# ---------------------------------------------------------------------------

NAME_RE = r"^[a-z][a-z0-9_]*$"


class KeyStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: Literal[tuple(FIXED_KEYS)] = Field(description="One of the nine fixed decision-point keys")  # type: ignore[valid-type]
    settled: bool = Field(description="True only if the request states this decision")
    stated: str = Field(default="", description="If settled: what the request says, in a few words")


class Concept(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(pattern=NAME_RE, description="lower_snake_case; becomes codes.<name>")
    description: str
    role: Literal["trigger", "inclusion", "exclusion", "outcome"]
    owner: str = Field(description="The specialist who owns it (a name from the roster)")


class SpecialistChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    specialist: str
    reason: str = Field(description="One line")


SHAPE_FIELDS = ("outcome_kind", "predicts_at_discharge", "lab_value_concepts")


def _require_shape(schema: dict) -> None:
    """The shape tags have defaults, so that triage records written before r3 still validate; the reply schema
    still requires them."""
    schema["required"] = list(dict.fromkeys([*schema.get("required", []), *SHAPE_FIELDS]))


class TriageOut(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_extra=_require_shape)
    keys: list[KeyStatus] = Field(description="Exactly one entry per fixed decision-point key (nine)")
    concepts: list[Concept] = Field(default_factory=list)
    selected: list[SpecialistChoice] = Field(description="Specialists to call, each with a reason")
    skipped: list[SpecialistChoice] = Field(description="Every other specialist, each with a reason")
    # r3: the request's shape; code picks the decision catalogue's items from it (agents/catalogue.py)
    outcome_kind: Literal["death", "readmission", "death_or_readmission", "lab", "other"] = Field(
        default="other", description="death: death alone is the outcome; readmission: a new hospital admission; "
                                     "death_or_readmission: either one; lab: a lab value beyond a cut-off; other")
    predicts_at_discharge: bool = Field(
        default=False, description="True if the prediction is made at the discharge of a stay, with the outcome "
                                   "after it")
    lab_value_concepts: list[str] = Field(
        default_factory=list, description="Names of your concepts whose outcome or criterion compares a lab value "
                                          "with a cut-off")


class TeamQuestionDraft(QuestionDraft):
    """A proposer's question (multi-agent systems only): a QuestionDraft that may answer an item of the proposer's
    checklist (r3, agents/catalogue.py). The user is asked the plain QuestionDraft."""
    item: str | None = Field(default=None, description="The id of the checklist item this question answers, if any")

    @model_validator(mode="before")
    @classmethod
    def _plain(cls, v):
        if isinstance(v, QuestionDraft) and not isinstance(v, cls):  # a plain draft (tests, older callers)
            return v.model_dump()
        return v


class SettledItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item: str = Field(description="The id of a checklist item")
    quote: str = Field(description="The request's own words that settle it, copied exactly")


class ProposalOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fields: list[FieldValue] = Field(default_factory=list, description="Your proposed value for each key you own")
    questions: list[TeamQuestionDraft] = Field(default_factory=list,
                                               description="Questions for the user, most label-changing first")
    not_asked: list[NotAsked] = Field(default_factory=list,
                                      description="Every open key you own that you do not ask about, with the reason")
    settled: list[SettledItem] = Field(default_factory=list,
                                       description="Checklist items that the request's own words settle, each with "
                                                   "those words")


class ResolvedCodeSet(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(description="The answered key, for example codes.glucose")
    codes: list[str] = Field(description="Every code that counts under the user's answer, each exactly as lookup_codes "
                                         "shows it, or an ACES regex starting with ^ that lookup_codes confirmed; "
                                         "nothing the answer leaves out")
    left_out: list[str] = Field(default_factory=list,
                                description="Codes you found that the answer leaves out, each with a few words of why")


class ResolveOut(BaseModel):
    """An owner's codes for the code sets the user answered (r2)."""
    model_config = ConfigDict(extra="forbid")
    code_sets: list[ResolvedCodeSet]


class KeptCheck(BaseModel):
    """A code check the implementer leaves as it is, with the words that require it (r3)."""
    model_config = ConfigDict(extra="forbid")
    check: str = Field(description="The predicate or window the check names")
    quote: str = Field(description="The words of the request or of a user's answer that require it, copied exactly")


class ImplementerOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    config_yaml: str = Field(description="The complete ACES task config (YAML)")
    notes: str = Field(default="", description="How the non-obvious fields are implemented, or what changed")
    kept: list[KeptCheck] = Field(default_factory=list,
                                  description="Code checks of your config that you leave as they are, each with the "
                                              "words of the request or of an answer that require it")


class AuditorOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    patients: list[AuditPatient] = Field(min_length=4, max_length=16)


class Verdict(BaseModel):
    model_config = ConfigDict(extra="forbid")
    patient: int = Field(description="Index (#) of the failing patient")
    category: Literal["config_bug", "spec_ambiguity", "expectation_error"]
    key: str = Field(description="The decision-point key at fault")
    explanation: str
    corrected_expected: list[ExpectedLabel] | None = Field(
        default=None, description="For expectation_error: the rows the spec actually implies ([] = excluded)")

    @field_validator("key")
    @classmethod
    def _key(cls, v: str) -> str:
        parse_key(v)
        return v


class AuditReviewOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    verdicts: list[Verdict] = Field(description="One verdict per failing patient")


class ReviewIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str | None = Field(default=None, description="The decision-point key the problem violates, if any")
    problem: str


class ReviewOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    issues: list[ReviewIssue] = Field(default_factory=list, description="Concrete problems; [] if none")


# ---------------------------------------------------------------------------
# The `single-aligned` ablation arm (agents/single_aligned.py): the single agent with the multi-agent systems'
# general improvements. The plain single agent's schemas above are unchanged (tests/test_single_unchanged.py).
# ---------------------------------------------------------------------------

class ShapeConcept(BaseModel):
    """A triage concept without an owner: the single agent owns every field."""
    model_config = ConfigDict(extra="forbid")
    name: str = Field(pattern=NAME_RE, description="lower_snake_case; becomes codes.<name>")
    description: str
    role: Literal["trigger", "inclusion", "exclusion", "outcome"]


class ShapeOut(BaseModel):
    """The request's shape, tagged as triage tags it (TriageOut's shape fields); code picks the decision catalogue's
    items from it (agents/catalogue.py)."""
    model_config = ConfigDict(extra="forbid")
    concepts: list[ShapeConcept] = Field(default_factory=list)
    outcome_kind: Literal["death", "readmission", "death_or_readmission", "lab", "other"] = Field(
        description=TriageOut.model_fields["outcome_kind"].description)
    predicts_at_discharge: bool = Field(description=TriageOut.model_fields["predicts_at_discharge"].description)
    lab_value_concepts: list[str] = Field(description=TriageOut.model_fields["lab_value_concepts"].description)


class SingleAlignedFinal(SingleAgentFinal):
    """What the single agent of the `single-aligned` arm returns: the plain single agent's final, plus the checklist
    items the request settles (as a proposer's ``settled``) and the code checks it keeps (as the implementer's
    ``kept``)."""
    settled: list[SettledItem] = Field(default_factory=list,
                                       description="Checklist items that the request's own words settle, each with "
                                                   "those words")
    kept: list[KeptCheck] = Field(default_factory=list,
                                  description="Code checks of your config that you leave as they are, each with the "
                                              "words of the request or of an answer that require it")


# ---------------------------------------------------------------------------
# r5 (adaptive graph only): the auditor's review of the spec against the request's own words, before the config is
# written and before the test patients (agents/critique.py). The schemas above, which the single agent and the
# fixed workflow use, are unchanged.
# ---------------------------------------------------------------------------

CritiqueKind = Literal["misread", "wrong_concept", "unsupported_addition", "proxy", "missing"]


class CriterionWords(BaseModel):
    """One criterion of the request or of a user's answer, in its own words, with the parts that limit it."""
    model_config = ConfigDict(extra="forbid")
    quote: str = Field(description="The exact words of the request or of one answer, copied (not paraphrased): one "
                                   "criterion with its qualifiers")
    qualifiers: list[str] = Field(default_factory=list,
                                  description="Each part of the quote that limits it, copied exactly: a time bound "
                                              "and what it is measured from, after or before, more than, at least, "
                                              "only, any, every, including or excluding, a number with its unit, a "
                                              "pointing phrase; [] if nothing limits it")


class CriteriaOut(BaseModel):
    """The auditor's own reading of the request and the answers, before it sees the spec."""
    model_config = ConfigDict(extra="forbid")
    criteria: list[CriterionWords] = Field(max_length=14, description="The criteria of the request and of the "
                                                                      "answers, clause by clause, in their words")


WordsRow = Literal["no row", "label 0", "label 1"]
SpecRow = Literal["no row", "label 0", "label 1", "a row at another time"]


class QualifierTest(BaseModel):
    """One patient that tells keeping a qualifier from dropping it, and the row its prediction gets each way."""
    model_config = ConfigDict(extra="forbid")
    patient: str = Field(description="One sentence with times: a patient just past the qualifier's limit, on the "
                                     "side where leaving the qualifier out changes the row")
    words: WordsRow = Field(description="The row the words, the qualifier included, give the prediction it decides")
    without: SpecRow = Field(description="The row that prediction gets from the criterion's words with only this "
                                         "qualifier taken out (`without (j)` under the criterion); it must differ "
                                         "from `words`")
    spec: SpecRow = Field(description="The row the spec's fields give it, read literally, as the implementer reads "
                                      "them without the request")


class CriterionCheck(BaseModel):
    """How the spec's fields implement one criterion, qualifier by qualifier."""
    model_config = ConfigDict(extra="forbid")
    criterion: int = Field(description="The criterion's number (C1 is 1)")
    keys: list[str] = Field(default_factory=list, description="The spec fields that implement it ([] if none)")
    tests: list[QualifierTest] = Field(default_factory=list,
                                       description="One per qualifier of the criterion, in order")
    how: str = Field(description="One sentence: where the fields keep the qualifiers, or which one they drop, "
                                 "measure from another point, widen or narrow")


class CritiqueFinding(BaseModel):
    """A spec field that does not follow the request's or an answer's words."""
    model_config = ConfigDict(extra="forbid")
    key: str = Field(description="The spec field at fault (for `missing`: the key that should hold the criterion)")
    kind: CritiqueKind
    quote: str = Field(description="unsupported_addition: the field's own words that add it; any other kind: the "
                                   "exact words of the request or of an answer that the field contradicts, drops or "
                                   "replaces")
    problem: str = Field(description="One sentence: which patient gets other rows than the words imply, and why")
    fix: str = Field(description="The value the words imply, as precise as the field (anchor, duration, whether "
                                 "each bound is inclusive); for an unsupported addition, the usual definition")

    @field_validator("key")
    @classmethod
    def _key(cls, v: str) -> str:
        parse_key(v)
        return v


class CritiqueOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    checks: list[CriterionCheck] = Field(description="One check per criterion, C1 first")
    findings: list[CritiqueFinding] = Field(default_factory=list,
                                            description="Spec fields that do not follow the words; [] if none")


class KeptField(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(description="A field named in the review that you keep as it is")
    reason: str = Field(description="The words of the request or of an answer that support the field as it is, or "
                                    "why the review's reading does not hold")


class RevisionOut(BaseModel):
    """An owner's reply to the auditor's review of its fields."""
    model_config = ConfigDict(extra="forbid")
    fields: list[FieldValue] = Field(default_factory=list,
                                     description="Each reviewed field you revise, with its whole new value")
    kept: list[KeptField] = Field(default_factory=list, description="Each reviewed field you keep, with the reason")
    questions: list[QuestionDraft] = Field(
        default_factory=list, description="Only where the request and the answers leave both readings open and the "
                                          "rows differ: a question about that field (code asks one only if a slot "
                                          "is left)")


class AuditPatientR5(AuditPatient):
    """A test patient that also names the criteria from the review that it tests."""
    criteria: list[int] = Field(default_factory=list,
                                description="The numbers of the review's criteria this patient tests")


class AuditorOutR5(BaseModel):
    model_config = ConfigDict(extra="forbid")
    patients: list[AuditPatientR5] = Field(min_length=4, max_length=16)


# ---------------------------------------------------------------------------
# r6 step B: two independent reviews of the final config and one revision the implementer judges (adaptive graph
# only; agents/config_review.py), after the B2 design of the teammate's SQL_multiagent.
# ---------------------------------------------------------------------------

ReviewSource = Literal["request", "answer", "spec", "conventions", "guide"]


class ConfigIssue(BaseModel):
    """A defect a reviewer can show: a synthetic patient on whom the current config gives other rows than words of
    a citable source imply."""
    model_config = ConfigDict(extra="forbid")
    issue: str = Field(description="Why the CURRENT config gives the patient other rows than the quoted words imply")
    source: ReviewSource = Field(description="Where the quote is: request, answer (a user's answer), spec, "
                                             "conventions (the team conventions) or guide (the ACES and data "
                                             "references)")
    quote: str = Field(description="Words of that source that the current config violates, copied exactly "
                                   "(at least three words)")
    proposed_action: str = Field(description="The change to the config, in one sentence (no YAML)")
    patient: AuditPatient = Field(description="A short synthetic patient on whom the current config and the quoted "
                                              "words disagree; `expected`: the rows the quoted words imply")


class ConfigReviewOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    issues: list[ConfigIssue] = Field(default_factory=list, max_length=3,
                                      description="At most three demonstrated defects, the most consequential "
                                                  "first; [] if the config follows its sources")


class IssueDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    issue: int = Field(description="The issue's number")
    decision: Literal["applied", "rejected"]
    reason: str = Field(description="One sentence: the words that require the change, or why the issue does not hold")


class ConfigRevisionOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decisions: list[IssueDecision] = Field(description="One decision per issue")
    config_yaml: str = Field(description="The complete ACES task config: revised for the applied issues only, or "
                                         "unchanged when every issue is rejected")
    notes: str = Field(default="", description="What changed and why")
