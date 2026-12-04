"""Run one command and keep its output private; write only a sanitized status file.

    python guard.py --name <job> [--expect <path> ...] -- <command> [args ...]

The command's stdout and stderr go to ``$PRIVATE_LOGS/<job>.log`` (owner-only). ``$STATUS/<job>.json`` holds
only what is safe to read anywhere: the program name, exit code, times, peak memory, the size of each
expected output, and, if the log contains a Python traceback, the exception *type* and its frames as
file:line:function. No text from the log is copied: no exception message, no source line, no warning.

Why: on full MIMIC-IV, polars and pandas errors and warnings can print data values, so the raw log never
leaves the cluster and is never shown to an LLM (CLAUDE.md hard rule 1). Exit code: the command's.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import resource
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

FRAME = re.compile(r'^\s*File "(?P<file>[^"]+)", line (?P<line>\d+), in (?P<func>[\w<>.]+)\s*$')
# The last line of a traceback: a dotted exception class name followed by ":" or the end of the line. Only
# names that end like an exception class are kept, so a stray log line ("subject_123: ...") is never copied.
EXC = re.compile(r"^(?P<type>(?:[A-Za-z_]\w*\.)*[A-Za-z_]\w*(?:Error|Exception|Exit|Interrupt|Warning|Failure|"
                 r"Iteration|Timeout))(?::|$)")
SAFE_NAME = re.compile(r"^[\w.-]{1,120}$")


def short_path(path: str) -> str:
    """Code location without the machine-specific prefix: the part after site-packages/, src/ or scripts/."""
    if "site-packages/" in path:
        return path.split("site-packages/", 1)[1]
    for marker in ("/src/", "/scripts/"):
        if marker in path:
            return marker.strip("/") + "/" + path.split(marker, 1)[1]
    return Path(path).name


def scan_traceback(lines: list[str]) -> dict | None:
    """The last Python traceback in ``lines``: exception type and frames (file:line:function), or None."""
    start = max((i for i, ln in enumerate(lines) if ln.startswith("Traceback (most recent call last)")), default=None)
    if start is None:
        return None
    frames, exc_type = [], None
    for ln in lines[start + 1:]:
        m = FRAME.match(ln)
        if m:
            frames.append(f"{short_path(m['file'])}:{m['line']}:{m['func']}")
            continue
        if ln.startswith((" ", "\t")) or not ln.strip():
            continue  # a source line or blank: never copied
        m = EXC.match(ln.strip())
        if m:
            exc_type = m["type"]
            break
    return {"exception_type": exc_type, "frames": frames[-12:]}


def peak_rss_gb() -> float:
    """Peak resident memory of the largest finished child process (ru_maxrss: KiB on Linux, bytes on macOS)."""
    rss = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    return round(rss / (1024**3 if sys.platform == "darwin" else 1024**2), 2)


def _measure(q: Path) -> dict:
    """Bytes and file count of one path. A file that disappears between listing and stat is skipped: the array
    tasks of one job share their output folder, and another task may rename its temporary file meanwhile."""
    if q.is_file():
        return {"bytes": q.stat().st_size, "files": 1}
    if not q.is_dir():
        return {"bytes": -1, "files": 0}
    total = count = 0
    for f in q.rglob("*"):
        try:
            if f.is_file():
                total += f.stat().st_size
                count += 1
        except FileNotFoundError:
            continue
    return {"bytes": total, "files": count}


def output_sizes(paths: list[str]) -> dict:
    """Bytes and file count per expected output path (a file or a directory); -1 if missing. Measuring never stops
    the status file from being written: a folder that keeps changing under the walk (another job writing into it)
    is tried three times, then recorded as unmeasured."""
    out = {}
    for p in paths:
        for _ in range(3):
            try:
                out[p] = _measure(Path(p))
                break
            except FileNotFoundError:          # a directory vanished during the walk
                continue
        else:
            out[p] = {"bytes": None, "files": None, "note": "changed while it was measured"}
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--name", required=True, help="job name: letters, digits, '.', '_' and '-' only")
    ap.add_argument("--expect", action="append", default=[], help="an output path whose size goes in the status")
    ap.add_argument("--status-dir", default=os.environ.get("STATUS"))
    ap.add_argument("--log-dir", default=os.environ.get("PRIVATE_LOGS"))
    ap.add_argument("cmd", nargs=argparse.REMAINDER)
    a = ap.parse_args(argv)
    cmd = a.cmd[1:] if a.cmd[:1] == ["--"] else a.cmd
    if not cmd:
        ap.error("no command after --")
    if not SAFE_NAME.match(a.name):
        ap.error("--name may hold only letters, digits, '.', '_' and '-'")
    if not a.status_dir or not a.log_dir:
        ap.error("set STATUS and PRIVATE_LOGS (source env.sh) or pass --status-dir/--log-dir")
    status_dir, log_dir = Path(a.status_dir), Path(a.log_dir)
    status_dir.mkdir(parents=True, exist_ok=True)
    log_dir.mkdir(parents=True, exist_ok=True)
    log = log_dir / f"{a.name}.log"

    started = datetime.now().isoformat(timespec="seconds")
    t0 = time.time()
    old = os.umask(0o077)
    try:
        with open(log, "w") as lf:
            try:
                rc = subprocess.call(cmd, stdout=lf, stderr=subprocess.STDOUT)
            except OSError as e:  # the program could not start
                lf.write(f"guard: could not start {cmd[0]}: {e}\n")
                rc = 127
    finally:
        os.umask(old)
    seconds = round(time.time() - t0, 1)

    lines = log.read_text(errors="replace").splitlines()
    status = {
        "name": a.name,
        "program": Path(cmd[0]).name,
        "exit_code": rc,
        "ok": rc == 0,
        "started": started,
        "finished": datetime.now().isoformat(timespec="seconds"),
        "seconds": seconds,
        "peak_rss_gb": peak_rss_gb(),
        "log_lines": len(lines),
        "slurm_job_id": os.environ.get("SLURM_JOB_ID"),
        "outputs": output_sizes(a.expect),
        "traceback": scan_traceback(lines) if rc != 0 else None,
    }
    (status_dir / f"{a.name}.json").write_text(json.dumps(status, indent=1) + "\n")
    return rc


if __name__ == "__main__":
    sys.exit(main())
