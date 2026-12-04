"""Auditor v2: the wave's flow after v1 (plan §2, §8). ACES and the guards are faked; the LLM is a FakeBackend.

Only ``wave.run_wave`` (steps 3-11) runs here, on a state as v1 leaves it. The real implementer node runs on the
shadow context, so its configs must never reach the real state unless a repair is accepted.
"""

import json
import re
from collections import Counter

import pytest

from clinforma.agents.questions import QuestionDesk
from clinforma.agents.schemas import AuditPatient
from clinforma.agents.toolkit import Context
from clinforma.audit import AuditReport, PatientResult
from clinforma.llm import (Budget, BudgetExceeded, FakeBackend, LLMClient, LLMConfig, LLMError, SpendCapReached,
                           Usage)
from clinforma.spec import FieldSource, FieldStatus, TaskSpec
from clinforma.state import Caps, RunState
from clinforma.trace import Trace, read_trace
from clinforma.variants.audit_v2 import wave as W
from tests.test_audit_v2_rules import B, HA, HD, KC, LAB, events, good_at_end

E0, E1 = "2150-01-15 10:00", "2150-01-16 10:00"
HOLD = [[], [(E0, False)], [(E0, False)], [(E0, False)]]           # every good_at_end patient holds
FAIL1 = [[], [], [(E0, False)], [(E0, False)]]                      # patient 1 (the handover) loses its sample
FAIL13 = [[], [], [(E0, False)], [(E0, False), (E1, False)]]        # ... and patient 3 gets a second sample
DEMO = Counter({(10001, "2150-01-15 10:00", True): 2, (10002, "2150-02-01 10:00", False): 1})
FIRST = [AuditPatient(probes=["cohort.sampling"], note="a tidy first stay",
                      events=events(B, ("2150-01-10 08:00", HA), ("2150-01-15 10:00", HD), ("2150-03-01 08:00", LAB)),
                      expected=[{"prediction_time": "2150-01-15 10:00", "label": False}])]
WAVE_KEYS = {"outcome", "reason", "v1_stopped", "v1_final_sha", "fresh_calls_before_wave", "tokens_before", "tokens",
             "rounds_left", "rules", "n_patients", "failing", "verdicts", "attempts", "accepted_sha"}


class FakeTools:
    def __init__(self, broken=()):
        self.broken = set(broken)
        self.calls = []

    def call(self, name, args):
        self.calls.append((name, args))
        assert name == "run_aces" and args["dataset"] == "demo", name
        if args["config_yaml"] in self.broken:
            return {"ok": False, "error": "boom"}
        return {"ok": True, "n_rows": 3, "n_positive": 2, "n_subjects": 2, "rows": []}


class NoUser:
    def ask(self, q):
        raise AssertionError("the wave never asks the user")


class Script:
    """Answers the wave's calls: the writer, the review and the implementer (a list of configs or exceptions)."""

    def __init__(self, writer=None, review="config_bug", impl=()):
        self.writer = good_at_end() if writer is None else writer
        self.review = review
        self.impl = list(impl)
        self.seen = []

    def __call__(self, system, prompt, schema):
        title = schema.get("title")
        self.seen.append((title, prompt))
        if title == "RecordAuditOut":
            return self.writer
        if title == "WaveReviewOut":
            if not isinstance(self.review, str):
                return self.review
            idx = [int(i) for i in re.findall(r"^## Patient #(\d+)", prompt, re.M)]
            return {"verdicts": [{"patient": i, "verdict": self.review, "key": "cohort.sampling",
                                  "reason": "the first stay keeps its sample"} for i in idx]}
        if title == "ImplementerOut":
            out = self.impl.pop(0)
            return out if isinstance(out, Exception) else {"config_yaml": out, "notes": ""}
        raise AssertionError(f"unexpected call {title}")

    def titles(self):
        return [t for t, _ in self.seen]

    def prompts(self, title):
        return [p for t, p in self.seen if t == title]


class Fakes:
    """ACES on record patients (rows per config), g1 (first-wave pass per config) and the demo rows per config."""

    def __init__(self):
        self.rows = {"v1": FAIL1}
        self.g1 = {}
        self.demo = {}

    def audit_records(self, ctx, config, pats):
        rows = self.rows.get(config, HOLD)
        if rows == "error":
            return AuditReport(ok=False, error="config failed on the test patients: boom", n_patients=len(pats))
        res = [PatientResult(index=i, subject_id=W.RECORD_ID_BASE + i, passed=True, actual=rows[i])
               for i in range(len(pats))]
        return AuditReport(ok=True, n_patients=len(pats), n_passed=len(pats), results=res)

    def run_audit(self, config, patients, tools, base_id=None):
        ok = self.g1.get(config, True)
        res = [PatientResult(index=i, subject_id=9_800_001 + i, passed=ok) for i in range(len(patients))]
        return AuditReport(ok=True, n_patients=len(patients), n_passed=len(patients) if ok else 0, results=res)

    def demo_rows(self, ctx, config):
        return self.demo.get(config, DEMO)


@pytest.fixture
def fake(monkeypatch):
    f = Fakes()
    monkeypatch.setattr(W, "known_codes", lambda: KC)
    monkeypatch.setattr(W, "audit_records", f.audit_records)
    monkeypatch.setattr(W, "run_audit", f.run_audit)
    monkeypatch.setattr(W, "demo_rows", f.demo_rows)
    return f


def make_ctx(tmp_path, script, *, stopped="audit_pass", repair_rounds=0, used=0, first=FIRST, broken=(),
             spec_value="only the first hospital admission; predicted at its discharge"):
    trace = Trace(tmp_path)
    budget = Budget(600_000)
    if used:
        budget.add("planner", Usage(used, 0, 1))
    llm = LLMClient(LLMConfig(provider="fake", model="fake"), budget=budget, trace=trace, use_cache=False,
                    backend=FakeBackend(script), cache_scope="adaptive")
    spec = TaskSpec(request="Predict 30-day readmission.")
    spec.set("cohort.sampling", spec_value, status=FieldStatus.CONFIRMED, source=FieldSource.USER, decided_by="user")
    state = RunState(run_id="t", system="adaptive", request="Predict 30-day readmission.", spec=spec,
                     final_config="v1", pre_audit_config="v1", stopped=stopped, repair_rounds=repair_rounds,
                     audit_patients=[p.model_copy(deep=True) for p in first], meta={"prompts": {"team": "abc"}})
    state.add_config("v1", "implementer", "draft", demo={"ok": True, "rows": 3})
    state.audit_reports.append(AuditReport(ok=True, n_patients=len(first), n_passed=len(first)))
    desk = QuestionDesk(NoUser(), 4, known_codes=KC, trace=trace)
    return Context(llm=llm, tools=FakeTools(broken), desk=desk, trace=trace, caps=Caps(), state=state, run_dir=tmp_path)


FROZEN_FIELDS = ("status", "stopped", "repair_rounds", "audit_reports", "audit_patients", "pre_audit_config", "spec",
                 "questions", "rejected_questions", "triage", "nodes", "error")


def snapshot(state):
    return {k: json.dumps(getattr(state, k), default=lambda o: o.model_dump(mode="json")) for k in FROZEN_FIELDS}


def wave_of(ctx):
    return ctx.state.meta["auditor"]["wave"]


def detail(tmp_path):
    return json.loads((tmp_path / W.DETAIL_FILE).read_text())


def kinds(tmp_path):
    return [r["kind"] for r in read_trace(tmp_path)]


def test_a_clean_wave_changes_nothing(tmp_path, fake):
    fake.rows["v1"] = HOLD
    script = Script()
    ctx = make_ctx(tmp_path, script)
    before = snapshot(ctx.state)
    W.run_wave(ctx)
    w = wave_of(ctx)
    assert w["outcome"] == "clean" and w["failing"] == [] and w["n_patients"] == 4 and w["attempts"] == []
    assert w["rules"] == {"A": True, "B": False, "C": True} and w["rounds_left"] == 3
    assert script.titles() == ["RecordAuditOut"]
    assert ctx.state.final_config == "v1" and len(ctx.state.configs) == 1 and snapshot(ctx.state) == before
    k = kinds(tmp_path)
    assert [x for x in k if x.startswith("audit_wave")] == ["audit_wave", "audit_wave_write", "audit_wave_check",
                                                            "audit_wave_end"]
    assert not {"audit", "review", "node", "question", "answer"} & set(k)
    assert (tmp_path / "state.json").exists() and json.loads((tmp_path / "state.json").read_text())["meta"]["auditor"]


def test_the_writer_sees_the_spec_and_the_facts(tmp_path, fake):
    script = Script()
    ctx = make_ctx(tmp_path, script)
    fake.rows["v1"] = HOLD
    W.run_wave(ctx)
    [prompt] = script.prompts("RecordAuditOut")
    assert prompt.startswith("# Request\nPredict 30-day readmission.\n\n# Spec\n")
    assert prompt.endswith("# Facts from the team's other test patients (computed by code)\n"
                           "- 1 patients with 1 expected rows; the config passed all of them.\n"
                           "- Where prediction times sit: at a hospital end record (1 row).\n"
                           "- Rows for more than one stay of one patient: none.")
    system = next(r["text"] for r in read_trace(tmp_path) if r["kind"] == "system_prompt")
    assert "# Your role: auditor (irregular records)" in system and "# Record rules" in system
    assert "ACES" not in W.load("writer") and W.writer_system() == system


def test_a_config_bug_repair_is_accepted(tmp_path, fake):
    script = Script(impl=["cand1"])
    ctx = make_ctx(tmp_path, script)
    before = snapshot(ctx.state)
    W.run_wave(ctx)
    w = wave_of(ctx)
    assert w["outcome"] == "repaired" and w["failing"] == [1] and w["verdicts"] == {"1": "config_bug"}
    assert w["attempts"] == [{"n": 1, "base_sha": W.config_sha("v1"), "candidate_sha": W.config_sha("cand1"),
                              "demo_ok": True, "g1": True, "g2": True, "g3": True, "accepted": True}]
    assert w["accepted_sha"] == W.config_sha("cand1") and set(w) == WAVE_KEYS
    st = ctx.state
    assert st.final_config == "cand1" and [c.yaml for c in st.configs] == ["v1", "cand1"]
    assert (st.configs[-1].by, st.configs[-1].reason, st.configs[-1].demo["ok"]) == ("implementer", "repair", True)
    assert st.configs[-1].audit is not None and st.configs[-1].audit.all_passed
    assert snapshot(st) == before
    assert ctx.desk.asked == [] and st.spec.fields["cohort.sampling"].source == FieldSource.USER
    [problem] = [p for p in script.prompts("ImplementerOut")]
    assert "# Your current config\n```yaml\nv1\n```\n\n# Problem\n" + W.PROBLEM_HEAD in problem
    assert W.load("rules") in problem and problem.rstrip().endswith(W.PROBLEM_TAIL)
    assert "## Patient #1 (rule C, hospital stay, admitted_at_discharge_minute; tests: cohort.sampling)" in problem
    assert "  states: a sample at 2150-01-15 10:00\n  the config produced: no rows\n" in problem
    assert "  auditor: cohort.sampling: the first stay keeps its sample" in problem
    assert "## Patient #0" not in problem and "## Patient #2" not in problem
    review = script.prompts("WaveReviewOut")[0]
    assert "# Failing irregular-record patients\n## Patient #1 " in review and "## Patient #2" not in review
    d = detail(tmp_path)
    assert set(d) >= {"wave", "facts", "writer", "rows", "verdict_reasons", "problems", "candidates", "guards",
                      "errors", "stays_match"}
    assert d["candidates"] == {W.config_sha("cand1"): "cand1"} and d["problems"] == [problem.split("# Problem\n")[1]]
    assert d["rows"]["v1"]["1"] == [] and d["verdict_reasons"]["1"]["verdict"] == "config_bug"
    assert d["guards"][0]["g3_failing"] == [] and d["guards"][0]["demo_rows_v1"] == 3
    # the implementer's draft-time trace events are still there, after the marker
    k = kinds(tmp_path)
    assert k.index("config") > k.index("audit_wave") and k[-1] == "audit_wave_end"


def test_every_patient_dropped(tmp_path, fake):
    script = Script(review="drop")
    ctx = make_ctx(tmp_path, script)
    W.run_wave(ctx)
    assert wave_of(ctx)["outcome"] == "all_dropped" and wave_of(ctx)["verdicts"] == {"1": "drop"}
    assert "ImplementerOut" not in script.titles() and ctx.state.final_config == "v1"


@pytest.mark.parametrize("guard", ["g1", "g2", "demo"])
def test_a_rejected_repair_restarts_from_the_base(tmp_path, fake, guard):
    impl = ["c1a", "c1b", "c1c", "c2"] if guard == "demo" else ["c1", "c2"]
    script = Script(impl=impl)
    ctx = make_ctx(tmp_path, script, broken={"c1a", "c1b", "c1c"})
    if guard == "g1":
        fake.g1["c1"] = False
    if guard == "g2":
        fake.demo["c1"] = Counter({(10001, "2150-01-15 10:00", True): 1})
    W.run_wave(ctx)
    w = wave_of(ctx)
    first = w["attempts"][0]
    assert (first["demo_ok"], first["g1"], first["g2"], first["accepted"]) == {
        "g1": (True, False, True, False), "g2": (True, True, False, False), "demo": (False, True, True, False)}[guard]
    assert w["outcome"] == "repaired" and w["attempts"][1]["base_sha"] == W.config_sha("v1")
    assert ctx.state.final_config == "c2" and [c.yaml for c in ctx.state.configs] == ["v1", "c2"]
    last = script.prompts("ImplementerOut")[-1]
    assert "# Your current config\n```yaml\nv1\n```" in last
    why = {"g1": "the team's other test patients #0 now fail", "g2": "the demo rows changed (3 before, 1 after)",
           "demo": "it does not run on the demo data"}[guard]
    assert last.rstrip().endswith(f"Your previous repair was not used: {why}. Start again from this config.")


def test_a_partial_repair_continues_from_the_candidate(tmp_path, fake):
    fake.rows.update({"v1": FAIL13, "c1": FAIL1})
    script = Script(impl=["c1", "c2"])
    ctx = make_ctx(tmp_path, script)
    W.run_wave(ctx)
    w = wave_of(ctx)
    assert w["failing"] == [1, 3] and [a["g3"] for a in w["attempts"]] == [False, True]
    assert w["attempts"][1]["base_sha"] == W.config_sha("c1") and w["outcome"] == "repaired"
    first, second = script.prompts("ImplementerOut")
    assert "## Patient #1 " in first and "## Patient #3 " in first
    assert "# Your current config\n```yaml\nc1\n```" in second and second.rstrip().endswith(W.PARTIAL_NOTE)
    assert "## Patient #1 " in second and "## Patient #3 " not in second
    assert detail(tmp_path)["guards"][0]["g3_failing"] == [1]


def test_attempts_are_limited_by_the_rounds_left(tmp_path, fake):
    fake.rows["c1"] = FAIL1
    script = Script(impl=["c1"])
    ctx = make_ctx(tmp_path, script, repair_rounds=2)
    W.run_wave(ctx)
    w = wave_of(ctx)
    assert w["rounds_left"] == 1 and len(w["attempts"]) == 1 and w["outcome"] == "not_repaired"
    assert ctx.state.final_config == "v1" and len(ctx.state.configs) == 1 and ctx.state.repair_rounds == 2


def test_the_wave_token_cap(tmp_path, fake, monkeypatch):
    monkeypatch.setattr(W, "WAVE_TOKEN_CAP", 52_000)
    script = Script(impl=["c1"])
    ctx = make_ctx(tmp_path, script)
    W.run_wave(ctx)
    assert wave_of(ctx)["outcome"] == "wave_token_cap" and "ImplementerOut" not in script.titles()


@pytest.mark.parametrize("where", ["writer", "review", "implementer"])
def test_budget_in_any_call_keeps_v1(tmp_path, fake, where):
    boom = BudgetExceeded("token cap 600000 reached")
    script = Script(writer=boom if where == "writer" else None, review=boom if where == "review" else "config_bug",
                    impl=[boom] if where == "implementer" else [])
    ctx = make_ctx(tmp_path, script)
    W.run_wave(ctx)
    assert wave_of(ctx)["outcome"] == "budget" and ctx.state.final_config == "v1" and ctx.state.stopped == "audit_pass"
    assert len(ctx.state.configs) == 1 and detail(tmp_path)["wave"]["outcome"] == "budget"
    assert kinds(tmp_path)[-1] == "audit_wave_end"


def test_llm_errors_and_crashes_keep_v1(tmp_path, fake, monkeypatch):
    ctx = make_ctx(tmp_path / "llm", Script(writer=LLMError("claude CLI error")))
    W.run_wave(ctx)
    assert wave_of(ctx)["outcome"] == "llm_error" and ctx.state.final_config == "v1"

    def broken(*a, **k):
        raise RuntimeError("bad")
    monkeypatch.setattr(W, "audit_records", broken)
    ctx = make_ctx(tmp_path / "crash", Script())
    W.run_wave(ctx)
    assert wave_of(ctx)["outcome"] == "error" and wave_of(ctx)["reason"] == "RuntimeError: bad"
    assert "Traceback" in detail(tmp_path / "crash")["errors"][0]
    assert ctx.state.final_config == "v1" and ctx.state.stopped == "audit_pass"


def test_the_spend_cap_is_raised_again(tmp_path, fake):
    ctx = make_ctx(tmp_path, Script(writer=SpendCapReached("MAX_USD")))
    with pytest.raises(SpendCapReached):
        W.run_wave(ctx)
    assert wave_of(ctx)["outcome"] == "spend_cap" and detail(tmp_path)["wave"]["outcome"] == "spend_cap"


def test_invalid_writer_and_review(tmp_path, fake):
    bad = {**good_at_end(), "rules": good_at_end()["rules"][:2]}
    script = Script(writer=bad)
    ctx = make_ctx(tmp_path / "w", script)
    W.run_wave(ctx)
    assert wave_of(ctx)["outcome"] == "writer_invalid" and script.titles() == ["RecordAuditOut"] * 3
    assert "rules: give exactly one entry for each of A, B and C" in wave_of(ctx)["reason"]
    script = Script(review={"verdicts": [{"patient": 0, "verdict": "drop", "key": "timing.gap", "reason": "r"}]})
    ctx = make_ctx(tmp_path / "r", script)
    W.run_wave(ctx)
    assert wave_of(ctx)["outcome"] == "review_invalid" and script.titles().count("WaveReviewOut") == 3
    assert "give exactly one verdict for each failing patient: [1]" in wave_of(ctx)["reason"]


@pytest.mark.parametrize("kw, reason", [
    ({"stopped": "repair_cap"}, "not_audit_pass"),
    ({"repair_rounds": 3}, "no_rounds"),
    ({"used": 450_001}, "headroom"),
    ({"spec_value": "sodium below 135 mEq/L in any lab"}, "no_stays"),
    ({"first": []}, "no_first_wave"),
])
def test_skip_reasons(tmp_path, fake, kw, reason):
    script = Script()
    ctx = make_ctx(tmp_path, script, **kw)
    W.run_wave(ctx)
    assert wave_of(ctx)["outcome"] == f"skipped:{reason}" and script.seen == []
    assert ctx.state.final_config == "v1" and kinds(tmp_path)[-1] == "audit_wave_end"


def test_the_marker_counts_fresh_calls_and_tokens_before_the_wave(tmp_path, fake):
    fake.rows["v1"] = HOLD
    ctx = make_ctx(tmp_path, Script(), used=1000)
    for cached in (False, True, False):
        ctx.trace.event("llm_call", role="planner", cached=cached)
    W.run_wave(ctx)
    w = wave_of(ctx)
    assert (w["fresh_calls_before_wave"], w["tokens_before"]) == (2, 1000)
    assert 0 < w["tokens"] == ctx.llm.budget.total.tokens - 1000
    marker = next(r for r in read_trace(tmp_path) if r["kind"] == "audit_wave")
    assert (marker["fresh_calls_before_wave"], marker["tokens_before"], marker["v1_stopped"]) == (2, 1000, "audit_pass")
    assert marker["v1_final_sha"] == W.config_sha("v1")


def test_an_aces_error_on_the_record_patients(tmp_path, fake):
    fake.rows["v1"] = "error"
    ctx = make_ctx(tmp_path, Script())
    W.run_wave(ctx)
    assert wave_of(ctx)["outcome"] == "aces_error" and ctx.state.final_config == "v1"


def test_texts():
    from clinforma.variants.audit_v2.schemas import RecordPatient
    p = RecordPatient.model_validate(good_at_end()["patients"][3])
    assert W.states_text(p) == "a sample at 2150-01-15 10:00; no sample at 2150-01-16 10:00"
    assert W.states_text(RecordPatient.model_validate(good_at_end()["patients"][0])) == "no sample at all"
    t = W.record_text(3, p, [("2150-01-15 10:00", True), ("2150-01-16 10:00", False)], "cohort.sampling: x")
    assert t.splitlines()[0] == ("## Patient #3 (rule C, hospital stay, second_discharge; tests: cohort.sampling): "
                                 "two discharges")
    assert t.splitlines()[-2:] == ["  the config produced: 2150-01-15 10:00 positive, 2150-01-16 10:00 negative",
                                   "  auditor: cohort.sampling: x"]
    ap = W.to_audit_patient(p)
    assert ap.note == "[record rule C, hospital stay, second_discharge] two discharges" and ap.expected == []
    from clinforma.eval.fullscore import config_sha
    assert W.config_sha("x: 1\n") == config_sha("x: 1\n")


# ---------------------------------------------------------------------------------------------- integration
# Local ACES on synthetic patients and the public demo; dev configs only. The values were verified on Dec 4 from
# the scratch inputs the plan names (existence_check.py, demo_guard.py, separate.py, repairs.py).

from pathlib import Path  # noqa: E402

from clinforma.paths import REPO_ROOT  # noqa: E402
from clinforma.tools.client import ToolClient  # noqa: E402
from clinforma.variants.audit_v2 import rules as R  # noqa: E402
from clinforma.variants.audit_v2.schemas import RecordPatient  # noqa: E402

FIX = REPO_ROOT / "tests" / "fixtures" / "audit_v2"
DEV = REPO_ROOT / "eval" / "tasks" / "dev"


def fixture_config(name: str) -> str:
    return (FIX / "configs" / f"{name}.yaml").read_text()


def record_patients() -> dict[str, list[RecordPatient]]:
    raw = json.loads((FIX / "record_patients.json").read_text())
    return {t: [RecordPatient.model_validate(p) for p in ps] for t, ps in raw.items()}


def separators() -> dict[str, list[AuditPatient]]:
    raw = json.loads((FIX / "separators.json").read_text())
    return {k: [AuditPatient.model_validate(p) for p in v] for k, v in raw.items()}


class _Ctx:
    def __init__(self, tools):
        self.tools = tools


@pytest.fixture(scope="module")
def tools():
    with ToolClient("local") as tc:
        yield tc


def statements(tools, config: str, ps: list[RecordPatient]) -> list[bool]:
    rep = W.audit_records(_Ctx(tools), config, [W.to_audit_patient(p) for p in ps])
    assert rep.ok, rep.error
    return [R.holds(r.actual, p) for r, p in zip(rep.results, ps)]


def rows(tools, config: str, pats: list[AuditPatient]) -> list[list]:
    rep = W.run_audit(config, pats, tools)
    assert rep.ok, rep.error
    return [r.actual for r in rep.results]


def test_the_fixture_patients_have_their_records():
    for task, ps in record_patients().items():
        for p in ps:
            assert R.has_record(p.rule, p.record, p.stay, R.timed(p.events)), (task, p.note)
    assert Path(DEV / "meds_dev_mortality_in_icu" / "reference.yaml").read_text() == fixture_config("5dc4c3798128")
    assert Path(DEV / "readmission_30d_plain" / "reference.yaml").read_text() == fixture_config("7845fb1c75e0")


@pytest.mark.demo_data
def test_record_patients_pass_the_references_and_correct_configs_and_fail_the_w3_configs(tools):
    rec = record_patients()
    for task, ps in rec.items():
        assert all(statements(tools, (DEV / task / "reference.yaml").read_text(), ps)), task
    plain, mort = rec["readmission_30d_plain"], rec["meds_dev_mortality_in_icu"]
    assert [p.rule for p in plain] == ["C", "C", "C", "A"] and [p.rule for p in mort] == ["A", "B"]
    for name in ("1f5cd3d1ad", "d84b7f1ced"):
        assert all(statements(tools, fixture_config(name), plain)), name
    assert statements(tools, fixture_config("b4117473e8"), plain) == [False, False, False, True]
    for name in ("463b832bef", "aa64d8bb4c"):
        assert statements(tools, fixture_config(name), mort) == [False, False], name


@pytest.mark.demo_data
def test_the_guards_on_known_repairs(tools):
    rec = record_patients()
    ctx = _Ctx(tools)
    # a partial patch of the readmission config fixes only the same-minute handover and keeps the 95 demo rows
    assert statements(tools, fixture_config("partial_b4117473e8"), rec["readmission_30d_plain"]) == [True, False, False, True]
    v1 = W.demo_rows(ctx, fixture_config("b4117473e8"))
    assert sum(v1.values()) == 95 and W.demo_rows(ctx, fixture_config("partial_b4117473e8")) == v1
    # the naive rule-B mortality repair loses every demo row (g2 rejects it); the full A+B repair keeps 74 identical rows
    m1 = W.demo_rows(ctx, fixture_config("463b832bef"))
    assert sum(m1.values()) == 74
    assert sum((W.demo_rows(ctx, fixture_config("naive_b_463b832bef")) or Counter()).values()) == 0
    assert W.demo_rows(ctx, fixture_config("full_ab_463b832bef")) == m1
    assert statements(tools, fixture_config("full_ab_463b832bef"), rec["meds_dev_mortality_in_icu"]) == [True, True]
    sep = separators()
    ref_m = rows(tools, fixture_config("5dc4c3798128"), sep["M"])
    assert rows(tools, fixture_config("full_ab_463b832bef"), sep["M"]) == ref_m
    assert rows(tools, fixture_config("463b832bef"), sep["M"]) != ref_m
    # the first-discharge repair of the readmission config equals the reference on R0-R4 and passes the record patients
    ref_r = rows(tools, fixture_config("7845fb1c75e0"), sep["R"])
    assert rows(tools, fixture_config("first_discharge_repair"), sep["R"]) == ref_r
    assert rows(tools, fixture_config("b4117473e8"), sep["R"]) != ref_r
    assert all(statements(tools, fixture_config("first_discharge_repair"), rec["readmission_30d_plain"]))
