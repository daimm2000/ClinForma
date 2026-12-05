import json
import os

import pytest
from pydantic import BaseModel, Field

from clinforma.llm import (
    Budget,
    BudgetExceeded,
    ClaudeCodeBackend,
    FakeBackend,
    LLMClient,
    LLMConfig,
    LLMValidationError,
    SpendCapReached,
    SpendLedger,
    Tool,
    ToolArgError,
    TransientLLMError,
    Usage,
)
from clinforma.trace import Trace, read_trace


class Answer(BaseModel):
    code: str
    n: int = Field(ge=0)


def fake_cfg(**kw):
    return LLMConfig(provider="fake", model="fake", **kw)


def client(replies, tmp_path, **kw):
    kw.setdefault("use_cache", False)
    return LLMClient(fake_cfg(), backend=FakeBackend(replies), cache_root=tmp_path / "cache", retry_delays=(0,), **kw)


def test_structured_validates_and_meters(tmp_path):
    c = client([{"code": "MEDS_BIRTH", "n": 3}], tmp_path)
    out = c.structured("planner", "sys", "prompt", Answer)
    assert out == Answer(code="MEDS_BIRTH", n=3)
    assert c.budget.by_role["planner"].calls == 1
    assert c.budget.total.tokens > 0


def test_validation_retry_includes_error(tmp_path):
    backend = FakeBackend([{"code": "X", "n": -1}, "not json", {"code": "X", "n": 2}])
    c = LLMClient(fake_cfg(), backend=backend, use_cache=False, retry_delays=(0,))
    assert c.structured("r", "sys", "base prompt", Answer).n == 2
    assert len(backend.calls) == 3
    second = backend.calls[1]["prompt"]
    assert second.startswith("base prompt") and "rejected" in second and "n" in second
    assert c.budget.by_role["r"].calls == 3


def test_validation_gives_up(tmp_path):
    c = client(["{}", "{}", "{}"], tmp_path)
    with pytest.raises(LLMValidationError):
        c.structured("r", "sys", "p", Answer)


def test_check_callback_rejects(tmp_path):
    backend = FakeBackend([{"code": "BAD", "n": 1}, {"code": "GOOD", "n": 1}])
    c = LLMClient(fake_cfg(), backend=backend, use_cache=False)

    def check(a: Answer):
        if a.code != "GOOD":
            raise ValueError("code must be GOOD")

    assert c.structured("r", "s", "p", Answer, check=check).code == "GOOD"
    assert "code must be GOOD" in backend.calls[1]["prompt"]


def test_check_fallback_repairs_the_last_reply_that_parsed(tmp_path):
    tr = Trace(tmp_path / "run")
    backend = FakeBackend([{"code": "BAD", "n": 1}, {"code": "WORSE", "n": 2}, "not json"])
    c = LLMClient(fake_cfg(), backend=backend, use_cache=False, retry_delays=(0,), trace=tr)

    def check(a: Answer):
        raise ValueError(f"code {a.code} must be GOOD")

    out = c.structured("r", "s", "p", Answer, check=check,
                       fallback=lambda a, err: a.model_copy(update={"code": f"FIXED {a.code} ({err})"}))
    assert out == Answer(code="FIXED WORSE (code WORSE must be GOOD)", n=2) and len(backend.calls) == 3
    ev = [r for r in read_trace(tmp_path / "run") if r["kind"] == "check_fallback"]
    assert len(ev) == 1 and ev[0]["role"] == "r" and ev[0]["error"] == "code WORSE must be GOOD"


def test_check_fallback_needs_a_reply_that_parsed(tmp_path):
    c = client(["{}", "{}", "{}"], tmp_path)
    with pytest.raises(LLMValidationError):
        c.structured("r", "s", "p", Answer, check=lambda a: None, fallback=lambda a, err: a)


def test_cache_hit_keeps_usage_and_respects_run_index(tmp_path):
    backend = FakeBackend(lambda s, p, sch: {"code": "A", "n": 1})
    c1 = LLMClient(fake_cfg(), backend=backend, cache_root=tmp_path / "c")
    c1.structured("r", "s", "p", Answer)
    c2 = LLMClient(fake_cfg(), backend=backend, cache_root=tmp_path / "c")
    c2.structured("r", "s", "p", Answer)
    assert len(backend.calls) == 1                      # second client hit the cache
    assert c2.budget.total.tokens == c1.budget.total.tokens > 0
    c3 = LLMClient(fake_cfg(), backend=backend, cache_root=tmp_path / "c", run_index=1)
    c3.structured("r", "s", "p", Answer)
    assert len(backend.calls) == 2                      # another run index misses
    for _ in range(2):                                  # another system (scope) misses once, then hits
        LLMClient(fake_cfg(), backend=backend, cache_root=tmp_path / "c", cache_scope="adaptive").structured(
            "r", "s", "p", Answer)
    assert len(backend.calls) == 3


def test_token_cap(tmp_path):
    c = client(lambda s, p, sch: {"code": "A", "n": 1}, tmp_path, budget=Budget(token_cap=10))
    c.structured("r", "s", "x" * 100, Answer)          # crosses the cap but completes
    with pytest.raises(BudgetExceeded):
        c.structured("r", "s", "p", Answer)


def test_transient_retry(tmp_path):
    c = client([TransientLLMError("overloaded"), {"code": "A", "n": 1}], tmp_path)
    assert c.structured("r", "s", "p", Answer).code == "A"


class _Billed(FakeBackend):
    billed = True

    def call(self, *a, **k):
        r = super().call(*a, **k)
        r.usage.usd_billed = r.usage.usd_list = 0.2
        return r


def test_spend_ledger_caps_billed_calls(tmp_path):
    ledger = SpendLedger(tmp_path / "spend.json")
    c = LLMClient(fake_cfg(max_usd=0.6), backend=_Billed(lambda s, p, sch: {"code": "A", "n": 1}),
                  use_cache=False, ledger=ledger)
    c.structured("r", "s", "p1", Answer)
    c.structured("r", "s", "p2", Answer)
    assert ledger.total() == pytest.approx(0.4)
    with pytest.raises(SpendCapReached):            # 0.4 spent + 0.25 margin > 0.6
        c.structured("r", "s", "p3", Answer)


def test_trace_logs_calls(tmp_path):
    tr = Trace(tmp_path / "run")
    c = client(lambda s, p, sch: {"code": "A", "n": 1}, tmp_path, trace=tr)
    c.structured("auditor", "system text", "p1", Answer)
    c.structured("auditor", "system text", "p2", Answer)
    recs = read_trace(tmp_path / "run")
    kinds = [r["kind"] for r in recs]
    assert kinds.count("system_prompt") == 1 and kinds.count("llm_call") == 2
    call = [r for r in recs if r["kind"] == "llm_call"][0]
    assert call["role"] == "auditor" and call["output"] == {"code": "A", "n": 1} and call["usage"]["calls"] == 1


class Final(BaseModel):
    answer: str


def test_tool_loop_runs_tools_and_finishes(tmp_path):
    seen = []

    def lookup(args):
        if "query" not in args:
            raise ToolArgError("lookup needs query")
        seen.append(args["query"])
        return {"codes": ["MEDS_DEATH"]}

    script = [
        {"thought": "bad args", "action": "lookup", "args": {}},
        {"thought": "look up", "action": "lookup", "args": {"query": "death"}},
        {"thought": "done", "action": "finish", "args": {}, "final": {"answer": "wrong"}},
        {"thought": "done", "action": "finish", "args": {}, "final": {"answer": "MEDS_DEATH"}},
    ]
    backend = FakeBackend(script)
    c = LLMClient(fake_cfg(), backend=backend, use_cache=False)
    res = c.tool_loop("single", "sys", "Find the death code.", [Tool("lookup", "lookup(query)", lookup)], Final,
                      max_steps=6, accept=lambda f: None if f.answer == "MEDS_DEATH" else "not a code")
    assert res.stopped == "finish" and res.final.answer == "MEDS_DEATH"
    assert seen == ["death"]
    assert "lookup needs query" in backend.calls[1]["prompt"]
    assert "MEDS_DEATH" in backend.calls[2]["prompt"]          # tool result shown in the next step
    assert "REJECTED: not a code" in backend.calls[3]["prompt"]


def test_tool_loop_step_cap_forces_final(tmp_path):
    script = [{"thought": "t", "action": "lookup", "args": {"query": "x"}}] * 2 + [{"answer": "forced"}]
    c = LLMClient(fake_cfg(), backend=FakeBackend(script), use_cache=False)
    res = c.tool_loop("single", "sys", "task", [Tool("lookup", "d", lambda a: "ok")], Final, max_steps=2)
    assert res.stopped == "step_cap" and res.final.answer == "forced"


CLI_RESULT = {
    "type": "result", "subtype": "success", "is_error": False, "num_turns": 2, "duration_ms": 3090,
    "result": "{}", "structured_output": {"code": "HOSPITAL_ADMISSION", "n": 1}, "total_cost_usd": 0.007638,
    "usage": {"input_tokens": 2, "cache_creation_input_tokens": 1121, "cache_read_input_tokens": 0, "output_tokens": 216},
    "modelUsage": {
        "claude-haiku-4-5-20251001": {"inputTokens": 915, "outputTokens": 15, "cacheReadInputTokens": 0,
                                      "cacheCreationInputTokens": 0, "costUSD": 0.00099},
        "claude-sonnet-5-5": {"inputTokens": 2, "outputTokens": 216, "cacheReadInputTokens": 0,
                              "cacheCreationInputTokens": 1121, "costUSD": 0.006648},
    },
}


def test_claude_usage_counts_main_model_only():
    b = ClaudeCodeBackend(LLMConfig(provider="claude_code", model="claude-sonnet-5-5"))
    u = b._usage(CLI_RESULT, 3.1)
    assert (u.input_tokens, u.output_tokens, u.calls) == (1123, 216, 1)
    assert u.usd_list == pytest.approx(0.007638) and u.usd_billed == 0


def test_claude_backend_parses_cli_output(monkeypatch):
    import subprocess

    b = ClaudeCodeBackend(LLMConfig(provider="claude_code", model="claude-sonnet-5-5"))
    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"], seen["env"], seen["input"] = cmd, kw["env"], kw["input"]
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(CLI_RESULT), stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-real")
    r = b.call("sys", "the prompt", Answer.model_json_schema())
    assert r.data == {"code": "HOSPITAL_ADMISSION", "n": 1}
    assert "ANTHROPIC_API_KEY" not in seen["env"]
    assert seen["input"] == "the prompt"
    for flag in ("--safe-mode", "--no-session-persistence", "--json-schema", "--system-prompt"):
        assert flag in seen["cmd"]
    assert seen["cmd"][seen["cmd"].index("--tools") + 1] == ""


def test_config_from_env(tmp_path, monkeypatch):
    for k in ("LLM_PROVIDER", "LLM_MODEL", "LLM_EFFORT", "GEMINI_MODEL", "MAX_USD"):
        monkeypatch.delenv(k, raising=False)
    env = tmp_path / ".env"
    env.write_text("LLM_PROVIDER=claude_code\nLLM_MODEL=claude-haiku-5-5\nGEMINI_MODEL=gemini-x\nMAX_USD=12\n")
    cfg = LLMConfig.from_env(env)
    assert (cfg.provider, cfg.model, cfg.max_usd) == ("claude_code", "claude-haiku-5-5", 12.0)
    g = LLMConfig.from_env(env, provider="gemini")
    assert (g.provider, g.model) == ("gemini", "gemini-x")
    assert LLMConfig.from_env(env, model=None, effort="high").effort == "high"
    with pytest.raises(ValueError):
        LLMConfig(provider="openai")


def test_usage_roundtrip():
    u = Usage(10, 5, 1, 0.5, 0.01, 0.0)
    assert Usage.from_dict(u.to_dict()) == u and u.to_dict()["tokens"] == 15


class Ping(BaseModel):
    code_prefix: str
    reason: str


@pytest.mark.live
@pytest.mark.parametrize("provider", ["claude_code", "gemini"])
def test_live_structured(provider, tmp_path):
    cfg = LLMConfig.from_env(provider=provider)
    c = LLMClient(cfg, use_cache=False, ledger=SpendLedger())
    out = c.structured("ping", "You answer briefly.",
                       "In MEDS data, which code prefix marks a hospital admission? One short reason.", Ping)
    assert "ADMISSION" in out.code_prefix.upper()
    assert c.budget.total.calls == 1 and c.budget.total.output_tokens > 0
