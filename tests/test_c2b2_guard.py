"""scripts/downstream/c2b2/guard.py: the status file never carries text from the command's output."""

from __future__ import annotations

import importlib.util
import json
import stat
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("c2b2_guard", ROOT / "scripts" / "downstream" / "c2b2" / "guard.py")
guard = importlib.util.module_from_spec(spec)
sys.modules["c2b2_guard"] = guard
spec.loader.exec_module(guard)

SECRET = "subject 10012345 sodium 128.0"


def run(tmp_path, *cmd, expect=()):
    args = ["--name", "job1", "--status-dir", str(tmp_path / "status"), "--log-dir", str(tmp_path / "logs")]
    for e in expect:
        args += ["--expect", str(e)]
    rc = guard.main(args + ["--", *cmd])
    status_file = tmp_path / "status" / "job1.json"
    return rc, json.loads(status_file.read_text()), status_file.read_text()


def test_failure_keeps_type_and_frames_but_no_message(tmp_path):
    code = f"def f():\n    raise ValueError({SECRET!r})\nprint({SECRET!r})\nf()\n"
    rc, status, raw = run(tmp_path, sys.executable, "-c", code)
    assert rc == 1 and status["ok"] is False and status["exit_code"] == 1
    assert status["traceback"]["exception_type"] == "ValueError"
    assert status["traceback"]["frames"][-1].endswith(":2:f")
    assert "10012345" not in raw and "sodium" not in raw  # neither the message nor the printed line
    log = tmp_path / "logs" / "job1.log"
    assert SECRET in log.read_text()  # the raw output is kept, privately
    assert stat.S_IMODE(log.stat().st_mode) == 0o600


def test_dotted_exception_type(tmp_path):
    code = "class ComputeError(Exception): pass\nraise ComputeError('column x has 3 nulls')"
    rc, status, raw = run(tmp_path, sys.executable, "-c", code)
    assert status["traceback"]["exception_type"] == "ComputeError"
    assert "nulls" not in raw


def test_success_with_expected_outputs(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "a.parquet").write_bytes(b"x" * 10)
    rc, status, _ = run(tmp_path, sys.executable, "-c", "print('done')", expect=[out, tmp_path / "missing"])
    assert rc == 0 and status["ok"] and status["traceback"] is None
    assert status["outputs"][str(out)] == {"bytes": 10, "files": 1}
    assert status["outputs"][str(tmp_path / "missing")] == {"bytes": -1, "files": 0}
    assert status["program"] == Path(sys.executable).name


def test_missing_program(tmp_path):
    rc, status, _ = run(tmp_path, "/nonexistent/program-xyz")
    assert rc == 127 and status["ok"] is False


def test_scan_ignores_stray_lines_and_keeps_the_last_traceback():
    lines = [
        "Traceback (most recent call last):",
        '  File "/x/site-packages/polars/frame.py", line 10, in collect',
        "    return self._df.collect()",
        "subject_10012345: odd value",          # not an exception name: never copied
        "KeyError: 'a'",
        "During handling of the above exception, another exception occurred:",
        "Traceback (most recent call last):",
        '  File "/c/code/abc/src/clinforma/downstream.py", line 99, in labels',
        "    x = 1",
        "RuntimeError: shard 3 has 17 rows for subject 10012345",
    ]
    tb = guard.scan_traceback(lines)
    assert tb == {"exception_type": "RuntimeError", "frames": ["src/clinforma/downstream.py:99:labels"]}
    assert guard.scan_traceback(["all fine"]) is None


def test_scan_unrecognized_last_line_gives_no_type():
    tb = guard.scan_traceback(["Traceback (most recent call last):", '  File "/a/b.py", line 1, in <module>',
                               "subject_10012345: odd value"])
    assert tb == {"exception_type": None, "frames": ["b.py:1:<module>"]}


@pytest.mark.parametrize("path,short", [
    ("/v/lib/python3.13/site-packages/aces/query.py", "aces/query.py"),
    ("/groups/x/clinforma/code/abc/src/clinforma/downstream.py", "src/clinforma/downstream.py"),
    ("/groups/x/clinforma/code/abc/scripts/downstream/c2b2/guard.py", "scripts/downstream/c2b2/guard.py"),
    ("/tmp/other.py", "other.py"),
])
def test_short_path(path, short):
    assert guard.short_path(path) == short


def test_rejects_unsafe_name(tmp_path):
    with pytest.raises(SystemExit):
        guard.main(["--name", "../x", "--status-dir", str(tmp_path), "--log-dir", str(tmp_path), "--", "true"])


def test_output_sizes_survive_files_vanishing_during_the_walk(tmp_path, monkeypatch):
    """Array tasks share an output folder: a file listed by the walk can be renamed before its stat (Dec 4: the
    guard of one labels task crashed this way and wrote no status file)."""
    d = tmp_path / "rows"
    d.mkdir()
    (d / "a.parquet").write_bytes(b"x" * 10)
    (d / ".b.parquet.tmp").write_bytes(b"y" * 5)
    real_stat = Path.stat

    def flaky_stat(self, *args, **kwargs):
        if self.name.endswith(".tmp"):
            raise FileNotFoundError(self)
        return real_stat(self, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", flaky_stat)
    assert guard.output_sizes([str(d)]) == {str(d): {"bytes": 10, "files": 1}}


def test_output_sizes_record_a_folder_that_keeps_vanishing(tmp_path, monkeypatch):
    d = tmp_path / "rows"
    d.mkdir()

    def gone(self, *args, **kwargs):
        raise FileNotFoundError(self)
        yield  # pragma: no cover

    monkeypatch.setattr(Path, "rglob", gone)
    out = guard.output_sizes([str(d)])
    assert out[str(d)]["files"] is None and "changed" in out[str(d)]["note"]
