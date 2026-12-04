"""Provenance checks on throwaway folders and git repositories."""

import ast
import hashlib
import os
import subprocess
from pathlib import Path

import pytest

from clinforma.eval import provenance
from clinforma.paths import REPO_ROOT

GIT_ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull, "GIT_AUTHOR_NAME": "t",
           "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}


def git(repo, *args) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True, env=GIT_ENV).stdout


# ---------------------------------------------------------------------------------------------- the manifest

def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def task_folder(tmp_path):
    """Two task folders and one file beside them, with a manifest as ``shasum -a 256`` writes it."""
    folder = tmp_path / "heldout"
    files = {"aki_48h/request.md": b"Predict AKI.\n", "aki_48h/reference.yaml": b"predicates: {}\n",
             "sepsis_icu/request.md": b"Predict sepsis.\n", "README.md": b"frozen\n"}
    for rel, data in files.items():
        (folder / rel).parent.mkdir(parents=True, exist_ok=True)
        (folder / rel).write_bytes(data)
    lines = "".join(f"{sha(data)}  ./{rel}\n" for rel, data in sorted(files.items()))
    (folder / "MANIFEST.sha256").write_text(lines)
    return folder


def test_verify_manifest_returns_the_digest_of_the_manifest_file(tmp_path):
    folder = task_folder(tmp_path)
    assert provenance.verify_manifest(folder) == sha((folder / "MANIFEST.sha256").read_bytes())
    assert provenance.verify_manifest(str(folder)) == provenance.verify_manifest(folder)


@pytest.mark.parametrize("damage, counts", [
    (lambda f: (f / "aki_48h" / "reference.yaml").write_text("predicates: {x: 1}\n"), "1 changed, 0 missing, 0 unlisted"),
    (lambda f: (f / "sepsis_icu" / "request.md").unlink(), "0 changed, 1 missing, 0 unlisted"),
    (lambda f: (f / "aki_48h" / "timelines.yaml").write_text("patients: []\n"), "0 changed, 0 missing, 1 unlisted"),
    (lambda f: [(f / "new_task").mkdir(), (f / "new_task" / "request.md").write_text("x"),
                (f / "README.md").write_text("edited\n")], "1 changed, 0 missing, 1 unlisted"),
])
def test_verify_manifest_fails_with_counts_and_no_file_names(tmp_path, damage, counts):
    folder = task_folder(tmp_path)
    damage(folder)
    with pytest.raises(ValueError) as e:
        provenance.verify_manifest(folder)
    message = str(e.value)
    assert counts in message and "4 files listed" in message
    for secret in ("aki_48h", "sepsis_icu", "new_task", "request.md", "reference.yaml", "timelines.yaml", "predicates"):
        assert secret not in message


def test_verify_manifest_needs_a_manifest_that_lists_files(tmp_path):
    folder = task_folder(tmp_path)
    (folder / "MANIFEST.sha256").write_text("")
    with pytest.raises(ValueError, match="lists no files"):
        provenance.verify_manifest(folder)
    (folder / "MANIFEST.sha256").unlink()
    with pytest.raises(ValueError, match="no MANIFEST.sha256"):
        provenance.verify_manifest(folder)
    with pytest.raises(ValueError, match="no MANIFEST.sha256"):
        provenance.verify_manifest(tmp_path / "never-made")


def test_verify_manifest_reads_the_usual_line_forms(tmp_path):
    folder = task_folder(tmp_path)
    lines = (folder / "MANIFEST.sha256").read_text().splitlines()
    assert lines[0].split("  ")[1] == "./README.md"
    lines[0] = lines[0].replace("  ./README.md", " *README.md")                      # binary mark, no "./"
    digest, name = lines[1].split("  ")
    lines[1] = f"SHA256 ({name}) = {digest.upper()}"                                 # the BSD form
    (folder / "MANIFEST.sha256").write_text("\r\n".join(lines) + "\r\n\r\n")
    assert provenance.verify_manifest(folder) == sha((folder / "MANIFEST.sha256").read_bytes())


def test_verify_manifest_reads_paths_written_from_a_folder_above(tmp_path):
    # `shasum -a 256 eval/tasks/heldout/*/* > eval/tasks/heldout/MANIFEST.sha256`, run at the repository root
    folder = task_folder(tmp_path / "eval" / "tasks")
    assert folder == tmp_path / "eval" / "tasks" / "heldout"
    for prefix in ("eval/tasks/heldout/", "heldout/", "./tasks/heldout/"):
        lines = (folder / "MANIFEST.sha256").read_text().replace("  ./", f"  {prefix}")
        (folder / "MANIFEST.sha256").write_text(lines + f"{sha(b'')}  {prefix}MANIFEST.sha256\n")
        assert provenance.verify_manifest(folder) == sha((folder / "MANIFEST.sha256").read_bytes())
        (folder / "MANIFEST.sha256").write_text(lines.replace(prefix, "./"))
    lines = (folder / "MANIFEST.sha256").read_text().replace("  ./", "  eval/tasks/heldout/")
    (folder / "MANIFEST.sha256").write_text(lines)
    (folder / "aki_48h" / "request.md").write_text("edited\n")
    with pytest.raises(ValueError, match="1 changed, 0 missing, 0 unlisted"):
        provenance.verify_manifest(folder)
    # a prefix that is not the folder's own path, or that only some lines carry, is not explained away
    (folder / "MANIFEST.sha256").write_text(lines.replace("eval/tasks/heldout/", "other/heldout/"))
    with pytest.raises(ValueError, match="0 changed, 4 missing, 4 unlisted"):
        provenance.verify_manifest(folder)
    (folder / "MANIFEST.sha256").write_text(lines.replace("eval/tasks/heldout/README.md", "./README.md"))
    with pytest.raises(ValueError, match="0 changed, 3 missing, 3 unlisted"):
        provenance.verify_manifest(folder)


def test_verify_manifest_skips_comment_lines(tmp_path):
    folder = task_folder(tmp_path)
    (folder / "MANIFEST.sha256").write_text("# frozen held-out tasks\n" + (folder / "MANIFEST.sha256").read_text()
                                            + "   # end\n")
    assert provenance.verify_manifest(folder) == sha((folder / "MANIFEST.sha256").read_bytes())


def test_verify_manifest_counts_lines_it_cannot_use(tmp_path):
    folder = task_folder(tmp_path)
    with open(folder / "MANIFEST.sha256", "a") as f:
        f.write("not a checksum line\n" + f"{sha(b'x')}  ../outside.txt\n" + f"{sha(b'x')}  /etc/hosts\n")
    with pytest.raises(ValueError, match="3 manifest lines not understood"):
        provenance.verify_manifest(folder)


def test_verify_manifest_skips_itself_and_finder_files(tmp_path):
    folder = task_folder(tmp_path)
    # `find . -type f | xargs shasum > MANIFEST.sha256` lists the half-written manifest itself: that line cannot hold
    with open(folder / "MANIFEST.sha256", "a") as f:
        f.write(f"{sha(b'')}  ./MANIFEST.sha256\n" + f"{sha(b'old')}  ./aki_48h/.DS_Store\n")
    (folder / ".DS_Store").write_bytes(b"\x00finder")
    assert provenance.verify_manifest(folder) == sha((folder / "MANIFEST.sha256").read_bytes())


# ---------------------------------------------------------------------------------------------- git

def repo(tmp_path):
    """A repository with one file at every frozen and kit path, committed and tagged ``system-freeze``."""
    root = tmp_path / "repo"
    for rel in provenance.FROZEN_PATHS + provenance.KIT_PATHS + ("README.md", "src/clinforma/eval/scorer.py"):
        target = root / rel
        if "." not in target.name:                      # a folder in the list: put two files in it
            target = target / "inner" / "file.py"
            (target.parent.parent / "top.md").parent.mkdir(parents=True, exist_ok=True)
            (target.parent.parent / "top.md").write_text("top\n")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(f"# {rel}\n")
    (root / ".gitignore").write_text("__pycache__/\n")
    git(root, "init", "-q")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "freeze")
    git(root, "tag", "system-freeze")
    return root


def test_frozen_paths_unchanged_on_a_clean_checkout_and_after_changes_elsewhere(tmp_path):
    root = repo(tmp_path)
    assert provenance.frozen_paths_unchanged(root=root) and provenance.changed_paths("system-freeze", provenance.FROZEN_PATHS, root) == []
    (root / "README.md").write_text("edited\n")
    (root / "src/clinforma/eval/scorer.py").write_text("# evaluation code may change\n")
    (root / "src/clinforma/agents/__pycache__").mkdir()
    (root / "src/clinforma/agents/__pycache__/x.pyc").write_bytes(b"ignored")
    git(root, "commit", "-q", "-am", "evaluation code")
    assert provenance.frozen_paths_unchanged(root=root)
    assert provenance.frozen_paths_unchanged("system-freeze", root)


@pytest.mark.parametrize("change, name", [
    (lambda r: (r / "src/clinforma/llm.py").write_text("# edited, not committed\n"), "src/clinforma/llm.py"),
    (lambda r: [(r / "src/clinforma/prompts/top.md").write_text("edited\n"), git(r, "commit", "-q", "-am", "x")],
     "src/clinforma/prompts/top.md"),
    (lambda r: (r / "src/clinforma/agents/inner/file.py").unlink(), "src/clinforma/agents/inner/file.py"),
    (lambda r: (r / "src/clinforma/prompts/extra_profile.md").write_text("a new, untracked prompt\n"),
     "src/clinforma/prompts/extra_profile.md"),
    (lambda r: [(r / "src/clinforma/tools/new.py").write_text("x\n"), git(r, "add", ".")], "src/clinforma/tools/new.py"),
])
def test_frozen_paths_unchanged_sees_edits_commits_deletions_and_new_files(tmp_path, change, name):
    root = repo(tmp_path)
    change(root)
    assert not provenance.frozen_paths_unchanged(root=root)
    assert provenance.changed_paths("system-freeze", provenance.FROZEN_PATHS, root) == [name]
    assert provenance.kit_unchanged_since("system-freeze", root)          # the kit files were not touched


def test_kit_unchanged_since_a_commit(tmp_path):
    root = repo(tmp_path)
    first = git(root, "rev-parse", "HEAD").strip()
    assert provenance.kit_unchanged_since(first, root) and provenance.kit_unchanged_since("system-freeze", root)
    (root / "src/clinforma/eval/compare.py").write_text("# rows compared differently\n")
    git(root, "commit", "-q", "-am", "kit edit")
    assert not provenance.kit_unchanged_since(first, root)
    assert provenance.kit_unchanged_since("HEAD", root)                   # nothing changed since the new commit
    assert provenance.frozen_paths_unchanged(root=root)


def test_an_unknown_tag_is_an_error_not_a_pass(tmp_path):
    root = repo(tmp_path)
    with pytest.raises(ValueError, match="heldout-freeze"):
        provenance.kit_unchanged_since("heldout-freeze", root)
    with pytest.raises(ValueError, match="no-such-tag"):
        provenance.frozen_paths_unchanged("no-such-tag", root)
    with pytest.raises(ValueError):
        provenance.frozen_paths_unchanged(root=tmp_path)                  # not a repository at all


def test_a_tag_that_does_not_exist_yet_is_not_found_rather_than_a_failed_comparison(tmp_path):
    # heldout-freeze is created after the systems' tag: until then there is nothing to compare with (review finding 4)
    root = repo(tmp_path)
    with pytest.raises(provenance.TagNotFound, match="heldout-freeze"):
        provenance.changed_paths("heldout-freeze", provenance.KIT_PATHS, root)
    with pytest.raises(provenance.TagNotFound):
        provenance.kit_unchanged_since("heldout-freeze", root)
    with pytest.raises(ValueError) as failed:                           # git itself fails: not "not found"
        provenance.frozen_paths_unchanged(root=tmp_path)
    assert not isinstance(failed.value, provenance.TagNotFound)
    git(root, "tag", "heldout-freeze")
    assert provenance.kit_unchanged_since("heldout-freeze", root)        # once the tag exists, it is compared


def test_git_state_gives_the_commit_and_whether_tracked_files_are_modified(tmp_path):
    root = repo(tmp_path)
    head = git(root, "rev-parse", "HEAD").strip()
    assert provenance.git_state(root) == {"commit": head, "dirty": False}
    (root / "untracked.txt").write_text("new files do not make a checkout dirty\n")
    assert provenance.git_state(root) == {"commit": head, "dirty": False}
    (root / "README.md").write_text("edited\n")
    assert provenance.git_state(root) == {"commit": head, "dirty": True}
    assert provenance.git_state(tmp_path) == {"commit": None, "dirty": None}


# What a batch's attempt executes: ``python -m clinforma.run`` and the tool server that it starts as a process of its
# own (``python -m clinforma.mcp_server``, so no import leads to it).
ENTRY_POINTS = ("clinforma.run", "clinforma.mcp_server")
# Evaluation code that run.py calls once the system has ended, to score the run: it decides no answer of a system.
SCORING_ONLY = ("clinforma.eval.scorer",)


def _module_file(name: str):
    path = REPO_ROOT / "src" / Path(*name.split("."))
    for candidate in (path / "__init__.py", path.with_suffix(".py")):
        if candidate.is_file():
            return candidate
    return None


def _clinforma_imports(path, name: str) -> set[str]:
    """The clinforma modules (and their packages) that a module imports, at the top or inside a function."""
    package = name if path.name == "__init__.py" else name.rpartition(".")[0]
    found = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            found |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parts = package.split(".")[:len(package.split(".")) - node.level + 1]
                base = ".".join(parts + ([base] if base else []))
            found.add(base)
            found |= {f"{base}.{a.name}" for a in node.names if _module_file(f"{base}.{a.name}")}
    found = {m for m in found if m == "clinforma" or m.startswith("clinforma.")}
    return found | {".".join(m.split(".")[:i]) for m in found for i in range(1, m.count(".") + 1)}


def test_every_module_that_a_run_executes_is_frozen_or_part_of_the_kit():
    # the run CLI, the MCP server, the trace, the paths and the simulated user were outside the check (review
    # finding 1/10): a change to any of them changes what is evaluated, and the batch said "system code unchanged"
    for rel in ("src/clinforma/mcp_server.py", "src/clinforma/run.py", "src/clinforma/trace.py",
                "src/clinforma/paths.py", "src/clinforma/eval/simulated_user.py"):
        assert rel in provenance.FROZEN_PATHS and (REPO_ROOT / rel).is_file(), rel
    seen, todo = set(), list(ENTRY_POINTS)
    while todo:
        name = todo.pop()
        path = _module_file(name)
        if name in seen or path is None:
            continue
        seen.add(name)
        if name not in SCORING_ONLY:
            todo += sorted(_clinforma_imports(path, name) - seen)
    assert {"clinforma.orchestrator", "clinforma.tools.aces_runner", "clinforma.eval.simulated_user"} <= seen
    files = sorted(_module_file(name).relative_to(REPO_ROOT).as_posix() for name in seen - set(SCORING_ONLY))
    checked = provenance.FROZEN_PATHS + provenance.KIT_PATHS
    assert [f for f in files if not any(f == p or f.startswith(p + "/") for p in checked)] == []


def test_the_path_lists_exist_and_the_check_agrees_with_git_on_this_checkout():
    for rel in provenance.FROZEN_PATHS + provenance.KIT_PATHS:
        assert (REPO_ROOT / rel).exists(), rel
    assert set(provenance.FROZEN_PATHS).isdisjoint(provenance.KIT_PATHS)
    tagged = subprocess.run(["git", "rev-parse", "-q", "--verify", "refs/tags/system-freeze"], cwd=REPO_ROOT,
                            capture_output=True).returncode == 0
    if not tagged:
        pytest.skip("this checkout has no system-freeze tag")
    quiet = subprocess.run(["git", "diff", "--quiet", "system-freeze", "--", *provenance.FROZEN_PATHS], cwd=REPO_ROOT)
    new = subprocess.run(["git", "ls-files", "--others", "--exclude-standard", "--", *provenance.FROZEN_PATHS],
                         cwd=REPO_ROOT, capture_output=True, text=True).stdout.strip()
    assert provenance.frozen_paths_unchanged() == (quiet.returncode == 0 and not new)
    state = provenance.git_state()
    assert len(state["commit"]) == 40 and state["dirty"] in (True, False)


# ---------------------------------------------------------------------------------------------- the CLI

def fake_cli(tmp_path, body: str, name="claude"):
    path = tmp_path / name
    path.write_text("#!/bin/sh\n" + body + "\n")
    path.chmod(0o755)
    return path


def test_cli_version_is_what_the_binary_prints(tmp_path, monkeypatch):
    cli = fake_cli(tmp_path, 'echo "9.9.9 (Fake Code)"')
    assert provenance.cli_version(str(cli)) == "9.9.9 (Fake Code)"
    # without an argument: the CLI the LLM backend would run (CLAUDE_CLI, as LLMConfig.from_env reads it)
    monkeypatch.setenv("CLAUDE_CLI", str(cli))
    assert provenance.cli_version() == "9.9.9 (Fake Code)"
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    monkeypatch.setenv("CLAUDE_CLI", "claude")                      # a bare name is looked up on PATH, like the backend
    assert provenance.cli_version() == "9.9.9 (Fake Code)"


def test_cli_version_is_none_when_the_cli_is_missing_fails_or_hangs(tmp_path):
    assert provenance.cli_version(str(tmp_path / "no-such-claude")) is None
    assert provenance.cli_version(str(fake_cli(tmp_path, "echo broken >&2; exit 3", "failing"))) is None
    assert provenance.cli_version(str(fake_cli(tmp_path, "echo 1.0.0; exit 3", "half-failing"))) is None
    assert provenance.cli_version(str(fake_cli(tmp_path, "exit 0", "silent"))) is None
    assert provenance.cli_version(str(fake_cli(tmp_path, "sleep 5", "hanging")), timeout_s=0.3) is None
