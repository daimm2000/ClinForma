"""Auditor v2 (variant ``audit_v2``): a guarded record-rule audit wave after the unchanged v1 adaptive loop.

A labelled, exploratory arm of the adaptive system only (docs/audit_v2.md). Nothing under provenance.FROZEN_PATHS
changes: the wave lives here, loads its prompts by path, and is switched on only inside ``enabled()``, which swaps
``workflow.run_adaptive`` for ``wave.run_adaptive_v2`` and restores it on exit. The wrapper
``python -m clinforma.variants.audit_v2 <run.py args>`` is the only entry point. Importing this package has no side
effects.
"""

from __future__ import annotations

import hashlib
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from clinforma.agents import workflow

VARIANT = "audit_v2"
PACKAGE_DIR = Path(__file__).resolve().parent
_V1 = workflow.run_adaptive          # v1's adaptive policy, captured at import
_swap_lock = threading.Lock()
_active = False


def stamp() -> dict[str, str]:
    """{path relative to this package: sha256[:12]} for every .py and .md file of the package."""
    out = {}
    for p in sorted(PACKAGE_DIR.rglob("*")):
        if p.is_file() and p.suffix in (".py", ".md") and "__pycache__" not in p.parts:
            out[p.relative_to(PACKAGE_DIR).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()[:12]
    return out


@contextmanager
def enabled() -> Iterator[None]:
    """Run the adaptive system with the wave inside this block (process-global; nesting is refused)."""
    global _active
    from clinforma.variants.audit_v2.wave import run_adaptive_v2

    with _swap_lock:
        if _active or workflow.run_adaptive is not _V1:
            raise RuntimeError("audit_v2 is already enabled, or workflow.run_adaptive is not v1's: nesting is refused")
        workflow.run_adaptive = run_adaptive_v2
        _active = True
    try:
        yield
    finally:
        with _swap_lock:
            workflow.run_adaptive = _V1
            _active = False


__all__ = ["VARIANT", "enabled", "stamp"]
