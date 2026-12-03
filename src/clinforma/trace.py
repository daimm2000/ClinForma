"""Run traces: one JSON object per line in ``results/runs/<run_id>/trace.jsonl``.

Every LLM call, tool call, question and node transition is logged here (brief §4.6).
Scoring, error analysis and demo replay all read these files. Listeners (for example
the demo UI or a progress printer) receive each record as it is written.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import threading
import time
from collections.abc import Callable
from datetime import date, datetime
from enum import Enum
from pathlib import Path
from typing import Any

from pydantic import BaseModel


def json_default(o: Any) -> Any:
    if isinstance(o, BaseModel):
        return o.model_dump(mode="json")
    if dataclasses.is_dataclass(o) and not isinstance(o, type):
        return dataclasses.asdict(o)
    if isinstance(o, (datetime, date)):
        return o.isoformat()
    if isinstance(o, Enum):
        return o.value
    if isinstance(o, Path):
        return str(o)
    if isinstance(o, (set, frozenset, tuple)):
        return list(o)
    return repr(o)


def sha(text: str, n: int = 12) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:n]


class Trace:
    """Append-only JSONL log for one run. ``run_dir=None`` keeps records in memory only."""

    def __init__(self, run_dir: str | Path | None = None):
        self.run_dir = Path(run_dir) if run_dir is not None else None
        self.path = None
        if self.run_dir is not None:
            self.run_dir.mkdir(parents=True, exist_ok=True)
            self.path = self.run_dir / "trace.jsonl"
        self.records: list[dict] = []
        self.listeners: list[Callable[[dict], None]] = []
        self._lock = threading.Lock()
        self._systems: set[str] = set()
        self._t0 = time.perf_counter()

    def event(self, kind: str, **data: Any) -> dict:
        rec = {"ts": datetime.now().isoformat(timespec="milliseconds"),
               "elapsed_s": round(time.perf_counter() - self._t0, 3), "kind": kind, **data}
        # round-trip through JSON so listeners and the file see the same plain values
        line = json.dumps(rec, default=json_default, ensure_ascii=False)
        rec = json.loads(line)
        with self._lock:
            self.records.append(rec)
            if self.path is not None:
                with self.path.open("a", encoding="utf-8") as f:
                    f.write(line + "\n")
        for listener in list(self.listeners):
            try:
                listener(rec)
            except Exception:  # a broken UI callback must never stop a run
                pass
        return rec

    def system_prompt(self, text: str) -> str:
        """Log a system prompt once per run; return its hash (LLM-call records refer to it)."""
        h = sha(text)
        with self._lock:
            new = h not in self._systems
            self._systems.add(h)
        if new:
            self.event("system_prompt", sha=h, text=text)
        return h


def read_trace(path: str | Path) -> list[dict]:
    p = Path(path)
    if p.is_dir():
        p = p / "trace.jsonl"
    out = []
    with p.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out
