"""LLM wrapper (brief §4.6): one interface over interchangeable backends.

- ``LLMClient.structured(role, system, prompt, schema)``: one call whose reply must validate
  against a pydantic model. On failure the call is retried (``max_validation_retries``, default 2)
  with the validation error appended to the prompt.
- ``LLMClient.tool_loop(...)``: a JSON-action loop with a step cap. Each step the model returns
  either a tool call or ``finish``; code runs the tool and shows the result in the next prompt.
  The same loop works for every provider, so all systems get the same tools.
- Metering per role (tokens, calls, seconds, USD); a per-run token cap (``BudgetExceeded``,
  checked before each call, so the call that crosses the cap still completes); a billed-spend cap
  across runs (``MAX_USD``, ``SpendCapReached``); an on-disk cache keyed by provider, model,
  effort, system prompt, prompt, schema and run index. Cached replies keep their original usage,
  so a replayed run meters (and hits the token cap) exactly like the live run.

Backends
- ``claude_code``: the local ``claude -p`` CLI (Howie's Claude subscription). Built-in tools off,
  ``--safe-mode`` (no CLAUDE.md, plugins, hooks or MCP servers), run from an empty directory
  outside the repo, structured output via ``--json-schema``. Not billed; the CLI reports a
  list-price-equivalent cost.
- ``gemini``: google-genai with application-default credentials (no API key). Billed.
- ``fake``: scripted replies for tests.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any, Generic, Literal, Optional, TypeVar

import yaml
from pydantic import BaseModel, Field, ValidationError, create_model

from clinforma.paths import REPO_ROOT
from clinforma.paths import cache_dir as default_cache_dir
from clinforma.trace import Trace, json_default, sha

T = TypeVar("T", bound=BaseModel)

PROVIDERS = ("claude_code", "gemini", "fake")


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------

class LLMError(RuntimeError):
    """The backend failed (after transient retries)."""


class LLMValidationError(LLMError):
    """The reply did not validate after all retries."""


class TransientLLMError(LLMError):
    """A failure worth retrying (timeout, overload, rate limit)."""


class BudgetExceeded(RuntimeError):
    """The per-run token cap was reached. The orchestrator returns the best result so far."""


class SpendCapReached(RuntimeError):
    """Billed spend would pass MAX_USD. Stop and ask Howie."""


# ---------------------------------------------------------------------------
# Usage, budget, spend ledger
# ---------------------------------------------------------------------------

@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    calls: int = 0
    seconds: float = 0.0
    usd_list: float = 0.0     # list-price equivalent (what the provider reports)
    usd_billed: float = 0.0   # money actually charged (gemini only)

    @property
    def tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    def add(self, other: "Usage") -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.calls += other.calls
        self.seconds += other.seconds
        self.usd_list += other.usd_list
        self.usd_billed += other.usd_billed

    def to_dict(self) -> dict:
        d = asdict(self)
        d["seconds"] = round(d["seconds"], 3)
        d["usd_list"] = round(d["usd_list"], 6)
        d["usd_billed"] = round(d["usd_billed"], 6)
        d["tokens"] = self.tokens
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Usage":
        return cls(**{k: d[k] for k in ("input_tokens", "output_tokens", "calls", "seconds", "usd_list", "usd_billed") if k in d})


class Budget:
    """Per-run metering by role, with an optional token cap shared by all roles."""

    def __init__(self, token_cap: int | None = None):
        self.token_cap = token_cap
        self.total = Usage()
        self.by_role: dict[str, Usage] = {}
        self._lock = threading.Lock()

    def add(self, role: str, usage: Usage) -> None:
        with self._lock:
            self.total.add(usage)
            self.by_role.setdefault(role, Usage()).add(usage)

    @property
    def exhausted(self) -> bool:
        return self.token_cap is not None and self.total.tokens >= self.token_cap

    def check(self) -> None:
        if self.exhausted:
            raise BudgetExceeded(f"token cap {self.token_cap} reached ({self.total.tokens} tokens used)")

    def to_dict(self) -> dict:
        return {"token_cap": self.token_cap, "total": self.total.to_dict(),
                "by_role": {r: u.to_dict() for r, u in sorted(self.by_role.items())}}


class SpendLedger:
    """Cumulative billed USD across runs and processes (``.cache/spend.json``, file-locked)."""

    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else REPO_ROOT / ".cache" / "spend.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lockfile = self.path.with_suffix(".lock")

    def _read(self) -> dict:
        if not self.path.exists():
            return {"total_usd": 0.0, "by_model": {}}
        return json.loads(self.path.read_text() or "{}") or {"total_usd": 0.0, "by_model": {}}

    def total(self) -> float:
        with open(self._lockfile, "a") as lf:
            fcntl.flock(lf, fcntl.LOCK_SH)
            try:
                return float(self._read().get("total_usd", 0.0))
            finally:
                fcntl.flock(lf, fcntl.LOCK_UN)

    def add(self, usd: float, model: str) -> float:
        with open(self._lockfile, "a") as lf:
            fcntl.flock(lf, fcntl.LOCK_EX)
            try:
                d = self._read()
                d["total_usd"] = round(float(d.get("total_usd", 0.0)) + usd, 6)
                d.setdefault("by_model", {})[model] = round(float(d["by_model"].get(model, 0.0)) + usd, 6)
                tmp = self.path.with_suffix(".tmp")
                tmp.write_text(json.dumps(d, indent=1))
                os.replace(tmp, self.path)
                return d["total_usd"]
            finally:
                fcntl.flock(lf, fcntl.LOCK_UN)

    def check(self, max_usd: float, margin: float = 0.25) -> None:
        total = self.total()
        if total + margin > max_usd:
            raise SpendCapReached(f"billed LLM spend ${total:.2f} is within ${margin:.2f} of MAX_USD=${max_usd:.2f}; "
                                  "stop and ask Howie before spending more")


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class LLMConfig:
    provider: str = "claude_code"
    model: str = "claude-sonnet-5-5"
    effort: str = "low"                 # claude --effort, or gemini thinking level
    timeout_s: float = 600.0
    max_validation_retries: int = 2
    max_transient_retries: int = 3
    claude_cli: str = "claude"
    gcp_project: str | None = None
    gcp_location: str = "global"
    usd_per_mtok_in: float = 1.50
    usd_per_mtok_out: float = 7.50
    max_usd: float = 50.0

    def __post_init__(self):
        if self.provider not in PROVIDERS:
            raise ValueError(f"unknown LLM provider {self.provider!r}; use one of {PROVIDERS}")

    @classmethod
    def from_env(cls, env_file: str | Path | None = None, **overrides: Any) -> "LLMConfig":
        """Read ``.env`` (without exporting it) and the process environment; overrides win.

        The process environment beats ``.env``. ``None`` overrides are ignored.
        """
        from dotenv import dotenv_values

        path = Path(env_file) if env_file else REPO_ROOT / ".env"
        env = {k: v for k, v in dotenv_values(path).items() if v is not None} if path.exists() else {}
        env.update(os.environ)
        overrides = {k: v for k, v in overrides.items() if v is not None}
        provider = overrides.pop("provider", None) or env.get("LLM_PROVIDER", "claude_code")
        if provider == "gemini":
            model, effort = env.get("GEMINI_MODEL", "gemini-3.8-flash"), env.get("GEMINI_THINKING_LEVEL", "low")
        else:
            model, effort = env.get("LLM_MODEL", "claude-sonnet-5-5"), env.get("LLM_EFFORT", "low")
        cfg = cls(
            provider=provider, model=model, effort=effort,
            claude_cli=env.get("CLAUDE_CLI", "claude"),
            gcp_project=env.get("GOOGLE_CLOUD_PROJECT"),
            gcp_location=env.get("GOOGLE_CLOUD_LOCATION", "global"),
            usd_per_mtok_in=float(env.get("GEMINI_USD_PER_MTOK_IN", 1.50)),
            usd_per_mtok_out=float(env.get("GEMINI_USD_PER_MTOK_OUT", 7.50)),
            max_usd=float(env.get("MAX_USD", 50)),
        )
        return replace(cfg, **overrides)

    def describe(self) -> dict:
        return {"provider": self.provider, "model": self.model, "effort": self.effort,
                "max_validation_retries": self.max_validation_retries}


# ---------------------------------------------------------------------------
# Backends
# ---------------------------------------------------------------------------

@dataclass
class RawReply:
    data: Any                 # the parsed JSON reply (None if unparseable)
    text: str                 # raw text, for error messages
    usage: Usage
    model: str
    meta: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"data": self.data, "text": self.text, "usage": self.usage.to_dict(), "model": self.model, "meta": self.meta}

    @classmethod
    def from_dict(cls, d: dict) -> "RawReply":
        return cls(d.get("data"), d.get("text", ""), Usage.from_dict(d.get("usage", {})), d.get("model", ""), d.get("meta", {}))


def _parse_json(text: str) -> Any:
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return None


_LIMIT_WORDS = ("rate limit", "rate_limit", "overloaded", "usage limit", "limit reached", "429", "529", "503", "timeout")


CLAUDE_REPLY_FORMAT = """

# Reply format
You have exactly one tool: StructuredOutput. Reply by calling StructuredOutput once with the complete reply
object. Any other name mentioned in the conversation (for example an action name) is not a tool; never call it."""


class ClaudeCodeBackend:
    """``claude -p`` with structured output. Each call is a fresh, stateless session.

    The CLI exposes structured output as a tool named StructuredOutput. Without the reply-format note the model
    first tries to call action names from the prompt as tools (``No such tool available``), which costs extra
    turns; the note is appended to every system prompt (verified Dec 3: 2 turns instead of 3-4).
    """

    name = "claude_code"
    billed = False
    version = 2  # part of the cache key: bump when the command or system-prompt suffix changes

    def __init__(self, cfg: LLMConfig):
        self.cfg = cfg
        self.cli = shutil.which(cfg.claude_cli) or cfg.claude_cli
        # outside the repo, so the CLI discovers no CLAUDE.md (``--safe-mode`` also disables it)
        self.workdir = Path(tempfile.gettempdir()) / "clinforma-claude-cwd"
        self.workdir.mkdir(parents=True, exist_ok=True)

    def _env(self) -> dict:
        env = dict(os.environ)
        # never let a key from the environment switch the CLI from the subscription to paid API use
        for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
            env.pop(k, None)
        return env

    def command(self, system: str, schema: dict) -> list[str]:
        return [self.cli, "-p", "--model", self.cfg.model, "--effort", self.cfg.effort,
                "--output-format", "json", "--tools", "", "--safe-mode", "--no-session-persistence",
                "--system-prompt", system + CLAUDE_REPLY_FORMAT, "--json-schema", json.dumps(schema)]

    def call(self, system: str, prompt: str, schema: dict, max_output_tokens: int | None = None) -> RawReply:
        t0 = time.perf_counter()
        try:
            proc = subprocess.run(self.command(system, schema), input=prompt, capture_output=True, text=True,
                                  timeout=self.cfg.timeout_s, cwd=self.workdir, env=self._env())
        except subprocess.TimeoutExpired as e:
            raise TransientLLMError(f"claude CLI timed out after {self.cfg.timeout_s:.0f}s") from e
        except FileNotFoundError as e:
            raise LLMError(f"claude CLI not found ({self.cli}); install Claude Code or set CLAUDE_CLI") from e
        secs = time.perf_counter() - t0
        out = (proc.stdout or "").strip()
        res = _parse_json(out) if out else None
        if res is None and out:
            res = _parse_json(out.splitlines()[-1])
        if not isinstance(res, dict):
            raise TransientLLMError(f"claude CLI exit {proc.returncode}: {((proc.stderr or '') + out)[-600:]}")
        usage = self._usage(res, secs)
        text = res.get("result")
        text = text if isinstance(text, str) else json.dumps(text, default=json_default)
        meta = {k: res.get(k) for k in ("subtype", "num_turns", "duration_ms", "stop_reason")}
        if res.get("is_error"):
            subtype = str(res.get("subtype") or "")
            if "structured" in subtype:  # the model never produced valid structured output: retry with feedback
                return RawReply(None, text or subtype, usage, self.cfg.model, meta)
            msg = f"claude CLI error ({subtype}): {text[:500]}"
            if any(w in msg.lower() for w in _LIMIT_WORDS) or res.get("api_error_status"):
                raise TransientLLMError(msg)
            raise LLMError(msg)
        data = res.get("structured_output")
        if data is None:
            data = _parse_json(text)
        return RawReply(data, text, usage, self.cfg.model, meta)

    def _usage(self, res: dict, secs: float) -> Usage:
        mu = res.get("modelUsage") or {}
        main = mu.get(self.cfg.model)
        if main is None:
            cands = [v for k, v in mu.items() if k.startswith(self.cfg.model)]
            main = cands[0] if cands else None
        if main is not None:
            inp = int(main.get("inputTokens", 0)) + int(main.get("cacheCreationInputTokens", 0)) + int(main.get("cacheReadInputTokens", 0))
            out = int(main.get("outputTokens", 0))
        else:
            u = res.get("usage") or {}
            inp = int(u.get("input_tokens", 0)) + int(u.get("cache_creation_input_tokens", 0)) + int(u.get("cache_read_input_tokens", 0))
            out = int(u.get("output_tokens", 0))
        return Usage(inp, out, 1, secs, float(res.get("total_cost_usd") or 0.0), 0.0)


class GeminiBackend:
    """Gemini on the Gemini Enterprise Agent Platform with application-default credentials."""

    name = "gemini"
    billed = True

    def __init__(self, cfg: LLMConfig):
        self.cfg = cfg
        self._client = None

    def client(self):
        if self._client is None:
            from google import genai
            from google.genai import types

            self._client = genai.Client(enterprise=True, project=self.cfg.gcp_project, location=self.cfg.gcp_location,
                                        http_options=types.HttpOptions(timeout=int(self.cfg.timeout_s * 1000)))
        return self._client

    def call(self, system: str, prompt: str, schema: dict, max_output_tokens: int | None = None) -> RawReply:
        from google.genai import errors, types

        conf = types.GenerateContentConfig(
            system_instruction=system,
            response_mime_type="application/json",
            response_json_schema=schema,
            thinking_config=types.ThinkingConfig(thinking_level=self.cfg.effort.upper()),
            max_output_tokens=max_output_tokens or 32768,
        )
        t0 = time.perf_counter()
        try:
            r = self.client().models.generate_content(model=self.cfg.model, contents=prompt, config=conf)
        except errors.APIError as e:
            if getattr(e, "code", None) in (408, 429, 500, 502, 503, 504):
                raise TransientLLMError(f"gemini {e.code}: {str(e)[:400]}") from e
            raise LLMError(f"gemini: {str(e)[:600]}") from e
        except Exception as e:  # network errors, timeouts
            name = type(e).__name__.lower()
            if "timeout" in name or "connect" in name or "network" in name:
                raise TransientLLMError(f"gemini {type(e).__name__}: {e}") from e
            raise
        secs = time.perf_counter() - t0
        u = r.usage_metadata
        inp = int(getattr(u, "prompt_token_count", 0) or 0)
        out = int(getattr(u, "candidates_token_count", 0) or 0) + int(getattr(u, "thoughts_token_count", 0) or 0)
        usd = inp * self.cfg.usd_per_mtok_in / 1e6 + out * self.cfg.usd_per_mtok_out / 1e6
        text = r.text or ""
        finish = str(r.candidates[0].finish_reason) if r.candidates else None
        return RawReply(_parse_json(text), text, Usage(inp, out, 1, secs, usd, usd), self.cfg.model, {"finish_reason": finish})


class FakeBackend:
    """Scripted backend for tests.

    ``responder(system, prompt, schema) -> dict | str | BaseModel`` or a list of replies used in
    order. A string reply is parsed as JSON when possible (so tests can return invalid replies).
    """

    name = "fake"
    billed = False

    def __init__(self, responder: Callable[[str, str, dict], Any] | list):
        self.responder = responder
        self.queue = list(responder) if isinstance(responder, list) else None
        self.calls: list[dict] = []

    def call(self, system: str, prompt: str, schema: dict, max_output_tokens: int | None = None) -> RawReply:
        self.calls.append({"system": system, "prompt": prompt, "schema": schema})
        if self.queue is not None:
            if not self.queue:
                raise LLMError("FakeBackend: no scripted replies left")
            out = self.queue.pop(0)
        else:
            out = self.responder(system, prompt, schema)
        if isinstance(out, Exception):
            raise out
        if isinstance(out, BaseModel):
            out = out.model_dump(mode="json")
        if isinstance(out, str):
            text, data = out, _parse_json(out)
        else:
            text, data = json.dumps(out, default=json_default), out
        usage = Usage((len(system) + len(prompt)) // 4, max(1, len(text) // 4), 1, 0.0, 0.0, 0.0)
        return RawReply(data, text, usage, "fake")


def make_backend(cfg: LLMConfig):
    if cfg.provider == "claude_code":
        return ClaudeCodeBackend(cfg)
    if cfg.provider == "gemini":
        return GeminiBackend(cfg)
    raise ValueError("the fake provider needs an explicit FakeBackend(responder)")


# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------

class ResponseCache:
    def __init__(self, root: str | Path):
        self.root = Path(root)

    @staticmethod
    def key(**parts: Any) -> str:
        blob = json.dumps(parts, sort_keys=True, ensure_ascii=False, default=json_default)
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()

    def _path(self, key: str) -> Path:
        return self.root / key[:2] / f"{key}.json"

    def get(self, key: str) -> RawReply | None:
        p = self._path(key)
        if not p.exists():
            return None
        try:
            return RawReply.from_dict(json.loads(p.read_text()))
        except (json.JSONDecodeError, OSError):
            return None

    def put(self, key: str, reply: RawReply) -> None:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(reply.to_dict(), default=json_default))
        os.replace(tmp, p)


# ---------------------------------------------------------------------------
# Tool loop pieces
# ---------------------------------------------------------------------------

class ToolArgError(ValueError):
    """Bad arguments for a tool; the message goes back to the model."""


@dataclass
class Tool:
    name: str
    description: str          # what it does and its arguments; shown to the model
    run: Callable[[dict], Any]


@dataclass
class LoopResult(Generic[T]):
    final: T | None
    steps: list[dict]
    stopped: str              # "finish" | "step_cap"


LOOP_RULES = """You work in steps. In each step you return one structured reply: set `action` to one of the actions
below and `args` to its arguments. The system runs the action and shows you its result in the next step. The
actions are not tools you can call yourself: never try to call them directly; only name them in `action`. When
you are done, set `action` to `finish`, leave `args` empty and fill `final`."""

RETRY_TEMPLATE = """

## Your previous reply was rejected
Reply (truncated):
{reply}

Problem:
{error}

Reply again with a corrected object that satisfies the schema and the problem above."""


def clip(text: str, n: int) -> str:
    if len(text) <= n:
        return text
    return text[: n - 60] + f"\n... [truncated, {len(text) - n + 60} more characters]"


def brief_error(e: Exception, n: int = 1500) -> str:
    if isinstance(e, ValidationError):
        parts = []
        for err in e.errors()[:8]:
            loc = ".".join(str(x) for x in err.get("loc", ()))
            parts.append(f"- {loc or '(root)'}: {err.get('msg')}")
        return clip("\n".join(parts), n)
    return clip(str(e), n)


class _LiteralBlockDumper(yaml.SafeDumper):
    pass


def _str_presenter(dumper, data):
    if "\n" in data:
        return dumper.represent_scalar("tag:yaml.org,2002:str", data, style="|")
    return dumper.represent_scalar("tag:yaml.org,2002:str", data)


_LiteralBlockDumper.add_representer(str, _str_presenter)


def to_yaml(obj: Any) -> str:
    """Readable YAML for prompts (multi-line strings as literal blocks)."""
    plain = json.loads(json.dumps(obj, default=json_default))
    return yaml.dump(plain, Dumper=_LiteralBlockDumper, sort_keys=False, allow_unicode=True, width=120).rstrip()


def to_text(obj: Any) -> str:
    if isinstance(obj, str):
        return obj
    return to_yaml(obj)


# ---------------------------------------------------------------------------
# Client
# ---------------------------------------------------------------------------

class LLMClient:
    def __init__(self, cfg: LLMConfig, *, budget: Budget | None = None, trace: Trace | None = None,
                 use_cache: bool = True, cache_root: str | Path | None = None, run_index: int = 0,
                 cache_scope: str = "",
                 backend: Any = None, ledger: SpendLedger | None = None,
                 retry_delays: tuple[float, ...] = (5.0, 20.0, 60.0)):
        self.cfg = cfg
        self.backend = backend if backend is not None else make_backend(cfg)
        self.budget = budget or Budget()
        self.trace = trace
        self.cache = ResponseCache(cache_root or default_cache_dir()) if use_cache else None
        self.run_index = run_index
        self.cache_scope = cache_scope  # the system: systems never share cached replies
        self.ledger = ledger or (SpendLedger() if getattr(self.backend, "billed", False) else None)
        self.retry_delays = retry_delays

    def describe(self) -> dict:
        return {**self.cfg.describe(), "run_index": self.run_index, "cache": self.cache is not None,
                "cache_scope": self.cache_scope,
                "token_cap": self.budget.token_cap}

    # -- one call ------------------------------------------------------------
    def _backend_call(self, system: str, prompt: str, schema: dict, max_output_tokens: int | None) -> RawReply:
        attempt = 0
        while True:
            try:
                return self.backend.call(system, prompt, schema, max_output_tokens)
            except TransientLLMError as e:
                if attempt >= self.cfg.max_transient_retries:
                    raise LLMError(f"giving up after {attempt + 1} attempts: {e}") from e
                delay = self.retry_delays[min(attempt, len(self.retry_delays) - 1)] if self.retry_delays else 0
                if self.trace:
                    self.trace.event("llm_retry", error=str(e)[:500], attempt=attempt + 1, delay_s=delay)
                time.sleep(delay)
                attempt += 1

    def call_raw(self, role: str, system: str, prompt: str, schema: dict, max_output_tokens: int | None = None) -> RawReply:
        self.budget.check()
        key = ResponseCache.key(provider=self.cfg.provider, model=self.cfg.model, effort=self.cfg.effort,
                                system=system, prompt=prompt, schema=schema, run_index=self.run_index,
                                scope=self.cache_scope,
                                backend_version=getattr(self.backend, "version", 1))
        reply = self.cache.get(key) if self.cache else None
        cached = reply is not None
        if reply is None:
            if self.ledger is not None:
                self.ledger.check(self.cfg.max_usd)
            reply = self._backend_call(system, prompt, schema, max_output_tokens)
            if self.ledger is not None and reply.usage.usd_billed:
                self.ledger.add(reply.usage.usd_billed, self.cfg.model)
            if self.cache:
                self.cache.put(key, reply)
        self.budget.add(role, reply.usage)
        if self.trace:
            sys_sha = self.trace.system_prompt(system)
            self.trace.event("llm_call", role=role, schema=schema.get("title"), system_sha=sys_sha,
                             prompt=prompt, output=reply.data if reply.data is not None else reply.text,
                             usage=reply.usage.to_dict(), cached=cached, model=reply.model, meta=reply.meta,
                             cache_key=key[:16])
        return reply

    def structured(self, role: str, system: str, prompt: str, schema: type[T], *,
                   check: Callable[[T], None] | None = None, max_output_tokens: int | None = None,
                   fallback: Callable[[T, str], T] | None = None) -> T:
        """One validated reply. ``check`` may raise ValueError to reject a reply that the schema allows.

        ``fallback(reply, error)``: when every attempt is rejected, the latest reply that the schema accepted
        (only ``check`` rejected it) is repaired by code instead of failing the run; the trace records it.
        """
        js = schema.model_json_schema()
        p = prompt
        last = ""
        parsed: tuple[T, str] | None = None
        for attempt in range(self.cfg.max_validation_retries + 1):
            reply = self.call_raw(role, system, p, js, max_output_tokens)
            obj = None
            try:
                obj = schema.model_validate(reply.data) if reply.data is not None else schema.model_validate_json(reply.text)
                if check is not None:
                    check(obj)
                return obj
            except ValueError as e:  # pydantic ValidationError is a ValueError
                last = brief_error(e)
                if obj is not None:
                    parsed = (obj, last)
                shown = json.dumps(reply.data, default=json_default) if reply.data is not None else reply.text
                p = prompt + RETRY_TEMPLATE.format(reply=clip(shown or "(empty)", 3000), error=last)
                if self.trace:
                    self.trace.event("validation_error", role=role, attempt=attempt + 1, error=last)
        if fallback is not None and parsed is not None:
            if self.trace:
                self.trace.event("check_fallback", role=role, error=parsed[1])
            return fallback(*parsed)
        raise LLMValidationError(f"{role}: no valid reply after {self.cfg.max_validation_retries + 1} attempts: {last}")

    # -- tool loop -----------------------------------------------------------
    def tool_loop(self, role: str, system: str, task: str, tools: list[Tool], final_schema: type[T], *,
                  max_steps: int, accept: Callable[[T], str | None] | None = None,
                  observation_chars: int = 4000) -> LoopResult[T]:
        """Run a JSON-action loop until ``finish`` is accepted or ``max_steps`` tool steps are used.

        ``accept(final)`` returns None to accept or an error message, which goes back to the
        model as the step's result. After the step cap, one last call must return the final object.
        """
        names = [t.name for t in tools]
        if "finish" in names:
            raise ValueError("'finish' is reserved")
        by_name = {t.name: t for t in tools}
        step_model = create_model(
            f"{final_schema.__name__}Step",
            thought=(str, Field(description="One or two sentences: what you learned and why you take this action.")),
            action=(Literal[tuple(names + ["finish"])], Field(description="The action to run in this step, or finish")),
            args=(dict[str, Any], Field(default_factory=dict, description="The action's arguments ({} for finish)")),
            final=(Optional[final_schema], Field(default=None, description="Required when action is finish; null otherwise")),
        )
        tool_doc = "\n\n".join(f"### {t.name}\n{t.description.strip()}" for t in tools)
        header = (f"{task.rstrip()}\n\n## Actions\n{LOOP_RULES}\n\n{tool_doc}\n")
        history: list[str] = []
        steps: list[dict] = []
        for i in range(max_steps):
            prompt = self._loop_prompt(header, history, f"Step {i + 1} of at most {max_steps}. Return the next step.")
            step = self.structured(role, system, prompt, step_model)
            if step.action == "finish":
                if step.final is None:
                    obs = "ERROR: action finish needs `final`."
                else:
                    err = accept(step.final) if accept else None
                    if err is None:
                        steps.append({"i": i, "action": "finish", "thought": step.thought})
                        if self.trace:
                            self.trace.event("tool_step", role=role, step=i + 1, action="finish", thought=step.thought,
                                             args={}, observation="accepted")
                        return LoopResult(step.final, steps, "finish")
                    obs = f"REJECTED: {err}"
            else:
                try:
                    obs = clip(to_text(by_name[step.action].run(dict(step.args))), observation_chars)
                except ToolArgError as e:
                    obs = f"ERROR: {e}"
                except Exception as e:  # a tool failure is information for the model, not a crash
                    obs = f"ERROR: {type(e).__name__}: {e}"
            args_shown = {} if step.action == "finish" else step.args
            history.append(f"### Step {i + 1}\nthought: {step.thought}\naction: {step.action}\n"
                           + (f"args:\n{to_yaml(args_shown)}\n" if args_shown else "")
                           + (f"final:\n{to_yaml(step.final)}\n" if step.action == "finish" and step.final is not None else "")
                           + f"result:\n{obs}")
            steps.append({"i": i, "action": step.action, "thought": step.thought, "args": args_shown, "observation": obs})
            if self.trace:
                self.trace.event("tool_step", role=role, step=i + 1, action=step.action, thought=step.thought,
                                 args=args_shown, observation=obs)
        prompt = self._loop_prompt(header, history, "You have used all tool steps. Return your final answer now.")
        final = self.structured(role, system, prompt, final_schema)
        err = accept(final) if accept else None
        if self.trace:
            self.trace.event("tool_step", role=role, step=max_steps + 1, action="forced_finish", thought="",
                             args={}, observation=err or "accepted")
        steps.append({"i": max_steps, "action": "forced_finish", "observation": err or "accepted"})
        return LoopResult(final, steps, "step_cap")

    @staticmethod
    def _loop_prompt(header: str, history: list[str], instruction: str) -> str:
        hist = "\n\n".join(history) if history else "(no steps yet)"
        return f"{header}\n## History\n{hist}\n\n## Now\n{instruction}"


def prompt_sha(text: str) -> str:
    return sha(text)
