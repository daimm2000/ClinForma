"""How a run ended, read from its folder: every class of ``clinforma.eval.failures``.

The error texts are not typed in by hand. Each fixture makes the real ``LLMClient`` (and, for the CLI texts, the
real ``ClaudeCodeBackend`` over a faked ``subprocess.run``) raise, and saves the state the way
``orchestrator.run_system`` does, so a pattern that does not fit llm.py's real strings fails here.
"""

import json
import subprocess
import traceback
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from pydantic import BaseModel

from clinforma.eval import failures
from clinforma.eval.failures import RunEnd, classify_attempt
from clinforma.llm import (
    _LIMIT_WORDS,
    Budget,
    BudgetExceeded,
    ClaudeCodeBackend,
    FakeBackend,
    LLMClient,
    LLMConfig,
    LLMError,
    SpendCapReached,
    SpendLedger,
    TransientLLMError,
)
from clinforma.paths import REPO_ROOT
from clinforma.trace import Trace

HIT_YOUR_LIMIT = "You've hit your limit · resets 3pm (America/New_York)"


class Reply(BaseModel):
    code: str


def ended(exc: BaseException | None) -> dict:
    """status, stopped and error as ``orchestrator.run_system`` records each kind of ending."""
    if exc is None:
        return {"status": "done", "stopped": "finish", "error": None}
    if isinstance(exc, BudgetExceeded):
        return {"status": "done", "stopped": "budget", "error": str(exc)}
    if isinstance(exc, SpendCapReached):
        return {"status": "failed", "stopped": "spend_cap", "error": str(exc)}
    if isinstance(exc, LLMError):
        return {"status": "failed", "stopped": "error", "error": f"{type(exc).__name__}: {exc}"[:2000]}
    return {"status": "failed", "stopped": "crash", "error": f"{type(exc).__name__}: {exc}"[:2000]}


def run_with(tmp_path, backend, *, calls=1, name="run", cfg=None, budget=None, ledger=None, role="planner"):
    """Make model calls through the real LLMClient until one raises, then save the state as the orchestrator would.

    Returns the run folder and the traceback that ``python -m clinforma.run`` would leave in its log.
    """
    run_dir = tmp_path / name
    trace = Trace(run_dir)
    client = LLMClient(cfg or LLMConfig(provider="fake", model="fake"), backend=backend, trace=trace, use_cache=False,
                       retry_delays=(0,), budget=budget, ledger=ledger)
    exc, log = None, ""
    try:
        for i in range(calls):
            client.structured(role, "system", f"prompt {i}", Reply)
    except Exception as e:
        exc, log = e, traceback.format_exc()
    state = ended(exc)
    (run_dir / "state.json").write_text(json.dumps(state))
    trace.event("run_end", **state)
    return run_dir, log


def scored(run_dir: Path, **kw) -> dict:
    """A score row as run.py writes it: ``error`` says "no config" for a run that died early (scorer.py)."""
    state = json.loads((run_dir / "state.json").read_text())
    return {"run_id": run_dir.name, "status": "failed", "error": "no config", "stopped": state["stopped"], **kw}


def claude(monkeypatch, *, result=None, stderr="", returncode=0, raises=None, **fields) -> ClaudeCodeBackend:
    """The real claude_code backend over a faked CLI process."""
    out = "" if result is None else json.dumps({"type": "result", "subtype": "success", "is_error": True,
                                                "result": result, **fields})

    def fake_run(cmd, **kw):
        if raises is not None:
            raise raises
        return subprocess.CompletedProcess(cmd, returncode, stdout=out, stderr=stderr)

    monkeypatch.setattr(subprocess, "run", fake_run)
    return ClaudeCodeBackend(LLMConfig(provider="claude_code", model="claude-sonnet-5-5"))


def error_of(run_dir: Path) -> str:
    return json.loads((run_dir / "state.json").read_text())["error"]


# ---------------------------------------------------------------------------------------------- scored runs

def test_a_normal_ending_is_complete(tmp_path):
    run_dir, _ = run_with(tmp_path, FakeBackend([{"code": "A"}]))
    assert classify_attempt(scored(run_dir, status="correct", error=None), run_dir, "") == "complete"


def test_the_token_cap_is_budget(tmp_path):
    run_dir, _ = run_with(tmp_path, FakeBackend(lambda s, p, sch: {"code": "A"}), calls=2, budget=Budget(token_cap=1))
    assert error_of(run_dir).startswith("token cap 1 reached")
    assert classify_attempt(scored(run_dir), run_dir, "") == "budget"


def test_a_validation_failure_is_a_system_error_whatever_the_row_says(tmp_path):
    run_dir, _ = run_with(tmp_path, FakeBackend(["{}", "{}", "{}"]))
    assert error_of(run_dir).startswith("LLMValidationError: planner: no valid reply after 3 attempts")
    # the score row of a run that died before any config says only "no config" (scorer.py: fin.error or state.error)
    assert classify_attempt(scored(run_dir, error="no config"), run_dir, "") == "system_error"
    end = failures.read_run_end(run_dir)
    assert end.role == "planner" and end.calls == 3 and end.retries == 0


@pytest.mark.parametrize("cli, text", [
    (dict(raises=subprocess.TimeoutExpired("claude", 600)), "claude CLI timed out after 600s"),
    (dict(stderr="Error: connect ECONNRESET", returncode=1), "claude CLI exit 1: Error: connect ECONNRESET"),
    (dict(result="API Error: Overloaded"), "claude CLI error (success): API Error: Overloaded"),
    (dict(result="API Error: 400 prompt is too long", api_error_status=400), "API Error: 400 prompt is too long"),
])
def test_exhausted_transient_retries_are_infra(tmp_path, monkeypatch, cli, text):
    run_dir, _ = run_with(tmp_path, claude(monkeypatch, **cli))
    assert error_of(run_dir).startswith("LLMError: giving up after 4 attempts: ") and text in error_of(run_dir)
    assert classify_attempt(scored(run_dir), run_dir, "") == "infra"
    end = failures.read_run_end(run_dir)
    assert end.retries == 3 and end.calls == 0 and end.role is None     # the failing call leaves no llm_call record


@pytest.mark.parametrize("word", _LIMIT_WORDS)
def test_every_limit_word_of_llm_py_ends_infra(tmp_path, monkeypatch, word):
    run_dir, _ = run_with(tmp_path, claude(monkeypatch, result=f"API Error: {word} (try again)"))
    assert error_of(run_dir).startswith("LLMError: giving up after 4 attempts: claude CLI error (success)")
    assert classify_attempt(scored(run_dir), run_dir, "") == "infra"
    assert failures.unavailable_wording(error_of(run_dir))


def test_hit_your_limit_is_infra_although_llm_py_does_not_know_the_phrase(tmp_path, monkeypatch):
    run_dir, _ = run_with(tmp_path, claude(monkeypatch, result=HIT_YOUR_LIMIT))
    error = error_of(run_dir)
    # llm.py raises a plain LLMError at once: none of its limit words is in the CLI's message (review finding F2)
    assert error == f"LLMError: claude CLI error (success): {HIT_YOUR_LIMIT}"
    assert not any(w in error.lower() for w in _LIMIT_WORDS)
    assert classify_attempt(scored(run_dir), run_dir, "") == "infra"
    assert failures.limit_wording(error) and failures.unavailable_wording(error)


def test_a_missing_cli_is_infra(tmp_path):
    cfg = LLMConfig(provider="claude_code", model="claude-sonnet-5-5", claude_cli="/nonexistent/clinforma-test-claude")
    run_dir, _ = run_with(tmp_path, ClaudeCodeBackend(cfg), cfg=cfg)
    assert error_of(run_dir).startswith("LLMError: claude CLI not found (/nonexistent/clinforma-test-claude)")
    assert classify_attempt(scored(run_dir), run_dir, "") == "infra"


def test_any_other_llm_error_is_infra(tmp_path):
    run_dir, _ = run_with(tmp_path, FakeBackend([]))
    assert error_of(run_dir) == "LLMError: FakeBackend: no scripted replies left"
    assert classify_attempt(scored(run_dir), run_dir, "") == "infra"


def test_a_validation_failure_on_limit_messages_is_infra(tmp_path):
    # a provider that answers with its limit text instead of an error: the reply fails validation three times
    run_dir, _ = run_with(tmp_path, FakeBackend([HIT_YOUR_LIMIT] * 3))
    assert error_of(run_dir).startswith("LLMValidationError: planner: no valid reply after 3 attempts")
    end = failures.read_run_end(run_dir)
    assert end.limit_replies and classify_attempt(scored(run_dir), run_dir, "") == "infra"
    # llm.py caches such a reply like any other; the keys say which cache entries a rerun must not replay
    keys = [json.loads(line)["cache_key"] for line in (run_dir / "trace.jsonl").read_text().splitlines()
            if '"llm_call"' in line]
    # (the second retry repeats the first one's prompt, so the two share a key)
    assert len(keys) == 3 and len(set(keys)) == 2 and end.limit_reply_keys == tuple(sorted(set(keys)))
    assert (end.calls, end.calls_cached, end.calls_fresh) == (3, 0, 0)      # the provider gave no model reply


def test_only_the_rejected_replies_that_are_limit_messages_are_singled_out(tmp_path):
    # the model's own reply is rejected first, then the limit sets in: one fresh model reply, two limit messages
    run_dir, _ = run_with(tmp_path, FakeBackend([{"code": "A"}, "{}", HIT_YOUR_LIMIT, HIT_YOUR_LIMIT]), calls=2)
    end = failures.read_run_end(run_dir)
    records = [json.loads(line) for line in (run_dir / "trace.jsonl").read_text().splitlines() if '"llm_call"' in line]
    assert [r["output"] for r in records] == [{"code": "A"}, {}, HIT_YOUR_LIMIT, HIT_YOUR_LIMIT]
    assert end.limit_replies and end.limit_reply_keys == tuple(sorted({r["cache_key"] for r in records[2:]}))
    assert (end.calls, end.calls_fresh) == (4, 2)
    # a limit message that was itself accepted earlier in the run, or a run that ended otherwise, singles out nothing
    fine, _ = run_with(tmp_path, FakeBackend([{"code": "A"}]), name="fine")
    assert failures.read_run_end(fine).limit_reply_keys == () and failures.read_run_end(fine).calls_fresh == 1


def test_codes_that_look_like_status_numbers_do_not_make_a_validation_failure_infra(tmp_path):
    def check_text(system, prompt, schema):
        return "The cohort uses DIAGNOSIS//ICD//9CM//429 and 4290 and LAB//50429 with a rate of 5.29."

    run_dir, _ = run_with(tmp_path, FakeBackend(check_text))
    assert not failures.read_run_end(run_dir).limit_replies
    assert classify_attempt(scored(run_dir), run_dir, "") == "system_error"


def test_a_long_reply_that_mentions_a_limit_is_the_models_own(tmp_path):
    # a provider's limit message is short; 2000 characters about the task that name a rate limit are a model's reply
    def essay(system, prompt, schema):
        return ("The cohort is every adult admission. " * 60)[:1959] + " The API rate limit is not relevant here."

    run_dir, _ = run_with(tmp_path, FakeBackend(essay))
    end = failures.read_run_end(run_dir)
    assert len(essay("", "", {})) == 2000 and failures.limit_wording(essay("", "", {}))
    assert not end.limit_replies and end.limit_reply_keys == () and end.calls_fresh == 3
    assert classify_attempt(scored(run_dir), run_dir, "") == "system_error"


def test_one_limit_message_among_the_rejected_replies_is_enough(tmp_path):
    # the limit message came first and the model's two answers to the retry prompt (which quotes it) were rejected
    run_dir, _ = run_with(tmp_path, FakeBackend([HIT_YOUR_LIMIT, "{}", "{}"]))
    end = failures.read_run_end(run_dir)
    assert end.limit_replies and len(end.limit_reply_keys) == 1 and (end.calls, end.calls_fresh) == (3, 2)
    assert classify_attempt(scored(run_dir), run_dir, "") == "infra"


def _llm_call_keys(run_dir: Path) -> list[str]:
    return [json.loads(line)["cache_key"] for line in (run_dir / "trace.jsonl").read_text().splitlines()
            if '"llm_call"' in line]


def test_a_limit_message_before_another_final_error_is_no_model_reply_either(tmp_path):
    # the limit message came back as the reply, then the retries failed until the client gave up: the run ends on an
    # LLMError, not on a validation error, and the limit message must still not count as a reply (review finding 1/5)
    timeout = TransientLLMError("claude CLI timed out after 600s")
    run_dir, _ = run_with(tmp_path, FakeBackend([HIT_YOUR_LIMIT] + [timeout] * 4))
    assert error_of(run_dir).startswith("LLMError: giving up after 4 attempts: claude CLI timed out")
    end = failures.read_run_end(run_dir)
    assert (end.calls, end.calls_cached, end.calls_fresh, end.retries) == (1, 0, 0, 3)
    assert end.limit_replies and end.limit_reply_keys == tuple(_llm_call_keys(run_dir))
    assert classify_attempt(scored(run_dir), run_dir, "") == "infra"
    assert not failures.counted({"class": "infra", **failures.attempt_facts(end)})     # it does not use up the cell

    # the model's own replies of the role still count; only the limit message is singled out
    run_dir, _ = run_with(tmp_path, FakeBackend([{"code": "A"}, HIT_YOUR_LIMIT] + [timeout] * 4), calls=2, name="two")
    end = failures.read_run_end(run_dir)
    assert (end.calls, end.calls_fresh) == (2, 1) and end.limit_reply_keys == tuple(_llm_call_keys(run_dir)[1:])

    # a crash inside the model call after the limit message: the same
    run_dir, log = run_with(tmp_path, FakeBackend([HIT_YOUR_LIMIT, RuntimeError("the reply stream ended early")]),
                            name="crash")
    end = failures.read_run_end(run_dir)
    assert (end.stopped, end.calls, end.calls_fresh, len(end.limit_reply_keys)) == ("crash", 1, 0, 1)
    assert classify_attempt(None, run_dir, log) == "infra"
    # a run that ended without an error singles out nothing: a limit message it rejected was followed by a reply
    fine, _ = run_with(tmp_path, FakeBackend([HIT_YOUR_LIMIT, {"code": "A"}]), name="fine")
    assert failures.read_run_end(fine).limit_reply_keys == () and failures.read_run_end(fine).calls_fresh == 2


def test_the_failing_role_comes_from_the_error_not_from_the_last_call(tmp_path):
    # another role's call returned after the planner's last rejected reply (roles can overlap in the trace)
    records = [{"kind": "run_start"}] + [_call("planner", f"k{i}", output=HIT_YOUR_LIMIT) for i in range(3)] + [
        _call("specialist", "k9", output={"ok": True})]
    (tmp_path / "trace.jsonl").write_text("".join(json.dumps(r) + "\n" for r in records))
    state = {"status": "failed", "stopped": "error",
             "error": "LLMValidationError: planner: no valid reply after 3 attempts: - (root): Invalid JSON"}
    (tmp_path / "state.json").write_text(json.dumps(state))
    end = failures.read_run_end(tmp_path)
    assert end.role == "planner" and end.limit_replies and end.limit_reply_keys == ("k0", "k1", "k2")
    assert (end.calls, end.calls_fresh) == (4, 1)
    assert classify_attempt({"run_id": "x", "stopped": "error", "error": "no config"}, tmp_path, "") == "infra"


def test_a_scored_run_without_its_folder_is_classified_from_the_row(tmp_path):
    missing = tmp_path / "gone"
    assert classify_attempt({"run_id": "gone", "stopped": "audit_pass"}, missing, "") == "complete"
    assert classify_attempt({"run_id": "gone", "stopped": "budget"}, None, "") == "budget"
    # the row's own "error" cannot tell a validation failure from an outage, so the cause is unknown: rerun
    assert classify_attempt({"run_id": "gone", "stopped": "error", "error": "no config"}, None, "") == "infra"
    row = {"run_id": "gone", "stopped": "error", "error": "no config",
           "run_error": "LLMValidationError: planner: no valid reply after 3 attempts: x"}
    assert classify_attempt(row, None, "") == "system_error"


# ---------------------------------------------------------------------------------------------- no score file

class _Billed(FakeBackend):
    billed = True

    def call(self, *a, **k):
        r = super().call(*a, **k)
        r.usage.usd_billed = r.usage.usd_list = 0.2
        return r


def test_the_spend_cap_is_infra(tmp_path):
    cfg = LLMConfig(provider="fake", model="fake", max_usd=0.3)
    run_dir, log = run_with(tmp_path, _Billed(lambda s, p, sch: {"code": "A"}), calls=2, cfg=cfg,
                            ledger=SpendLedger(tmp_path / "spend.json"))
    assert json.loads((run_dir / "state.json").read_text())["stopped"] == "spend_cap"
    assert "SpendCapReached" in log
    assert classify_attempt(None, run_dir, log) == "infra"
    assert classify_attempt(None, None, log) == "infra"        # the log alone is enough


def test_a_crash_in_system_code_is_crash_system(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    try:
        {}["codes.heart_failure"]
    except KeyError as e:
        (run_dir / "state.json").write_text(json.dumps(ended(e)))
        log = traceback.format_exc()
    assert error_of(run_dir) == "KeyError: 'codes.heart_failure'"
    assert classify_attempt(None, run_dir, log) == "crash_system"


def test_a_crash_inside_the_model_call_is_infra(tmp_path):
    def broken(system, prompt, schema):
        raise RuntimeError("the reply stream ended early")

    run_dir, log = run_with(tmp_path, FakeBackend(broken))
    assert error_of(run_dir) == "RuntimeError: the reply stream ended early"
    assert "in _backend_call" in log
    assert classify_attempt(None, run_dir, log) == "infra"
    # the same exception raised by system code (no model-call frame in the traceback) is a system crash
    assert classify_attempt(None, run_dir, "Traceback (most recent call last):\n  File \"workflow.py\", line 1, in "
                            "node_planner\nRuntimeError: the reply stream ended early\n") == "crash_system"


def test_only_the_last_traceback_decides(tmp_path):
    def broken(system, prompt, schema):
        raise RuntimeError("stream ended")

    _, earlier = run_with(tmp_path, FakeBackend(broken), name="a")
    run_dir = tmp_path / "b"
    run_dir.mkdir()
    (run_dir / "state.json").write_text(json.dumps(ended(KeyError("x"))))
    log = earlier + "\nDuring handling of the above exception, another exception occurred:\n\n" \
        "Traceback (most recent call last):\n  File \"workflow.py\", line 9, in repair\nKeyError: 'x'\n"
    assert classify_attempt(None, run_dir, log) == "crash_system"


@pytest.mark.parametrize("exc", [OSError(28, "No space left on device"), BrokenPipeError(32, "Broken pipe"),
                                 ConnectionResetError(54, "Connection reset by peer"), TimeoutError("timed out"),
                                 MemoryError(), PermissionError(13, "Permission denied"),
                                 FileNotFoundError(2, "No such file or directory")])
def test_os_connection_and_memory_crashes_are_infra_missing(tmp_path, exc):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "state.json").write_text(json.dumps(ended(exc)))
    assert classify_attempt(None, run_dir, "") == "infra_missing"


@pytest.mark.parametrize("error", ["SSLError: [SSL: UNEXPECTED_EOF_WHILE_READING]", "ClosedResourceError",
                                   "ReadTimeout: timed out", "ConnectError: All connection attempts failed",
                                   "McpError: Connection closed", "RemoteProtocolError: Server disconnected",
                                   "RuntimeError: can't start new thread"])
def test_transport_errors_by_name_are_infra_missing(tmp_path, error):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "state.json").write_text(json.dumps({"status": "failed", "stopped": "crash", "error": error}))
    assert classify_attempt(None, run_dir, "") == "infra_missing"


def test_a_crash_that_names_a_code_like_a_status_number_stays_a_system_crash(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    for error in ("KeyError: 'DIAGNOSIS//ICD//9CM//429'", "ValueError: 4290 rows", "IndexError: list index out of range",
                  # a status number or limit words in the message of an error of the system (review finding 1/0)
                  "IndexError: index 503 is out of bounds for axis 0 with size 12",
                  "ValueError: cohort window of 429 days is longer than the record",
                  "RuntimeError: too many requests for one predicate", "RuntimeError: step limit reached",
                  "ValidationError: 1 validation error for Window\nend_inclusive\n  Input should be a valid boolean "
                  "[type=bool_parsing, input_value=503, input_type=int]"):
        (run_dir / "state.json").write_text(json.dumps({"status": "failed", "stopped": "crash", "error": error}))
        assert classify_attempt(None, run_dir, "") == "crash_system", error
    (run_dir / "state.json").write_text(json.dumps({"status": "failed", "stopped": "crash",
                                                    "error": "ClientError: 429 RESOURCE_EXHAUSTED rate limit"}))
    assert classify_attempt(None, run_dir, "") == "infra"          # an error type of a provider's SDK


class _Window(BaseModel):
    end_inclusive: bool


def _invalid_window():
    _Window.model_validate({"end_inclusive": 503})     # pydantic quotes the value it rejected: input_value=503


@pytest.mark.parametrize("fail", [IndexError("index 503 is out of bounds for axis 0 with size 12"),
                                  ValueError("cohort window of 429 days is longer than the record"),
                                  RuntimeError("too many requests for one predicate"),
                                  RuntimeError("step limit reached"), _invalid_window])
def test_a_crash_raised_in_system_code_is_crash_system_whatever_its_message_names(tmp_path, fail):
    # the words of a limit or a status number do not make a provider failure of an error that system code raised:
    # rerun, it would replay its cache and crash the same way until the cell is dropped for every system
    def system_code():
        if isinstance(fail, BaseException):
            raise fail
        fail()

    run_dir = tmp_path / "run"
    run_dir.mkdir()
    try:
        system_code()
    except Exception as e:
        (run_dir / "state.json").write_text(json.dumps(ended(e)))
        log = traceback.format_exc()
    assert failures.limit_wording(error_of(run_dir)) and "_backend_call" not in log
    assert classify_attempt(None, run_dir, log) == "crash_system"
    assert classify_attempt(None, run_dir, "") == "crash_system"            # the log is not needed for that
    assert classify_attempt({"run_id": "run", "stopped": "crash"}, run_dir, log) == "system_error"


def test_an_error_type_of_a_provider_sdk_is_infra_without_a_model_call_in_the_log(tmp_path):
    errors = pytest.importorskip("google.genai.errors")
    sdk = {name for name, obj in vars(errors).items() if isinstance(obj, type) and issubclass(obj, errors.APIError)}
    assert {"APIError", "ClientError", "ServerError"} <= sdk <= failures.PROVIDER_ERROR_TYPES
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    try:
        raise errors.ServerError(503, {"error": {"code": 503, "message": "The model is overloaded.",
                                                 "status": "UNAVAILABLE"}})
    except errors.APIError as e:
        (run_dir / "state.json").write_text(json.dumps(ended(e)))
    assert error_of(run_dir).startswith("ServerError: 503 UNAVAILABLE")
    assert classify_attempt(None, run_dir, "") == "infra"


def test_no_usable_run_folder_is_infra_missing(tmp_path):
    log = "Traceback (most recent call last):\nModuleNotFoundError: No module named 'clinforma'\n"
    assert classify_attempt(None, None, log) == "infra_missing"
    assert classify_attempt(None, tmp_path / "never-made", log) == "infra_missing"
    only_trace = tmp_path / "only-trace"            # killed before the first checkpoint
    Trace(only_trace).event("run_start", run_id="x")
    assert classify_attempt(None, only_trace, "") == "infra_missing"
    running = tmp_path / "running"                  # killed later: the last checkpoint still says "running"
    running.mkdir()
    (running / "state.json").write_text(json.dumps({"status": "running", "stopped": None, "error": None}))
    assert classify_attempt(None, running, "") == "infra_missing"
    (running / "state.json").write_text("{ not json")
    assert classify_attempt(None, running, "") == "infra_missing"


def test_a_finished_run_without_a_score_is_unscored(tmp_path):
    run_dir, _ = run_with(tmp_path, FakeBackend([{"code": "A"}]))
    log = "Traceback (most recent call last):\n  File \"scorer.py\", line 174, in score_run\nValueError: bad task\n"
    assert classify_attempt(None, run_dir, log) == "unscored"
    invalid, _ = run_with(tmp_path, FakeBackend(["{}", "{}", "{}"]), name="invalid")
    assert classify_attempt(None, invalid, log) == "unscored"      # its failure is known; only the score is missing
    outage, _ = run_with(tmp_path, FakeBackend([]), name="outage")
    assert classify_attempt(None, outage, log) == "infra"          # the provider failed first: run it again


def test_classes_and_what_the_runner_does_with_them():
    assert set(failures.KEPT) | set(failures.RERUN) | set(failures.NEVER_RERUN) == set(failures.CLASSES)
    assert failures.KEPT == ("complete", "budget", "system_error") and failures.RERUN == ("infra", "infra_missing")
    assert failures.NEVER_RERUN == ("crash_system", "unscored")


# ---------------------------------------------------------------------------------------------- wording

def test_limit_wording_is_derived_from_llm_py_and_adds_the_cli_phrase():
    for word in _LIMIT_WORDS:
        assert failures.unavailable_wording(f"claude CLI error (success): API Error: {word}"), word
        if word != "timeout":       # a timeout is unavailability, not a limit message
            assert failures.limit_wording(f"API Error: {word}"), word
    for text in (HIT_YOUR_LIMIT, "Claude AI usage limit reached|1765000000", "HTTP 429", "Too Many Requests",
                 "gemini 503: The model is overloaded", "Error code: 529 - overloaded_error"):
        assert failures.limit_wording(text), text
    for text in ("DIAGNOSIS//ICD//9CM//429", "used 15290 tokens", "LAB//50429//mg/dL", "v5.29", "'429'", "a-503-b",
                 "Prompt is too long", ""):
        assert not failures.limit_wording(text), text


def test_unavailable_wording_covers_outages_auth_and_billing_but_not_request_errors():
    for text in ("claude CLI timed out after 600s", "claude CLI exit 1: Error: connect ECONNRESET",
                 "Invalid API key · Please run /login", "Credit balance is too low", "OAuth token has expired",
                 "API Error: 500 Internal server error", "gemini ReadTimeout: timed out", "fetch failed",
                 "claude CLI not found (claude); install Claude Code or set CLAUDE_CLI",
                 "API Error: Connection error.", "Service Unavailable"):
        assert failures.unavailable_wording(text), text
    for text in ("claude CLI error (success): Prompt is too long",
                 'API Error: 400 {"type":"error","error":{"type":"invalid_request_error","message":"prompt is too '
                 'long: 210000 tokens > 200000 maximum"},"request_id":"req_011CSHoEeqs5C35K2UUqR7Fy"}',
                 "claude CLI error (error_during_execution): Execution error", ""):
        assert not failures.unavailable_wording(text), text


def test_normalize_error_drops_what_changes_between_two_identical_failures():
    a = 'LLMError: claude CLI error (success): API Error: 400 {"request_id":"req_011CSHoEeqs5C35K2UUqR7Fy"} at 2026-12-06T10:00:01Z'
    b = 'LLMError: claude CLI error (success):  API Error: 400 {"request_id":"req_022ZZtopq5C35K2UUqR7Fy"} at 2026-12-06T14:30:55Z'
    assert failures.normalize_error(a) == failures.normalize_error(b)
    assert failures.normalize_error("API Error: 400") != failures.normalize_error("API Error: 413")
    assert failures.normalize_error(None) == ""


# ---------------------------------------------------------------------------------------------- the trace

def _call(role, key, cached=False, output=None):
    return {"kind": "llm_call", "role": role, "cache_key": key, "cached": cached, "output": output or {"ok": True}}


def test_read_run_end_counts_calls_and_separates_replays_from_another_process(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    records = [{"kind": "run_start"}, _call("triage", "k1", cached=True), _call("planner", "k2"),
               {"kind": "llm_retry", "error": "overloaded", "attempt": 1}, _call("implementer", "k3"),
               _call("implementer", "k3", cached=True),      # the run repeats its own call: a within-run replay
               _call("triage", "k1", cached=True),           # the replayed call again: counted once
               _call("auditor", "k4", cached=True)]
    (run_dir / "trace.jsonl").write_text("".join(json.dumps(r) + "\n" for r in records) + '{"kind": "llm_call", "ro')
    (run_dir / "state.json").write_text(json.dumps({"status": "done", "stopped": "audit_pass", "error": None}))
    end = failures.read_run_end(run_dir)
    assert (end.calls, end.calls_cached, end.calls_cached_cross_run, end.retries) == (6, 4, 2, 1)
    assert end.role == "auditor" and (end.status, end.stopped, end.error) == ("done", "audit_pass", None)
    assert failures.read_run_end(tmp_path / "nothing") is None and failures.read_run_end(None) is None


def test_read_run_end_without_a_trace_knows_no_counts(tmp_path):
    (tmp_path / "state.json").write_text(json.dumps({"status": "done", "stopped": "finish", "error": None}))
    end = failures.read_run_end(tmp_path)
    assert end.calls is None and end.calls_cached_cross_run is None and end.status == "done"


def test_attempt_facts_are_the_fields_the_runner_stores():
    end = RunEnd(status="failed", stopped="error", error="LLMError: " + "x" * 900, role="planner", calls=5,
                 calls_cached=2, calls_cached_cross_run=1, retries=3)
    facts = failures.attempt_facts(end)
    assert facts == {"stopped": "error", "error": ("LLMError: " + "x" * 900)[:failures.ERROR_CHARS],
                     "end_role": "planner", "calls": 5, "calls_cached": 2, "calls_cached_cross_run": 1,
                     "calls_fresh": None, "retries": 3, "limit_replies": False}
    assert failures.attempt_facts(None) == {"stopped": None, "error": None, "end_role": None, "calls": None,
                                            "calls_cached": None, "calls_cached_cross_run": None,
                                            "calls_fresh": None, "retries": None, "limit_replies": False}
    limited = RunEnd(status="failed", stopped="error", calls=3, calls_cached=0, calls_fresh=0, limit_replies=True,
                     limit_reply_keys=("k1", "k2"))
    assert failures.attempt_facts(limited)["limit_replies"] is True and failures.attempt_facts(limited)["calls_fresh"] == 0
    assert "limit_reply_keys" not in failures.attempt_facts(limited)        # the run's trace holds them


RUNS = REPO_ROOT / "results" / "runs"
DEV_ROWS = [json.loads(line) for p in sorted((REPO_ROOT / "results" / "eval").glob("dev*/scores.jsonl"))
            for line in p.read_text().splitlines() if line.strip()]


@pytest.mark.skipif(not RUNS.is_dir(), reason="the saved development runs are not in this checkout")
def test_saved_development_runs_classify_as_they_ended():
    have = [r for r in DEV_ROWS if (RUNS / r["run_id"] / "state.json").exists()]
    if not have:
        pytest.skip("no saved run folder matches the development score rows")
    classes = {r["run_id"]: classify_attempt(r, RUNS / r["run_id"], "") for r in have}
    # the one development run that ended on an error: the planner failed validation three times (dev-ablation)
    errors = {r["run_id"] for r in have if r.get("stopped") == "error"}
    assert {i for i, c in classes.items() if c == "system_error"} == errors
    assert all(c == "complete" for i, c in classes.items() if i not in errors)
    replayed = RUNS / "20261203-132221-fixed-meds_dev_hyponatremia-r0-9302"
    if replayed.is_dir():      # 14 cached calls, 12 of them replays of its own calls (review finding IV3)
        end = failures.read_run_end(replayed)
        assert (end.calls, end.calls_cached, end.calls_cached_cross_run) == (29, 14, 2)


# ---------------------------------------------------------------------------------------------- real orchestrator

@pytest.mark.demo_data
def test_endings_written_by_the_real_orchestrator(tmp_path, monkeypatch):
    import time

    from clinforma.agents import single_agent
    from clinforma.eval.simulated_user import SimulatedUser
    from clinforma.eval.check_task import load_task
    from clinforma.llm import TransientLLMError
    from clinforma.orchestrator import run_system

    monkeypatch.setattr(time, "sleep", lambda s: None)          # the retry delays (5, 20, 60 s)
    task = load_task(REPO_ROOT / "eval" / "tasks" / "dev" / "hf_readmission_30d")

    def run(name, backend):
        return run_system("single", task.request, user=SimulatedUser(task.hidden_spec),
                          llm_cfg=LLMConfig(provider="fake", model="fake"), task_id=task.task_id, use_cache=False,
                          tools_backend="local", run_dir=tmp_path / name, backend=backend)

    state = run("outage", FakeBackend([TransientLLMError("claude CLI timed out after 600s")] * 4))
    assert state.stopped == "error" and state.error.startswith("LLMError: giving up after 4 attempts")
    assert classify_attempt({"run_id": "outage", "stopped": "error", "error": "no config"}, tmp_path / "outage", "") == "infra"
    assert failures.read_run_end(tmp_path / "outage").retries == 3

    state = run("invalid", FakeBackend(["{}"] * 3))
    assert state.error.startswith("LLMValidationError: single: no valid reply after 3 attempts")
    assert classify_attempt({"run_id": "invalid", "stopped": "error", "error": "no config"}, tmp_path / "invalid", "") == "system_error"
    assert failures.read_run_end(tmp_path / "invalid").role == "single"

    def bug(ctx):
        raise KeyError("codes.heart_failure")

    monkeypatch.setattr(single_agent, "run_single", bug)
    with pytest.raises(KeyError):
        try:
            run("crash", FakeBackend([]))
        except KeyError:
            log = traceback.format_exc()
            raise
    assert classify_attempt(None, tmp_path / "crash", log) == "crash_system"
    monkeypatch.undo()
    monkeypatch.setattr(time, "sleep", lambda s: None)

    def broken(system, prompt, schema):
        raise RuntimeError("the reply stream ended early")

    with pytest.raises(RuntimeError):
        try:
            run("provider-crash", FakeBackend(broken))
        except RuntimeError:
            log = traceback.format_exc()
            raise
    assert classify_attempt(None, tmp_path / "provider-crash", log) == "infra"


# ---------------------------------------------------------------------------------------------- reruns

def _attempt(cell=("fixed", "t1", 0), attempt=1, cls="infra", started="2026-12-06T10:00:00", seconds=60.0, **kw):
    label, task, run_index = cell
    rec = {"label": label, "task_id": task, "run_index": run_index, "attempt": attempt, "class": cls, "scored": True,
           "started": started, "seconds": seconds, "stopped": "error",
           "error": "LLMError: claude CLI error (success): Prompt is too long", "end_role": "planner", "calls": 3,
           "calls_cached": 0}
    rec.update(kw)
    return rec


def test_same_failure_needs_the_same_role_and_message_on_two_infrastructure_failures_that_left_a_saved_state():
    first, second = _attempt(), _attempt(attempt=2, started="2026-12-06T12:00:00")
    assert failures.same_failure(first, second)
    assert not failures.same_failure(first, _attempt(attempt=2, end_role="implementer"))
    assert not failures.same_failure(first, _attempt(attempt=2, error="LLMError: claude CLI error (success): Execution error"))
    assert not failures.same_failure(None, second)
    assert not failures.same_failure(_attempt(error=None), _attempt(attempt=2, error=None))
    # ids and times inside the message do not make two failures different
    assert failures.same_failure(_attempt(error="LLMError: x request_id req_011CSHoEeqs5C35K2UUqR7Fy"),
                                 _attempt(attempt=2, error="LLMError: x request_id req_022ZZtopq5C35K2UUqR7Fy"))
    # a score row is not needed: a crash leaves none, but its saved state tells where and how it ended (plan §9)
    assert failures.same_failure(_attempt(scored=False), second) and failures.same_failure(first, _attempt(scored=False))
    assert failures.same_failure(_attempt(cls="infra_missing"), _attempt(attempt=2, cls="infra_missing"))
    # no saved state (killed, or never started), the spend cap, the keyboard, or a class that is no rerun
    for other in (_attempt(stopped=None), _attempt(stopped="spend_cap"), _attempt(interrupted=True),
                  _attempt(cls="crash_system"), _attempt(cls="complete"), _attempt(cls="system_error")):
        assert not failures.same_failure(other, second) and not failures.same_failure(first, {**other, "attempt": 2}), other


def test_a_crash_without_a_score_row_can_be_the_same_failure_twice():
    # the same crash inside the model call, or the same memory error, at the same place (review finding 1/4)
    for crash in (dict(cls="infra", stopped="crash", error="RuntimeError: the reply stream ended early"),
                  dict(cls="infra_missing", stopped="crash", error="MemoryError", end_role="implementer")):
        first = _attempt(scored=False, calls=4, **crash)
        second = _attempt(attempt=2, started="2026-12-06T12:00:00", scored=False, calls=4, **crash)
        between = _attempt(("single", "t2", 0), cls="complete", started="2026-12-06T10:05:00", calls=9)
        assert failures.same_failure(first, second) and failures.repeated_system_failure([first, between], second)
        assert not failures.repeated_system_failure([first], second)        # nothing shows the provider was up


def test_two_failures_in_which_no_model_call_returned_are_never_the_same_failure():
    # plan §9 asks that "the last model call that returned had the same role in both": without a call that returned
    # there is no such role, so a provider SDK error at a cell's first call, twice, stays an infrastructure failure
    # however equal the two messages are (review finding 5)
    crash = dict(cls="infra", scored=False, stopped="crash", error="UnknownApiResponseError: Failed to parse response "
                 "as JSON", end_role=None, calls=0)
    first, second = _attempt(**crash), _attempt(attempt=2, started="2026-12-06T12:00:00", **crash)
    between = _attempt(("single", "t2", 0), cls="complete", started="2026-12-06T10:05:00", calls=9)
    assert not failures.same_failure(first, second)
    assert not failures.repeated_system_failure([first, between], second)
    returned = {"end_role": "planner", "calls": 2}                          # a call returned in one attempt only
    assert not failures.same_failure({**first, **returned}, second)
    assert not failures.same_failure(first, {**second, **returned})
    # with a call that returned in both, at the same role, it is the same failure
    assert failures.same_failure({**first, **returned}, {**second, **returned})
    assert failures.repeated_system_failure([{**first, **returned}, between], {**second, **returned})


def test_rejected_limit_messages_are_never_the_same_failure():
    # the validation error says nothing about a limit; the replies it rejected do (``limit_replies``)
    error = "LLMValidationError: planner: no valid reply after 3 attempts: - (root): Invalid JSON: expected value"
    first, second = _attempt(error=error), _attempt(attempt=2, error=error)
    assert failures.same_failure(first, second) and not failures.unavailable_wording(error)
    assert not failures.same_failure({**first, "limit_replies": True}, {**second, "limit_replies": True})
    assert not failures.same_failure({**first, "limit_replies": True}, second)
    assert not failures.same_failure(first, {**second, "limit_replies": True})
    between = _attempt(("single", "t2", 0), cls="complete", started="2026-12-06T10:05:00", calls=9)
    later = {**_attempt(attempt=2, started="2026-12-06T12:00:00", error=error), "limit_replies": True}
    assert not failures.repeated_system_failure([{**first, "limit_replies": True}, between], later)


def test_a_repeated_outage_message_is_never_the_same_failure():
    for error in (f"LLMError: claude CLI error (success): {HIT_YOUR_LIMIT}",
                  "LLMError: giving up after 4 attempts: claude CLI timed out after 600s",
                  "LLMError: giving up after 4 attempts: claude CLI error (success): API Error: 529 Overloaded",
                  "LLMError: claude CLI not found (claude); install Claude Code or set CLAUDE_CLI",
                  "LLMError: claude CLI error (success): Invalid API key · Please run /login"):
        assert not failures.same_failure(_attempt(error=error), _attempt(attempt=2, error=error)), error


def test_provider_answered_since_needs_a_fresh_reply_in_another_cell_started_later():
    moment = datetime.fromisoformat("2026-12-06T10:01:00")
    cell = ("fixed", "t1", 0)
    later = _attempt(("single", "t2", 0), cls="complete", started="2026-12-06T10:02:00", calls=9, calls_cached=0)
    assert failures.provider_answered_since([later], moment, cell)
    assert not failures.provider_answered_since([], moment, cell)
    for other in (_attempt(("single", "t2", 0), cls="complete", started="2026-12-06T10:00:30", calls=9),   # in flight
                  _attempt(("single", "t2", 0), cls="complete", started="2026-12-06T10:02:00", calls=9, calls_cached=9),
                  _attempt(("single", "t2", 0), started="2026-12-06T10:02:00", calls=0),                   # it failed too
                  _attempt(("single", "t2", 0), started="2026-12-06T10:02:00", calls=None, calls_cached=None),
                  _attempt(cell, cls="complete", started="2026-12-06T10:02:00", calls=9)):                  # the cell itself
        assert not failures.provider_answered_since([other], moment, cell), other


def test_repeat_rule_makes_a_system_error_only_with_proof_that_the_provider_worked():
    first = _attempt()                                                    # ended 10:01:00
    second = _attempt(attempt=2, started="2026-12-06T12:00:00")
    between = _attempt(("single", "t2", 0), cls="complete", started="2026-12-06T10:05:00", calls=9)
    assert failures.repeated_system_failure([first, between], second)
    assert not failures.repeated_system_failure([first], second)                     # nothing shows the provider was up
    assert not failures.repeated_system_failure([between], second)                   # no earlier attempt of this cell
    other_error = _attempt(error="LLMError: claude CLI error (success): Execution error")
    assert not failures.repeated_system_failure([other_error, between], second)
    # only the attempt just before counts: an older twin does not
    middle = _attempt(attempt=2, started="2026-12-06T11:00:00", error="LLMError: something else")
    third = _attempt(attempt=3, started="2026-12-06T13:00:00")
    assert not failures.repeated_system_failure([first, between, middle], third)


def test_cell_state_follows_the_rerun_rule():
    cs = failures.cell_state
    assert cs(False, []) == "new"
    assert cs(True, []) == "scored" and cs(True, [_attempt(cls="infra")] * 3) == "scored"
    assert cs(False, [_attempt(cls="infra")]) == "rerun"
    assert cs(False, [_attempt(cls="infra"), _attempt(cls="infra_missing")]) == "rerun"
    assert cs(False, [_attempt(cls="infra")] * failures.MAX_ATTEMPTS) == "exhausted"
    assert cs(False, [_attempt(cls="infra"), _attempt(cls="crash_system")]) == "crash_system"
    assert cs(False, [_attempt(cls="unscored")]) == "unscored"
    assert cs(False, [_attempt(cls="crash_system"), _attempt(cls="infra")]) == "rerun"       # only the last one counts
    assert failures.MAX_ATTEMPTS == 3


def test_an_attempt_counts_when_the_provider_answered_and_the_keyboard_did_not_end_it():
    assert failures.fresh_replies(_attempt(calls=5, calls_cached=2)) == 3
    assert failures.fresh_replies(_attempt(calls=3, calls_cached=3)) == 0
    assert failures.fresh_replies(_attempt(calls=None, calls_cached=None)) == 0     # no trace: nothing is known
    assert failures.fresh_replies(_attempt(calls=3, calls_cached=0, calls_fresh=0)) == 0    # three limit messages
    assert failures.fresh_replies(_attempt(calls=5, calls_cached=1, calls_fresh=2)) == 2
    assert not failures.counted(_attempt(calls=3, calls_cached=0, calls_fresh=0))
    assert failures.counted(_attempt(calls=1, calls_cached=0))
    assert not failures.counted(_attempt(calls=0))                                  # the provider was down throughout
    assert not failures.counted(_attempt(calls=3, calls_cached=3))                  # a rerun that only replayed
    assert not failures.counted(_attempt(calls=None, calls_cached=None, cls="infra_missing"))
    assert not failures.counted(_attempt(calls=4, interrupted=True))
    # what the runner decided and wrote down stands, whatever the other fields say
    assert not failures.counted(_attempt(calls=4, counted=False)) and failures.counted(_attempt(calls=0, counted=True))


def test_a_cell_is_exhausted_by_three_counted_attempts_or_six_in_all():
    cs, left = failures.cell_state, failures.attempts_left
    down, answered = _attempt(calls=0), _attempt(calls=3)
    assert failures.MAX_TOTAL_ATTEMPTS == 6
    assert left([]) == 3 and left([answered]) == 2 and left([answered] * 3) == 0
    assert left([down] * 3) == 3 and left([down] * 4) == 2 and left([down] * 5) == 1 and left([down] * 6) == 0
    assert left([answered, down, down, answered]) == 1 and left([answered, down, down, down, down]) == 1
    assert cs(False, [down] * 3) == "rerun" and cs(False, [down] * 5) == "rerun"
    assert cs(False, [down] * 6) == "exhausted"
    assert cs(False, [answered, down, answered, down]) == "rerun"
    assert cs(False, [answered, down, answered, down, answered]) == "exhausted"
    assert cs(False, [down] * 6 + [_attempt(cls="crash_system")]) == "crash_system"


# ---------------------------------------------------------------------------------------------- finding the folder

def test_find_run_dir_takes_the_one_new_folder_of_the_cell_in_the_time_window(tmp_path):
    t0 = datetime(2026, 12, 6, 10, 0, 0, 400000)

    def make(stamp, system="fixed", task="aki_48h", run_index=0, tail="ab12", score=False):
        d = tmp_path / f"{stamp}-{system}-{task}-r{run_index}-{tail}"
        d.mkdir()
        if score:
            (d / "score.json").write_text("{}")
        return d

    find = lambda **kw: failures.find_run_dir(tmp_path, "fixed", "aki_48h", 0, t0, t0 + timedelta(minutes=5), **kw)
    assert find() is None
    old = make("20261206-095900")                               # before the attempt started
    other_cell = make("20261206-100100", task="aki_48h_icu")    # a task whose id only starts the same
    other_index = make("20261206-100100", run_index=1)
    late = make("20261206-100600")                              # after the attempt ended
    assert find() is None
    mine = make("20261206-100000")                              # the folder's stamp drops the microseconds
    assert find() == mine
    assert find(known={mine.name}) is None                      # it was there before the process started
    twin = make("20261206-100200", tail="cd34", score=True)     # another label of the same system, scored by its own run
    assert find() == mine
    (twin / "score.json").unlink()
    assert find() is None                                       # two unscored candidates: do not guess
    assert failures.find_run_dir(tmp_path / "missing", "fixed", "aki_48h", 0, t0, t0) is None
    # every folder of the cell, whatever its time; other tasks and run indices are not the cell's
    assert failures.run_folders(tmp_path, "fixed", "aki_48h", 0) == {old.name, late.name, mine.name, twin.name}
    assert other_cell.name not in failures.run_folders(tmp_path, "fixed", "aki_48h", 0) and other_index.is_dir()


# ---------------------------------------------------------------------------
# The attempt log as a whole: notes that are not attempts, and where every cell of a grid stands
# ---------------------------------------------------------------------------

LOCK_NOTE = {"kind": "lock", "at": "2026-12-10T08:00:00-05:00", "condition": "settled", "R": 3}


def test_a_record_with_a_kind_is_a_note_in_the_log_and_no_attempt():
    assert failures.is_attempt(_attempt()) and not failures.is_attempt(LOCK_NOTE)
    assert not failures.is_attempt([1, 2]) and not failures.is_attempt(None)
    assert failures.attempt_records([_attempt(), LOCK_NOTE, "x", _attempt(attempt=2)]) == [_attempt(), _attempt(attempt=2)]
    assert failures.record_cell({"system": "fixed", "task_id": "t1"}) == ("fixed", "t1", 0)
    assert failures.record_cell({"label": "fixed@g", "system": "fixed", "task_id": "t1", "run_index": 2}) == ("fixed@g", "t1", 2)


def test_the_lock_note_changes_no_rule_that_reads_the_log():
    previous = _attempt(scored=True, error="LLMError: Prompt is too long", end_role="planner")
    current = _attempt(attempt=2, started="2026-12-06T12:00:00", scored=True, error="LLMError: Prompt is too long",
                       end_role="planner")
    note = dict(LOCK_NOTE, started="2026-12-06T11:00:00", calls=5, calls_cached=0)   # a note that looks busy
    assert not failures.provider_answered_since([previous, note], datetime(2026, 12, 6, 10, 30), ("fixed", "t1", 0))
    assert not failures.repeated_system_failure([previous, note], current)


def test_grid_states_is_the_rule_the_runner_plans_by():
    cells = [("single", "t1", 0), ("fixed", "t1", 0), ("single", "t1", 1), ("fixed", "t1", 1), ("single", "t2", 0)]
    attempts = [_attempt(("fixed", "t1", 0), cls="crash_system"),
                _attempt(("single", "t1", 1), cls="infra", calls=4, calls_cached=0),
                _attempt(("fixed", "t1", 1), cls="infra", interrupted=True),              # the keyboard ended it
                LOCK_NOTE]
    states = failures.grid_states(cells, {("single", "t1", 0)}, attempts)
    assert states == {("single", "t1", 0): "scored", ("fixed", "t1", 0): "crash_system", ("single", "t1", 1): "rerun",
                      ("fixed", "t1", 1): "rerun", ("single", "t2", 0): "new"}
    assert failures.SETTLED_STATES == ("scored", "crash_system", "exhausted")
    exhausted = [_attempt(("single", "t2", 0), attempt=n, calls=1, calls_cached=0) for n in (1, 2, 3)]
    assert failures.grid_states(cells[4:], set(), exhausted) == {("single", "t2", 0): "exhausted"}
