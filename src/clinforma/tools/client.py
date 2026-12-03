"""ToolClient: how agents reach the tools.

Two backends with the same interface:
- "mcp" (default): a stdio connection to ``python -m clinforma.mcp_server``, kept open
  for the life of the client on a background event loop.
- "local": direct in-process calls (fallback, ``--tools local``), so MCP trouble never
  blocks the main line of work.

Every call can be reported to ``on_call(record)`` for the run trace.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import threading
import time
from collections.abc import Callable
from typing import Any

from clinforma.paths import REPO_ROOT
from clinforma.tools import aces_runner, timelines
from clinforma.tools import lookup_codes as lc

LOCAL_TOOLS: dict[str, Callable[..., Any]] = {
    "lookup_codes": lc.lookup_codes,
    "run_aces": aces_runner.run_aces,
    "build_timeline": timelines.build_timeline,
}


class ToolError(RuntimeError):
    pass


class _McpConnection:
    """Owns an event loop thread and an open mcp.Client over stdio."""

    def __init__(self, timeout_s: float):
        from mcp import Client, StdioServerParameters

        self.timeout_s = timeout_s
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, name="clinforma-mcp", daemon=True)
        self.thread.start()
        env = dict(os.environ)
        env["PYTHONPATH"] = str(REPO_ROOT / "src") + os.pathsep + env.get("PYTHONPATH", "")
        params = StdioServerParameters(command=sys.executable, args=["-m", "clinforma.mcp_server"], env=env, cwd=str(REPO_ROOT))
        self.client = Client(params, read_timeout_seconds=timeout_s)
        self._run(self.client.__aenter__())

    def _run(self, coro):
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(self.timeout_s + 30)

    def list_tools(self) -> list[str]:
        res = self._run(self.client.list_tools())
        return [t.name for t in res.tools]

    def call(self, name: str, args: dict) -> Any:
        res = self._run(self.client.call_tool(name, args))
        if res.is_error:
            text = " ".join(getattr(c, "text", "") for c in res.content)
            raise ToolError(f"{name} failed: {text}")
        if res.structured_content is not None:
            sc = res.structured_content
            # MCPServer wraps non-object return values as {"result": ...}
            return sc["result"] if set(sc) == {"result"} else sc
        text = "".join(getattr(c, "text", "") for c in res.content)
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text

    def close(self) -> None:
        try:
            self._run(self.client.__aexit__(None, None, None))
        except Exception:
            pass
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(timeout=5)


class ToolClient:
    """Call ClinForma tools over MCP (default) or in-process."""

    def __init__(self, backend: str = "mcp", *, timeout_s: float = 120.0, on_call: Callable[[dict], None] | None = None):
        if backend not in ("mcp", "local"):
            raise ValueError(f"unknown tool backend {backend!r}; use 'mcp' or 'local'")
        self.backend = backend
        self.on_call = on_call
        self._lock = threading.Lock()  # agents may run in parallel threads; tool calls are serialised
        self._conn = _McpConnection(timeout_s) if backend == "mcp" else None

    def list_tools(self) -> list[str]:
        return self._conn.list_tools() if self._conn else list(LOCAL_TOOLS)

    def call(self, name: str, args: dict) -> Any:
        if name not in LOCAL_TOOLS:
            raise KeyError(f"unknown tool {name!r}; available: {sorted(LOCAL_TOOLS)}")
        t0 = time.perf_counter()
        error = None
        try:
            with self._lock:
                result = self._conn.call(name, args) if self._conn else LOCAL_TOOLS[name](**args)
        except Exception as e:
            error = f"{type(e).__name__}: {e}"
            result = {"ok": False, "error": error}
        if self.on_call:
            self.on_call({"tool": name, "args": args, "result": result, "error": error,
                          "backend": self.backend, "latency_s": round(time.perf_counter() - t0, 3)})
        return result

    def close(self) -> None:
        if self._conn:
            self._conn.close()
            self._conn = None

    def __enter__(self) -> "ToolClient":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
