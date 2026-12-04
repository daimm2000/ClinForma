import dataclasses
import json
import shutil
from datetime import datetime
from pathlib import Path

import polars as pl
import pytest
import yaml

from clinforma.agents.profiles import load_profiles
from clinforma.agents.questions import NO_PREFERENCE, AskedQuestion, RejectedQuestion
from clinforma.agents.schemas import AuditPatient, QuestionDraft
from clinforma.audit import AuditReport
from clinforma.eval.check_task import load_task
from clinforma.eval.mutation import mutants
from clinforma.eval.scorer import (
    SPECIALIST_ROLE,
    Score,
    _cache_fields,
    cache_use,
    clarification,
    evaluate_config,
    first_audited_config,
    informative_answers,
    n_specialists,
    prepare,
    question_credit,
    received_in_answers,
    role_tokens,
    Span,
    same_minute_spans,
    same_minute_subjects,
    score_run,
    trace_file,
    without_spans,
)
from clinforma.llm import FakeBackend, LLMClient, LLMConfig, TransientLLMError
from clinforma.paths import REPO_ROOT
from clinforma.spec import TaskSpec
from clinforma.state import ConfigVersion, RunState
from clinforma.trace import Trace
from tests.test_audit import hidden_as_audit

DEV = REPO_ROOT / "eval" / "tasks" / "dev"
HF = DEV / "hf_readmission_30d"
SAME_MINUTE = 10002930          # the public demo subject of finding CV1


def asked(key):
    d = QuestionDraft(key=key, question="?", alternatives=["a", "b"],
                      patient={"note": "n", "events": [{"time": "2170-01-01 00:00", "code": "MEDS_BIRTH"}]},
                      outcomes=["positive", "negative"])
    return AskedQuestion(draft=d, asked_by="planner", answer="x")


def state(task, config, **kw):
    kw.setdefault("status", "done")
    return RunState(run_id="r1", system="single", request=task.request, task_id=task.task_id,
                    spec=TaskSpec(request=task.request), final_config=config, **kw)


@pytest.fixture(scope="module")
def task():
    return load_task(HF)


@pytest.fixture(scope="module")
def wrong_config(task):
    # the day-30 boundary flip changes a hidden patient's label
    m = next(m for m in mutants(task.reference_yaml) if m.id.startswith("flip_inclusive:windows.target.end_inclusive"))
    return m.yaml


@pytest.mark.demo_data
def test_reference_is_correct(task):
    s = score_run(task, state(task, task.reference_yaml, usage={"total": {"tokens": 10, "calls": 2}}))
    assert s.status == "correct" and s.correct and s.demo_equal and s.hidden_equal and s.jaccard == 1.0
    assert s.demo_rows == s.ref_rows > 0 and s.tokens == 10 and s.calls == 2


@pytest.mark.demo_data
def test_mutant_runs_but_wrong(task, wrong_config):
    s = score_run(task, state(task, wrong_config))
    assert s.status == "runs_but_wrong" and s.runs and not s.hidden_equal and s.hidden_failed >= 1
    assert s.details["hidden_diffs"]


@pytest.mark.demo_data
@pytest.mark.parametrize("config", [None, "predicates: {}\n"])
def test_failed(task, config):
    s = score_run(task, state(task, config))
    assert s.status == "failed" and not s.runs and s.error


@pytest.mark.demo_data
def test_audit_quality_and_repair(task, wrong_config):
    st = state(task, task.reference_yaml, pre_audit_config=wrong_config, audit_patients=hidden_as_audit(task),
               questions=[answered(k, task.hidden_spec.fields[k].note if k in task.hidden_spec.fields
                                   else NO_PREFERENCE) for k in ("outcome.boundary", "cohort.sampling")],
               rejected_questions=[RejectedQuestion(draft={}, asked_by="x", reason="same label")])
    s = score_run(task, st)
    assert s.audit_n == len(task.timelines.patients) and s.audit_agree == 1.0
    assert s.pre_audit_correct is False and s.repaired is True and s.regressed is False
    assert s.audited is True and s.pre_audit_status == "runs_but_wrong"
    assert s.n_questions == 2 and s.n_rejected == 1
    assert s.recall == pytest.approx(1 / 3) and s.precision == pytest.approx(1 / 2)
    assert s.asked_received == ["outcome.boundary"] and s.recall_one_key == pytest.approx(1 / 3)
    assert s.n_unmatched == 0 and s.n_carrier_credits == 0


def test_clarification_matching(task):
    matched, recall, precision = clarification(task, ["codes.hf", "outcome.censoring", "timing.gap"])
    assert matched["codes.hf"] == "codes.heart_failure"
    assert recall == pytest.approx(2 / 3) and precision == pytest.approx(2 / 3)
    assert clarification(task, []) == ({}, 0.0, None)


# ---------------------------------------------------------------------------
# The run's own error, and the config before the audit (findings M2, M3, M7)
# ---------------------------------------------------------------------------

@pytest.mark.demo_data
def test_run_error_is_kept_apart_from_the_config_error(task):
    why = "LLMValidationError: planner: no valid reply after 3 attempts"
    s = score_run(task, state(task, None, status="failed", stopped="error", error=why))
    assert s.error == "no config" and s.run_error == why          # `error` alone hides why the run stopped
    s = score_run(task, state(task, task.reference_yaml))
    assert s.error is None and s.run_error is None


def test_first_audited_config():
    st = RunState(run_id="r", system="fixed", request="q", spec=TaskSpec(request="q"))
    assert first_audited_config(st) is None
    could_not_run = AuditReport(ok=False, error="config failed on the test patients")
    st.configs = [ConfigVersion(version=1, yaml="draft", by="implementer"),
                  ConfigVersion(version=2, yaml="first audited", by="implementer", audit=could_not_run),
                  ConfigVersion(version=3, yaml="later", by="implementer", audit=could_not_run)]
    assert first_audited_config(st) == "first audited"
    st.pre_audit_config = "set by the system"                     # what the systems record wins
    assert first_audited_config(st) == "set by the system"


@pytest.mark.demo_data
def test_a_run_that_was_never_audited_has_its_final_config_as_its_pre_audit_config(task, wrong_config):
    # Without an audit the system returns what it had: a correct config is not a repair (finding M3).
    s = score_run(task, state(task, task.reference_yaml))
    assert s.audited is False and s.pre_audit_status == "correct"
    assert (s.pre_audit_correct, s.repaired, s.regressed) == (True, False, False)
    s = score_run(task, state(task, wrong_config))
    assert s.audited is False and s.pre_audit_status == "runs_but_wrong"
    assert (s.pre_audit_correct, s.repaired, s.regressed) == (False, False, False)
    s = score_run(task, state(task, None, status="failed", stopped="error", error="LLMError: gave up"))
    assert s.audited is False and s.pre_audit_status == "failed"
    assert (s.pre_audit_correct, s.repaired, s.regressed) == (False, False, False)


def test_a_crashed_run_is_scored_from_its_saved_state_and_counts_as_failed(task, wrong_config):
    """A run that crashed in system code before its process wrote a score (crash_system) is scored from its saved
    state: its questions and its cost as for any run, failed and not correct whatever its last config earned (plan
    §9). For a folder scored on the full data (``before_audit=False``) nothing is evaluated on the demo data, so an
    audited crashed run has no status before the audit."""
    st = state(task, task.reference_yaml, status="failed", stopped="crash", error="KeyError: 'x'",
               pre_audit_config=wrong_config, usage={"total": {"tokens": 50, "calls": 2}},
               questions=[answered("outcome.boundary", task.hidden_spec.fields["outcome.boundary"].note)])
    s = score_run(task, st, crashed=True, before_audit=False)
    assert (s.status, s.correct, s.runs) == ("failed", False, False)
    assert s.audited is True and s.pre_audit_status is None and s.pre_audit_correct is None
    assert s.recall == pytest.approx(1 / 3) and s.asked_received == ["outcome.boundary"]
    assert s.tokens == 50 and s.calls == 2 and s.run_error == "KeyError: 'x'" and s.error == "KeyError: 'x'"
    assert s.ref_rows == 0 and s.jaccard is None and s.demo_equal is None          # nothing was evaluated
    never = score_run(task, state(task, task.reference_yaml, status="failed", stopped="crash"), crashed=True,
                      before_audit=False)
    assert never.audited is False and never.pre_audit_status == "failed"          # failed before and after


@pytest.mark.demo_data
def test_a_crashed_run_keeps_the_status_of_its_first_audited_config(task, wrong_config):
    st = state(task, task.reference_yaml, status="failed", stopped="crash", pre_audit_config=wrong_config)
    s = score_run(task, st, crashed=True)
    assert (s.status, s.correct) == ("failed", False)            # its final config would be correct: not evaluated
    assert s.pre_audit_status == "runs_but_wrong" and s.pre_audit_correct is False
    assert (s.repaired, s.regressed) == (False, False)
    s = score_run(task, state(task, wrong_config, status="failed", stopped="crash",
                              pre_audit_config=task.reference_yaml), crashed=True)
    assert s.pre_audit_status == "correct" and (s.repaired, s.regressed) == (False, True)
    never = score_run(task, state(task, task.reference_yaml, status="failed", stopped="crash"), crashed=True)
    assert never.audited is False and never.pre_audit_status == "failed"


@pytest.mark.demo_data
def test_when_no_audit_round_could_run_the_first_audited_config_is_the_pre_audit_config(task, wrong_config):
    could_not_run = AuditReport(ok=False, error="config failed on the test patients", n_patients=3)
    configs = [ConfigVersion(version=1, yaml=wrong_config, by="implementer", audit=could_not_run),
               ConfigVersion(version=2, yaml=task.reference_yaml, by="implementer", audit=could_not_run)]
    s = score_run(task, state(task, task.reference_yaml, configs=configs, audit_reports=[could_not_run] * 2))
    assert s.audited is True and s.pre_audit_status == "runs_but_wrong"
    assert (s.pre_audit_correct, s.repaired, s.regressed) == (False, True, False)
    # audit reports, but no config carries one: the first audited config was not saved, so it counts as failed
    # before the audit (plan §3)
    s = score_run(task, state(task, task.reference_yaml, audit_reports=[could_not_run]))
    assert s.audited is True and s.pre_audit_status == "failed"
    assert (s.pre_audit_correct, s.repaired, s.regressed) == (False, True, False)
    s = score_run(task, state(task, wrong_config, audit_reports=[could_not_run]))
    assert (s.pre_audit_status, s.pre_audit_correct, s.repaired, s.regressed) == ("failed", False, False, False)


@pytest.mark.demo_data
def test_a_regression_is_still_scored_from_the_recorded_pre_audit_config(task, wrong_config):
    s = score_run(task, state(task, wrong_config, pre_audit_config=task.reference_yaml,
                              audit_reports=[AuditReport(ok=True, n_patients=1, n_passed=0)]))
    assert s.audited is True and s.pre_audit_status == "correct"
    assert (s.pre_audit_correct, s.repaired, s.regressed) == (True, False, True)


@pytest.mark.demo_data
def test_audit_agreement_is_missing_when_the_reference_cannot_run_on_the_audit_patients(task):
    bad = [AuditPatient(probes=[], note="n", events=[{"time": "2170-01-01 00:00", "code": "NOT_A_CODE"}], expected=[])]
    s = score_run(task, state(task, task.reference_yaml, audit_patients=bad))
    assert s.audit_n == 1 and s.audit_agree is None               # nothing was compared: that is not 0% (finding M7)


# ---------------------------------------------------------------------------
# How the questions were credited (finding CL8 and the carrier rule of eval/decisions.py)
# ---------------------------------------------------------------------------

def _icu_with_the_gap_under_two_keys(tmp_path):
    """The dev ICU task with the gap's note also filed under an exclusion key, as authors are asked to do."""
    folder = tmp_path / "meds_dev_mortality_in_icu"
    shutil.copytree(DEV / "meds_dev_mortality_in_icu", folder)
    spec = yaml.safe_load((folder / "hidden_spec.yaml").read_text())
    spec["fields"]["cohort.exclusion.early_exit"] = {
        "value": "Same decision as timing.gap", "note": spec["fields"]["timing.gap"]["note"],
        "aliases": ["early_end", "early_death"]}
    (folder / "hidden_spec.yaml").write_text(yaml.safe_dump(spec, sort_keys=False))
    return load_task(folder)


def test_question_credit_tells_exact_matches_from_carrier_credits(tmp_path):
    task = _icu_with_the_gap_under_two_keys(tmp_path)             # must-ask: timing.gap, cohort.sampling
    keys = ["cohort.exclusion.early_death_or_discharge", "cohort.sampling", "codes.vasopressors"]
    matched, recall, _ = clarification(task, keys)
    assert matched == {keys[0]: "cohort.exclusion.early_exit", keys[1]: "cohort.sampling", keys[2]: None}
    assert recall == 1.0                                          # the current rule credits the gap through its carrier
    assert question_credit(task, keys, matched) == {
        "n_unmatched": 1, "asked_received": ["timing.gap", "cohort.sampling"], "recall_one_key": 0.5,
        "n_carrier_credits": 1}
    assert question_credit(task, [], {}) == {
        "n_unmatched": 0, "asked_received": [], "recall_one_key": 0.0, "n_carrier_credits": 0}
    nothing_open = dataclasses.replace(task, must_ask=[])
    assert question_credit(nothing_open, keys, matched)["recall_one_key"] is None


def answered(key, answer):
    q = asked(key)
    return q.model_copy(update={"answer": answer})


def test_recall_is_read_from_the_answers_the_run_received(tmp_path):
    """Plan §3: a decision counts as received when an answer the run got contains its sentence."""
    task = _icu_with_the_gap_under_two_keys(tmp_path)             # must-ask: timing.gap, cohort.sampling
    gap, sampling = (task.hidden_spec.fields[k].note for k in ("timing.gap", "cohort.sampling"))
    keys = ["cohort.exclusion.early_death_or_discharge", "cohort.sampling", "codes.vasopressors"]
    informative = [gap, sampling, NO_PREFERENCE]                  # what the simulated user with the hidden spec says
    assert informative_answers(task, keys) == informative
    assert clarification(task, keys, informative) == clarification(task, keys)
    # the no-answers user: same questions, same keys matched, nothing received
    withheld = [NO_PREFERENCE] * 3
    matched, recall, precision = clarification(task, keys, withheld)
    assert matched["cohort.sampling"] == "cohort.sampling" and recall == 0.0
    assert precision == clarification(task, keys)[2] == pytest.approx(2 / 3)    # precision is about the questions
    assert question_credit(task, keys, matched, withheld) == {
        "n_unmatched": 1, "asked_received": [], "recall_one_key": 0.0, "n_carrier_credits": 0}
    # a sentence received under its own key counts for the one-key rule; one received under a carrier does not
    assert question_credit(task, keys, matched, [gap, sampling, NO_PREFERENCE]) == {
        "n_unmatched": 1, "asked_received": ["timing.gap", "cohort.sampling"], "recall_one_key": 0.5,
        "n_carrier_credits": 1}
    # the answer text decides, not the key: an answer that carries the sentence inside a longer reply counts
    longer = [NO_PREFERENCE, "Yes. " + sampling + " Thanks.", NO_PREFERENCE]
    assert question_credit(task, keys, matched, longer)["asked_received"] == ["cohort.sampling"]
    assert received_in_answers(task, [gap.upper().rstrip(".")]) == ["timing.gap"]    # case and final stop ignored
    with pytest.raises(ValueError):
        clarification(task, keys, [gap])                          # one answer per question


@pytest.mark.demo_data
def test_score_run_reads_the_logged_answers(task):
    notes = {k: f.note for k, f in task.hidden_spec.fields.items()}
    keys = [m.key for m in task.must_ask]
    told = state(task, None, questions=[answered(k, notes[k]) for k in keys])
    withheld = state(task, None, questions=[answered(k, NO_PREFERENCE) for k in keys])
    s, w = score_run(task, told), score_run(task, withheld)
    assert (s.recall, s.recall_one_key, s.asked_received, s.n_carrier_credits) == (1.0, 1.0, keys, 0)
    assert (w.recall, w.recall_one_key, w.asked_received, w.n_carrier_credits) == (0.0, 0.0, [], 0)
    assert w.asked_matched == s.asked_matched and w.precision == s.precision == 1.0 and w.n_unmatched == 0


# ---------------------------------------------------------------------------
# Tokens per role and the specialists that worked
# ---------------------------------------------------------------------------

def test_role_tokens_and_specialist_count():
    usage = {"total": {"tokens": 30, "calls": 4},
             "by_role": {"planner": {"tokens": 10, "calls": 1}, "specialist:lab": {"tokens": 12, "calls": 2},
                         "specialist:cardiology": {"tokens": 8, "calls": 1}}}
    assert role_tokens(usage) == {"planner": 10, "specialist:lab": 12, "specialist:cardiology": 8}
    assert n_specialists(usage) == 2
    assert role_tokens({}) == {} and n_specialists({}) == 0
    assert n_specialists({"by_role": {"single": {"tokens": 99, "calls": 7}}}) == 0
    # the systems meter a specialist under this prefix plus its profile name (agents/profiles.py)
    assert load_profiles() and all(p.role == SPECIALIST_ROLE + p.name for p in load_profiles().values())


# ---------------------------------------------------------------------------
# Cache use, from the run's trace (finding M8)
# ---------------------------------------------------------------------------

def write_trace(folder, records):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "trace.jsonl").write_text("".join(json.dumps(r) + "\n" for r in records))
    return folder / "trace.jsonl"


def call(key, cached, tokens, role="auditor"):
    return {"kind": "llm_call", "role": role, "cache_key": key, "cached": cached, "usage": {"tokens": tokens}}


def test_cache_use_separates_replays_within_the_run_from_replies_of_an_earlier_process(tmp_path):
    records = [{"kind": "run_start"}, call("k1", False, 100), call("k2", True, 50),
               {"kind": "llm_retry", "attempt": 1, "delay_s": 5.0}, call("k1", True, 100), call("k2", True, 50),
               call("k3", False, 7), {"kind": "run_end"}]
    use = cache_use(write_trace(tmp_path, records))
    assert (use.calls_cached, use.calls_cached_within_run, use.calls_cached_cross_run) == (3, 2, 1)
    assert use.tokens_replayed_within_run == 150 and use.llm_retries == 1 and use.replayed_by_role == {"auditor": 150}
    assert cache_use(tmp_path / "missing" / "trace.jsonl") is None and cache_use(None) is None


def test_cache_use_skips_a_broken_line_and_derives_an_identity_without_a_cache_key(tmp_path):
    def old(prompt, cached):
        return {"kind": "llm_call", "role": "auditor", "system_sha": "abc", "schema": "AuditorOut", "prompt": prompt,
                "cached": cached, "usage": {"tokens": 10}}
    odd = [["not", "a", "record"], {"kind": "llm_call", "cache_key": "k", "cached": False, "usage": None},
           {"kind": "llm_call", "cache_key": "k", "cached": True, "usage": "?"}]
    path = write_trace(tmp_path, [old("p1", False), old("p2", True), old("p1", True)] + odd)
    with path.open("a") as f:
        f.write('{"kind": "llm_call", "cached": tr')              # a line cut off by a crash
    use = cache_use(path)                                         # scoring must never fail on a trace
    assert (use.calls_cached, use.calls_cached_within_run, use.tokens_replayed_within_run) == (3, 2, 10)


def test_cache_use_reads_what_the_llm_client_writes(tmp_path):
    """The frozen client names the trace fields. A prompt repeated inside a run is served from the cache it just wrote."""
    schema = {"title": "Reply", "type": "object"}
    backend = FakeBackend([TransientLLMError("overloaded"), {"x": 1}, {"x": 2}])

    def client(run):
        return LLMClient(LLMConfig(provider="fake", model="fake"), trace=Trace(tmp_path / run),
                         cache_root=tmp_path / "cache", backend=backend, retry_delays=())

    first = client("run1")
    a = first.call_raw("auditor", "system", "prompt A", schema)   # live, after one transient failure
    first.call_raw("auditor", "system", "prompt B", schema)       # live
    first.call_raw("auditor", "system", "prompt A", schema)       # the auditor's fallback: the same prompt again
    use = cache_use(tmp_path / "run1" / "trace.jsonl")
    assert (use.calls_cached, use.calls_cached_within_run, use.calls_cached_cross_run) == (1, 1, 0)
    assert use.tokens_replayed_within_run == a.usage.tokens > 0 and use.llm_retries == 1
    assert first.budget.total.calls == 3 and len(backend.calls) == 3      # three metered calls, two replies bought

    second = client("run2")                                       # a later process with the same cache
    second.call_raw("auditor", "system", "prompt A", schema)
    second.call_raw("auditor", "system", "prompt A", schema)
    use = cache_use(tmp_path / "run2" / "trace.jsonl")
    assert (use.calls_cached, use.calls_cached_within_run, use.calls_cached_cross_run) == (2, 1, 1)
    assert use.tokens_replayed_within_run == a.usage.tokens and use.llm_retries == 0


class _Priced(FakeBackend):
    """A backend whose every reply costs 0.01 dollars at list price and 7 model seconds."""

    def call(self, *a, **k):
        reply = super().call(*a, **k)
        reply.usage.usd_list, reply.usage.seconds = 0.01, 7.0
        return reply


def test_spent_cost_leaves_out_the_replays_within_the_run_as_tokens_spent_does(tmp_path):
    """A reply replayed from the cache inside the run is metered again with its first call's price, seconds and call
    count; ``usd_list_spent``, ``calls_spent`` and ``llm_seconds_spent`` leave it out, as ``tokens_spent`` does."""
    schema = {"title": "Reply", "type": "object"}
    client = LLMClient(LLMConfig(provider="fake", model="fake"), trace=Trace(tmp_path / "run"),
                       cache_root=tmp_path / "cache", backend=_Priced([{"x": 1}, {"x": 2}]), retry_delays=())
    client.call_raw("implementer", "system", "prompt A", schema)
    client.call_raw("implementer", "system", "prompt A", schema)   # the same request again: a replay within the run
    client.call_raw("implementer", "system", "prompt B", schema)
    usage = client.budget.to_dict()
    tot = usage["total"]
    assert (tot["calls"], tot["usd_list"], tot["seconds"]) == (3, pytest.approx(0.03), pytest.approx(21.0))
    use = cache_use(tmp_path / "run" / "trace.jsonl")
    assert use.usd_replayed_within_run == pytest.approx(0.01) and use.seconds_replayed_within_run == pytest.approx(7.0)
    fields = _cache_fields(use, tot, role_tokens(usage))
    assert fields["calls_spent"] == 2
    assert fields["usd_list_spent"] == pytest.approx(0.02) and fields["llm_seconds_spent"] == pytest.approx(14.0)
    assert fields["tokens_spent"] == tot["tokens"] - use.tokens_replayed_within_run
    # without a trace the spent cost is unknown, not the metered cost
    none = _cache_fields(None, tot, role_tokens(usage))
    assert (none["calls_spent"], none["usd_list_spent"], none["llm_seconds_spent"]) == (None, None, None)


def test_trace_file_prefers_the_run_folder_and_falls_back_to_the_runs_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("CLINFORMA_RUNS_DIR", str(tmp_path / "runs"))
    st = RunState(run_id="r9", system="single", request="q", spec=TaskSpec(request="q"))
    assert trace_file(st) is None
    kept = write_trace(tmp_path / "runs" / "r9", [])
    assert trace_file(st) == kept
    st.meta["run_dir"] = str(tmp_path / "moved")                  # the folder the run wrote to is gone
    assert trace_file(st) == kept
    assert trace_file(st) != write_trace(tmp_path / "moved", []) == trace_file(st)


@pytest.mark.demo_data
def test_score_reports_cache_use_tokens_spent_and_tokens_by_role(task, tmp_path):
    write_trace(tmp_path / "run", [call("k1", False, 100), call("k1", True, 100),
                                   call("k2", True, 40, "specialist:lab")])
    usage = {"total": {"tokens": 240, "calls": 3},
             "by_role": {"auditor": {"tokens": 200, "calls": 2}, "specialist:lab": {"tokens": 40, "calls": 1}}}
    s = score_run(task, state(task, task.reference_yaml, usage=usage, meta={"run_dir": str(tmp_path / "run")}))
    assert (s.calls_cached, s.calls_cached_within_run, s.calls_cached_cross_run) == (2, 1, 1)
    assert s.tokens_replayed_within_run == 100 and s.tokens_spent == 140 and s.llm_retries == 0
    assert s.tokens_by_role == {"auditor": 200, "specialist:lab": 40} and s.n_specialists == 1
    # the auditor's replay is taken off the auditor; the specialist's reply came from an earlier process
    assert s.tokens_spent_by_role == {"auditor": 100, "specialist:lab": 40}
    assert sum(s.tokens_spent_by_role.values()) == s.tokens_spent
    assert s.calls_spent == 2 and s.usd_list_spent == 0.0 and s.llm_seconds_spent == 0.0
    # without a trace the cache use is unknown, not zero
    s = score_run(task, state(task, task.reference_yaml, usage=usage))
    assert (s.calls_cached, s.calls_cached_within_run, s.calls_cached_cross_run, s.tokens_replayed_within_run,
            s.tokens_spent, s.llm_retries, s.tokens_spent_by_role, s.calls_spent, s.usd_list_spent,
            s.llm_seconds_spent) == (None,) * 10
    assert s.tokens == 240 and s.tokens_by_role == {"auditor": 200, "specialist:lab": 40}


def test_rows_scored_before_the_new_fields_still_validate():
    old = json.loads((REPO_ROOT / "results" / "eval" / "dev-m8f" / "scores.jsonl").read_text().splitlines()[0])
    assert "audited" not in old and "label" in old                # an old row, with the runner's own keys
    s = Score.model_validate(old)
    assert s.status == old["status"] and s.tokens == old["tokens"]
    assert (s.run_error, s.audited, s.pre_audit_status, s.asked_received, s.n_unmatched, s.recall_one_key,
            s.n_carrier_credits, s.tokens_by_role, s.n_specialists, s.calls_cached, s.tokens_spent) == (None,) * 11
    assert (s.demo_spans_excluded, s.ref_rows_excluded, s.demo_rows_excluded) == (0, 0, None)


# ---------------------------------------------------------------------------
# S1: leaving the rows of the same-minute spans out of both row sets (finding CV1, plan §8)
# ---------------------------------------------------------------------------

# One task, two structures: every admission, predicted at its discharge, positive on a readmission within 30 days.
EVERY_ADMISSION = """
predicates:
  admission: {{code: {{regex: "^HOSPITAL_ADMISSION//.*"}}}}
  discharge: {{code: {{regex: "^HOSPITAL_DISCHARGE//.*"}}}}
  died_in_hospital: {{code: HOSPITAL_DISCHARGE//DIED}}
trigger: {trigger}
windows:
  index_stay:
    start: {start}
    end: {end}
    start_inclusive: True
    end_inclusive: True
    index_timestamp: end
    has:
      died_in_hospital: (None, 0)
  target:
    start: index_stay.end
    end: start + 30d
    start_inclusive: False
    end_inclusive: True
    label: admission
"""
ADMISSION_TRIGGERED = EVERY_ADMISSION.format(trigger="admission", start="trigger", end="start -> discharge")
DISCHARGE_TRIGGERED = EVERY_ADMISSION.format(trigger="discharge", start="end <- admission", end="trigger")
DEMO_SPAN = Span(SAME_MINUTE, datetime(2197, 4, 7, 6, 56), datetime(2197, 4, 15, 12, 1), "hospital")


def test_span_holds_its_subject_s_rows_from_start_to_end_inclusive():
    sp = Span(1, datetime(2170, 1, 1, 8), datetime(2170, 1, 9, 12))
    assert sp.holds(1, datetime(2170, 1, 1, 8)) and sp.holds(1, datetime(2170, 1, 9, 12))
    assert not sp.holds(1, datetime(2170, 1, 9, 12, 1)) and not sp.holds(2, datetime(2170, 1, 5))
    assert Span.from_json(sp.to_json()) == sp and sp.to_json()["start"] == "2170-01-01 08:00:00"
    assert Span.from_json(json.loads(json.dumps(DEMO_SPAN.to_json()))) == DEMO_SPAN


def test_without_spans_removes_only_the_rows_in_a_span():
    from collections import Counter
    sp = Span(1, datetime(2170, 1, 1, 8), datetime(2170, 1, 9, 12))
    rows = Counter({(1, datetime(2170, 1, 1, 8), True): 2, (1, datetime(2170, 1, 9, 12), False): 1,
                    (1, datetime(2170, 2, 1), True): 1, (2, datetime(2170, 1, 5), True): 1})
    assert without_spans(rows, [sp]) == Counter({(1, datetime(2170, 2, 1), True): 1, (2, datetime(2170, 1, 5), True): 1})
    assert without_spans(rows, []) == rows


def test_same_minute_spans_run_from_the_admission_before_to_the_discharge_after(tmp_path):
    from datetime import datetime as dt
    H_IN, H_OUT = "HOSPITAL_ADMISSION//EW EMER.//X", "HOSPITAL_DISCHARGE//HOME"
    events = [
        # 1: an earlier stay, the two stays that meet at 01-05 10:00, a later stay
        (1, dt(2169, 6, 1, 9), H_IN), (1, dt(2169, 6, 3, 9), H_OUT),
        (1, dt(2170, 1, 1, 8), H_IN), (1, dt(2170, 1, 5, 10), H_OUT), (1, dt(2170, 1, 5, 10), H_IN),
        (1, dt(2170, 1, 9, 12), H_OUT), (1, dt(2170, 3, 1), H_IN), (1, dt(2170, 3, 2), H_OUT),
        # 2: ICU stays that meet within one minute (seconds apart), inside one hospital stay
        (2, dt(2170, 1, 2, 7), H_IN), (2, dt(2170, 1, 3, 7), "ICU_ADMISSION//MICU"),
        (2, dt(2170, 1, 5, 10, 0, 5), "ICU_DISCHARGE//MICU"), (2, dt(2170, 1, 5, 10, 0, 40), "ICU_ADMISSION//SICU"),
        (2, dt(2170, 1, 6, 9), "ICU_DISCHARGE//SICU"), (2, dt(2170, 1, 8, 9), H_OUT),
        # 3: a discharge and an admission an hour apart; 4: stays of two kinds at one minute
        (3, dt(2170, 1, 5, 10), H_OUT), (3, dt(2170, 1, 5, 11), H_IN),
        (4, dt(2170, 1, 5, 10), "ICU_DISCHARGE//MICU"), (4, dt(2170, 1, 5, 10), H_IN),
        (5, None, "GENDER//F"), (5, dt(2170, 1, 5, 10), H_IN),
    ]
    data = tmp_path / "meds.parquet"
    pl.DataFrame({"subject_id": [e[0] for e in events], "time": [e[1] for e in events],
                  "code": [e[2] for e in events]}).write_parquet(data)
    assert same_minute_spans(data) == [Span(1, dt(2170, 1, 1, 8), dt(2170, 1, 9, 12), "hospital"),
                                       Span(2, dt(2170, 1, 3, 7), dt(2170, 1, 6, 9), "icu")]
    assert same_minute_subjects(data) == {1, 2}


def test_a_span_without_a_stay_on_one_side_stops_at_the_minute(tmp_path):
    from datetime import datetime as dt
    events = [(1, dt(2170, 1, 5, 10), "HOSPITAL_DISCHARGE//HOME"), (1, dt(2170, 1, 5, 10), "HOSPITAL_ADMISSION//X")]
    data = tmp_path / "meds.parquet"
    pl.DataFrame({"subject_id": [e[0] for e in events], "time": [e[1] for e in events],
                  "code": [e[2] for e in events]}).write_parquet(data)
    [sp] = same_minute_spans(data)
    assert (sp.start, sp.end) == (dt(2170, 1, 5, 10), dt(2170, 1, 5, 10, 0, 59, 999999))


@pytest.mark.demo_data
def test_same_minute_spans_on_the_demo():
    """One subject, one minute (2197-04-08 19:37): the hospital stays that meet there run from 04-07 06:56 to
    04-15 12:01."""
    assert same_minute_spans() == [DEMO_SPAN]
    assert same_minute_subjects() == {SAME_MINUTE}


@pytest.fixture(scope="module")
def every_admission_task():
    """An every-admission task whose reference has the template structure (admission trigger)."""
    return dataclasses.replace(load_task(DEV / "readmission_30d_plain"), reference_yaml=ADMISSION_TRIGGERED)


@pytest.mark.demo_data
def test_leaving_out_the_span_removes_the_structure_artifact_and_keeps_the_subject_s_other_rows(every_admission_task):
    task = every_admission_task
    spans = {DEMO_SPAN}
    strict = evaluate_config(prepare(task), DISCHARGE_TRIGGERED)
    assert strict.runs and strict.demo_equal is False and strict.jaccard < 1.0       # finding CV1
    assert strict.demo_rows_excluded == 0
    free = evaluate_config(prepare(task, spans), DISCHARGE_TRIGGERED)
    assert free.demo_equal is True and free.jaccard == 1.0 and free.demo_rows < strict.demo_rows
    assert free.demo_rows_excluded == strict.demo_rows - free.demo_rows > 0
    assert free.hidden_equal == strict.hidden_equal and free.hidden_failed == strict.hidden_failed
    # the reference loses the rows in the span too, and nothing else: the subject's other stays keep their rows
    ref, ref_free = prepare(task).ref_demo, prepare(task, spans).ref_demo
    assert ref_free == without_spans(ref, spans) != ref
    assert prepare(task, spans).ref_rows_excluded == sum(ref.values()) - sum(ref_free.values()) > 0
    kept = [t for (sid, t, _) in ref_free if sid == SAME_MINUTE]
    assert kept and all(not DEMO_SPAN.holds(SAME_MINUTE, t) for t in kept)
    assert {sid for (sid, _, _) in ref} - {sid for (sid, _, _) in ref_free} == set()
    # the caches tell the variants apart, in either order, and a set given to evaluate_config decides
    assert evaluate_config(prepare(task), DISCHARGE_TRIGGERED).demo_equal is False
    assert evaluate_config(prepare(task), DISCHARGE_TRIGGERED, exclude_demo_spans=spans).demo_equal is True
    assert evaluate_config(prepare(task, spans), DISCHARGE_TRIGGERED, exclude_demo_spans=()).demo_equal is False
    assert prepare(task, spans) is prepare(task, [DEMO_SPAN]) is not prepare(task)
    assert prepare(task) is prepare(task, set()) is prepare(task, None)


@pytest.mark.demo_data
def test_score_run_under_the_same_minute_free_variant(every_admission_task):
    task = every_admission_task
    strict = score_run(task, state(task, DISCHARGE_TRIGGERED))
    assert strict.demo_equal is False and (strict.demo_spans_excluded, strict.ref_rows_excluded) == (0, 0)
    free = score_run(task, state(task, DISCHARGE_TRIGGERED), exclude_demo_spans=[DEMO_SPAN])
    assert free.demo_equal is True and free.jaccard == 1.0 and free.demo_spans_excluded == 1
    assert free.ref_rows == free.demo_rows < strict.ref_rows and free.ref_positive == free.demo_positive
    assert free.ref_rows_excluded == strict.ref_rows - free.ref_rows > 0
    assert free.demo_rows_excluded == strict.demo_rows - free.demo_rows > 0
    assert (free.hidden_equal, free.hidden_failed) == (strict.hidden_equal, strict.hidden_failed)
    # the reference scored against itself is right under both
    assert score_run(task, state(task, ADMISSION_TRIGGERED)).demo_equal is True
    assert score_run(task, state(task, ADMISSION_TRIGGERED), exclude_demo_spans=[DEMO_SPAN]).demo_equal is True
    # a config that does not run has no rows to remove
    assert score_run(task, state(task, None), exclude_demo_spans=[DEMO_SPAN]).demo_rows_excluded is None


# ---------------------------------------------------------------------------
# The hidden patients' result of a config apart from the demo's (full-data scoring, eval/fullscore.py)
# ---------------------------------------------------------------------------

def _demo_fails(monkeypatch):
    """Make ACES fail on the demo data only: the hidden patients still run."""
    from clinforma.eval import scorer
    from clinforma.paths import demo_data_path
    from clinforma.tools.aces_runner import AcesError

    real = scorer.run_aces_df

    def run(config_yaml, data_path):
        if Path(data_path) == demo_data_path():
            raise AcesError("MemoryError: stands for a failure on the demo data alone")
        return real(config_yaml, data_path)

    monkeypatch.setattr(scorer, "run_aces_df", run)


@pytest.mark.demo_data
def test_the_hidden_result_is_recorded_apart_from_the_demo_result(task, wrong_config):
    te = prepare(task)
    right, wrong = evaluate_config(te, task.reference_yaml), evaluate_config(te, wrong_config)
    assert (right.hidden_runs, right.hidden_pass, right.hidden_equal) == (True, True, True)
    assert (wrong.hidden_runs, wrong.hidden_pass, wrong.hidden_equal) == (True, False, False)
    nothing, broken = evaluate_config(te, None), evaluate_config(te, "predicates: {}\n")
    assert (nothing.hidden_runs, nothing.hidden_pass) == (None, None)
    assert (broken.runs, broken.hidden_runs, broken.hidden_pass) == (False, False, None)


@pytest.mark.demo_data
def test_a_config_that_fails_on_the_demo_alone_still_records_its_hidden_result(task, wrong_config, monkeypatch):
    te = prepare(task)                                      # the reference's demo rows, before the demo fails
    _demo_fails(monkeypatch)
    ev = evaluate_config(te, wrong_config + "\n")            # a text of its own: not answered from the cache
    # the existing fields keep their meaning: the config does not run, and the demo's error is the one kept
    assert (ev.runs, ev.demo_equal, ev.hidden_equal, ev.hidden_failed) == (False, None, None, None)
    assert ev.error.startswith("MemoryError") and ev.status == "failed"
    assert (ev.hidden_runs, ev.hidden_pass) == (True, False)


@pytest.mark.demo_data
def test_score_run_records_the_hidden_result_of_the_final_and_the_pre_audit_config(task, wrong_config):
    audited = [AuditReport(ok=True, n_patients=1, n_passed=1)]
    s = score_run(task, state(task, task.reference_yaml, pre_audit_config=wrong_config, audit_reports=audited))
    assert (s.hidden_runs, s.hidden_pass, s.pre_audit_hidden_runs, s.pre_audit_hidden_pass) == (True, True, True, False)
    assert s.pre_audit_status == "runs_but_wrong"                                 # the existing fields are unchanged
    # never audited: the pre-audit config is the final one
    s = score_run(task, state(task, wrong_config))
    assert (s.hidden_runs, s.hidden_pass, s.pre_audit_hidden_runs, s.pre_audit_hidden_pass) == (True, False, True, False)
    # audited, but the first audited config was not saved: nothing ran before the audit
    s = score_run(task, state(task, task.reference_yaml, audit_reports=audited))
    assert (s.pre_audit_status, s.pre_audit_hidden_runs, s.pre_audit_hidden_pass) == ("failed", None, None)
    s = score_run(task, state(task, None))
    assert (s.hidden_runs, s.hidden_pass, s.pre_audit_hidden_runs, s.pre_audit_hidden_pass) == (None,) * 4


def test_old_rows_lack_the_hidden_fields():
    s = Score.model_validate({"task_id": "t", "system": "single", "run_id": "r", "status": "failed", "correct": False,
                              "runs": False})
    assert (s.hidden_runs, s.hidden_pass, s.pre_audit_hidden_runs, s.pre_audit_hidden_pass) == (None,) * 4


def test_same_minute_spans_of_one_shard_s_events_equal_those_of_its_file(tmp_path):
    from datetime import datetime as dt
    events = pl.DataFrame({"subject_id": [1, 1, 1, 1], "time": [dt(2170, 1, 1, 8), dt(2170, 1, 5, 10),
                                                                 dt(2170, 1, 5, 10, 0, 30), dt(2170, 1, 9, 12)],
                           "code": ["HOSPITAL_ADMISSION//A", "HOSPITAL_DISCHARGE//HOME", "HOSPITAL_ADMISSION//B",
                                    "HOSPITAL_DISCHARGE//HOME"], "numeric_value": [None] * 4})
    events.write_parquet(tmp_path / "0.parquet")
    spans = same_minute_spans(events)
    assert spans == same_minute_spans(tmp_path / "0.parquet") == [Span(1, dt(2170, 1, 1, 8), dt(2170, 1, 9, 12))]
    assert same_minute_spans(events.head(0)) == []
