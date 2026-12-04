"""Where a batch comes from: the frozen task set, the frozen system code, the checkout and the claude CLI.

``experiments/evaluate.py`` calls these before a held-out batch and writes the answers into the batch's
``config.resolved.yaml``. Every function only reads. None prints, and none returns the content or the names of
files in a task folder: a failed manifest check reports counts (CLAUDE.md hard rule 2).
"""

from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path, PurePosixPath

from clinforma.llm import LLMConfig
from clinforma.paths import REPO_ROOT

# The three compared systems (frozen at git tag ``system-freeze``). A change here changes what is being evaluated:
# the systems themselves, and what an attempt runs them with: the run CLI (``python -m clinforma.run``), the MCP
# server it starts for the tools, the trace and paths modules, the packages' __init__ files and the simulated user
# that answers the systems' questions. Every module that these import is here or in ``KIT_PATHS``
# (tests/eval/test_provenance.py), apart from the scorer, which run.py calls once the system has ended.
FROZEN_PATHS = ("src/clinforma/agents", "src/clinforma/prompts", "src/clinforma/llm.py",
                "src/clinforma/orchestrator.py", "src/clinforma/state.py", "src/clinforma/audit.py",
                "src/clinforma/tools", "src/clinforma/spec.py", "src/clinforma/__init__.py",
                "src/clinforma/mcp_server.py", "src/clinforma/run.py", "src/clinforma/trace.py",
                "src/clinforma/paths.py", "src/clinforma/eval/__init__.py", "src/clinforma/eval/simulated_user.py")
# The task-authoring kit: the held-out tasks were checked with it, and compare.py and decisions.py also decide
# how a run is scored. A change here after the tasks are frozen changes what a score means.
KIT_PATHS = ("src/clinforma/eval/check_task.py", "src/clinforma/eval/timing.py", "src/clinforma/eval/mutation.py",
             "src/clinforma/eval/compare.py", "src/clinforma/eval/compare_refs.py",
             "src/clinforma/eval/second_reference.py", "src/clinforma/eval/decisions.py",
             "docs/task_authoring.md", "docs/decision_point_keys.md", "docs/demo_vocab.md")
MANIFEST = "MANIFEST.sha256"
# Files the task loader never reads and that appear by themselves: macOS Finder metadata.
_NOT_TASK_FILES = (".DS_Store",)
_SHASUM_LINE = re.compile(r"^(?P<hash>[0-9a-fA-F]{64}) [ *](?P<path>.+)$")
_BSD_LINE = re.compile(r"^SHA256 \((?P<path>.+)\) = (?P<hash>[0-9a-fA-F]{64})$")


# ---------------------------------------------------------------------------
# The task-set manifest
# ---------------------------------------------------------------------------

def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _listed(text: str) -> tuple[dict[str, str], int]:
    """The manifest's relative path -> hash, and how many lines could not be used. Blank lines and ``#`` comments
    are not lines of the manifest."""
    listed: dict[str, str] = {}
    unusable = 0
    for line in text.splitlines():
        line = line.rstrip("\r")
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = _SHASUM_LINE.match(line) or _BSD_LINE.match(line)
        path = PurePosixPath(m.group("path")) if m else None
        if path is None or path.is_absolute() or ".." in path.parts:
            unusable += 1
            continue
        listed[path.as_posix()] = m.group("hash").lower()
    return listed, unusable


def _from_above(listed: dict[str, str], folder: Path) -> dict[str, str]:
    """Paths that were written from a folder above ``folder``, made relative to it.

    ``shasum -a 256 eval/tasks/heldout/*/*`` at the repository root lists ``eval/tasks/heldout/<task>/<file>``.
    When every listed path starts with the same trailing part of the folder's own path, that part is dropped.
    """
    tail = folder.resolve().parts
    paths = {rel: PurePosixPath(rel).parts for rel in listed}
    for k in range(len(tail), 0, -1):
        if all(len(parts) > k and parts[:k] == tail[-k:] for parts in paths.values()):
            return {PurePosixPath(*parts[k:]).as_posix(): listed[rel] for rel, parts in paths.items()}
    return listed


def verify_manifest(folder: str | Path) -> str:
    """Check ``folder`` against its ``MANIFEST.sha256`` and return the sha256 of the manifest file.

    The manifest holds ``shasum -a 256`` lines (``<hex>  ./relative/path``) for every file under the folder except
    the manifest itself. Raises ValueError when a listed file is missing or has another hash, when the folder
    holds a file the manifest does not list, or when the manifest is absent, empty or has lines that are not
    checksum lines. The message gives counts only, never a file name.

    Paths are read relative to the folder. If none of them exists that way, they may have been written from a
    folder above (see ``_from_above``).

    Two kinds of entries are left out on both sides: the manifest itself (a manifest written with a shell redirect
    lists its own half-written file) and ``.DS_Store`` (Finder writes it; the task loader never reads it).
    """
    folder = Path(folder)
    manifest = folder / MANIFEST
    if not manifest.is_file():
        raise ValueError(f"no {MANIFEST} in the task folder")
    data = manifest.read_bytes()
    listed, unusable = _listed(data.decode("utf-8", errors="replace"))

    def is_task_file(rel: str) -> bool:
        return rel != MANIFEST and PurePosixPath(rel).name not in _NOT_TASK_FILES

    present = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}
    present = {rel for rel in present if is_task_file(rel)}
    if listed and not set(listed) & present:
        listed = _from_above(listed, folder)
    listed = {rel: h for rel, h in listed.items() if is_task_file(rel)}
    if not listed and not unusable:
        raise ValueError(f"{MANIFEST} lists no files")
    missing = set(listed) - present
    unlisted = present - set(listed)
    changed = [rel for rel in sorted(set(listed) & present) if _file_sha256(folder / rel) != listed[rel]]
    if changed or missing or unlisted or unusable:
        raise ValueError(f"{MANIFEST} does not match the task folder: {len(changed)} changed, {len(missing)} missing, "
                         f"{len(unlisted)} unlisted ({len(listed)} files listed"
                         + (f"; {unusable} manifest lines not understood" if unusable else "") + ")")
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------------------
# Git
# ---------------------------------------------------------------------------

def _git(root: str | Path | None, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-c", "core.quotepath=off", *args], cwd=root or REPO_ROOT, capture_output=True,
                          text=True, timeout=120)


class TagNotFound(ValueError):
    """The tag (or commit) to compare with is not in this repository: not created yet, or not fetched. There is
    nothing to compare with, which is no failed comparison; the caller says so ("not found")."""


def changed_paths(rev: str, paths: Sequence[str], root: str | Path | None = None) -> list[str]:
    """Files under ``paths`` that differ between revision ``rev`` and the working tree.

    That is what ``git diff <rev> -- <paths>`` compares (committed, staged and unstaged edits, deletions), plus
    new files git does not track yet: an untracked prompt or agent profile would be loaded like a tracked one.
    Ignored files (``__pycache__``) do not count. Raises TagNotFound (a ValueError) when ``rev`` is not in the
    repository, and ValueError when git cannot compare for another reason, so that "cannot tell" is never read as
    "unchanged".
    """
    try:
        known = _git(root, "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}")
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ValueError(f"git did not run: {type(e).__name__}") from e
    if known.returncode == 1:           # git ran and found no such revision (another failure exits with 128)
        raise TagNotFound(f"git tag {rev} not found in this repository")
    try:
        diff = _git(root, "diff", "--name-only", rev, "--", *paths)
        new = _git(root, "ls-files", "--others", "--exclude-standard", "--", *paths)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ValueError(f"git did not run: {type(e).__name__}") from e
    for step in (diff, new):
        if step.returncode != 0:
            reason = (step.stderr or "").strip().splitlines()
            raise ValueError(f"git cannot compare the working tree with {rev!r}: {reason[0] if reason else 'git failed'}")
    return sorted({line for line in (diff.stdout + new.stdout).splitlines() if line.strip()})


def frozen_paths_unchanged(tag: str = "system-freeze", root: str | Path | None = None) -> bool:
    """True when the three systems' code and prompts (``FROZEN_PATHS``) are exactly as at ``tag``."""
    return not changed_paths(tag, FROZEN_PATHS, root)


def kit_unchanged_since(commit: str, root: str | Path | None = None) -> bool:
    """True when the task-authoring kit (``KIT_PATHS``) is exactly as at ``commit``."""
    return not changed_paths(commit, KIT_PATHS, root)


def git_state(root: str | Path | None = None) -> dict:
    """``{"commit": HEAD's full hash, "dirty": tracked files are modified}``; both None outside a git checkout."""
    try:
        head = _git(root, "rev-parse", "HEAD")
        status = _git(root, "status", "--porcelain", "--untracked-files=no")
    except (OSError, subprocess.TimeoutExpired):
        return {"commit": None, "dirty": None}
    if head.returncode != 0 or status.returncode != 0:
        return {"commit": None, "dirty": None}
    return {"commit": head.stdout.strip(), "dirty": bool(status.stdout.strip())}


# ---------------------------------------------------------------------------
# The claude CLI
# ---------------------------------------------------------------------------

def cli_version(cli: str | None = None, timeout_s: float = 30.0) -> str | None:
    """What ``<claude CLI> --version`` prints, or None when the CLI is missing, fails or does not answer.

    Without ``cli`` this is the binary the claude_code backend would run: ``CLAUDE_CLI`` from the environment or
    ``.env`` (default ``claude``), looked up on PATH as ``ClaudeCodeBackend`` does. The CLI updates itself, so a
    batch records this at its start and at its end.
    """
    name = cli or LLMConfig.from_env().claude_cli
    try:
        proc = subprocess.run([shutil.which(name) or name, "--version"], capture_output=True, text=True,
                              timeout=timeout_s, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    out = (proc.stdout or "").strip()
    return out.splitlines()[0].strip()[:200] if proc.returncode == 0 and out else None
