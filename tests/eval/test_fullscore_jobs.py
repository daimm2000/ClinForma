"""The full-data scoring jobs (scripts/downstream/c2b2/jobs/fullscore_*.sbatch) and the repeat that compare writes
(eval/fullscore.py, plan §9 "Scoring on the full data"), run with bash against stubs: an env.sh of temporary
folders, a python that records its arguments and an sbatch that records its own. Nothing is submitted, no data is
read and no model runs."""

import os
import subprocess
from pathlib import Path

import pytest

from clinforma.eval import fullscore as fs

ENV_LINE = "source /groups/mm6677_gp/hg2817/clinforma/code/current/scripts/downstream/c2b2/env.sh"
RECORD = '#!/bin/bash\nn=$(ls "{d}" | wc -l | tr -d " ")\nprintf "%s\\n" "$@" > "{d}/$n"\n'


@pytest.fixture
def stubs(tmp_path):
    """(tmp_path, the folder of recorded calls, the stub env.sh, a folder with the stub sbatch). The stub python
    writes its arguments, one per line, to calls/python/<n>; the stub sbatch to calls/sbatch/<n>, and it prints a job
    id as ``sbatch --parsable`` does."""
    c, calls, bin_ = tmp_path / "c", tmp_path / "calls", tmp_path / "bin"
    python = c / "venvs" / "cf" / "bin" / "python"
    for path, d, extra in ((python, calls / "python", ""), (bin_ / "sbatch", calls / "sbatch", 'echo "4242;c2b2"\n')):
        d.mkdir(parents=True)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(RECORD.format(d=d) + extra)
        path.chmod(0o755)
    env = tmp_path / "env.sh"
    env.write_text(f'export C="{c}" CODE="{c}/code/current" VENVS="{c}/venvs" WORK="{c}/work" STATUS="{c}/status"\n')
    return tmp_path, calls, env, bin_


def job(stubs, name: str, **env: str) -> list[str]:
    """Run a copy of the job script that sources the stub env.sh; the arguments its python got."""
    tmp, calls, envsh, _ = stubs
    text = (fs.JOBS / name).read_text()
    assert text.count(ENV_LINE) == 1
    script = tmp / name
    script.write_text(text.replace(ENV_LINE, f'source "{envsh}"'))
    before = set((calls / "python").iterdir())
    subprocess.run(["bash", str(script)], env={"PATH": os.environ["PATH"], "SLURM_JOB_ID": "77", "WORKERS": "2", **env},
                   check=True, capture_output=True, text=True)
    new = set((calls / "python").iterdir()) - before
    assert len(new) == 1
    return new.pop().read_text().splitlines()


def split(args: list[str]) -> tuple[list[str], list[str]]:
    """guard.py's arguments and the command after its ``--``."""
    i = args.index("--")
    return args[:i], args[i + 1:]


def opts(args: list[str]) -> dict[str, list[str]]:
    """Each option and the values after it (an option given twice gathers both)."""
    out: dict[str, list[str]] = {}
    key = None
    for a in args:
        if a.startswith("--"):
            key = a
            out.setdefault(key, [])
        elif key is not None:
            out[key].append(a)
    return out


def exported(sbatch_args: list[str]) -> dict[str, str]:
    """The variables of an sbatch call's ``--export=ALL,K=V,...``."""
    value = next(a for a in sbatch_args if a.startswith("--export="))[len("--export="):]
    parts = value.split(",")
    assert parts[0] == "ALL"
    return dict(p.split("=", 1) for p in parts[1:])


BASE = {"NAME": "dev-x", "EXPORT_DIR": "/e", "MEDS_ROOT": "/d/mimiciv_full"}


def directives(name: str) -> list[str]:
    """The ``#SBATCH`` options of a job script as sbatch reads them: those before the first line that is neither
    blank nor a comment (sbatch ignores any later one)."""
    out = []
    for line in (fs.JOBS / name).read_text().splitlines()[1:]:
        if line.startswith("#SBATCH"):
            out += line[len("#SBATCH"):].split()
        elif line.strip() and not line.lstrip().startswith("#"):
            break
    return out


@pytest.mark.parametrize("name", ["fullscore_compare.sbatch", "fullscore_labels.sbatch"])
def test_a_job_whose_dependency_can_no_longer_be_met_is_cancelled_not_left_pending(name):
    # compare waits for the labels array with --dependency=afterok (README step 3): an array task that ends
    # OUT_OF_MEMORY or TIMEOUT would leave it pending for ever (PROGRESS, C2B2 Dec 4 (4); ROADMAP W3). Labels is
    # submitted without a dependency in the README and in the repeat, but sbatch takes one (after the MEDS build, say),
    # and the option does nothing without one.
    assert "--kill-on-invalid-dep=yes" in directives(name)
    assert {"--account=mm6677_gp", "--partition=cpu"} <= set(directives(name))        # the reader reads the header


def test_the_labels_job_passes_only_attempt_and_work_folder_when_they_are_set(stubs):
    tmp = stubs[0]
    guard, cmd = split(job(stubs, "fullscore_labels.sbatch", **BASE))
    assert cmd[1:4] == ["-m", "clinforma.eval.fullscore", "labels"]
    o = opts(cmd)
    assert (o["--work"], o["--slice"], o["--attempt"], o["--workers"]) == (
        [f"{tmp}/c/work/fullscore-mimiciv_full"], ["0/1"], ["1"], ["2"])
    assert "--only" not in o and opts(guard)["--name"] == ["fullscore-labels-dev-x-77_0"]
    error = f"{tmp}/c/status/fullscore-labels-dev-x-77_0.error.txt"          # a refusal's reason, next to the status
    assert o["--error-file"] == [error] and opts(guard)["--expect"][-1] == error
    assert opts(guard)["--expect"] == [f"{tmp}/c/work/fullscore-mimiciv_full/{fs.LABELS}", error]   # every version
    guard, cmd = split(job(stubs, "fullscore_labels.sbatch", **BASE, ONLY="aaaaaaaaaaaa:bbbbbbbbbbbbb", ATTEMPT="2",
                           FS_WORK="/w", SLURM_ARRAY_JOB_ID="9", SLURM_ARRAY_TASK_ID="5", SLURM_ARRAY_TASK_MIN="4",
                           SLURM_ARRAY_TASK_COUNT="2"))
    o = opts(cmd)
    assert (o["--only"], o["--attempt"], o["--work"], o["--slice"]) == (
        ["aaaaaaaaaaaa", "bbbbbbbbbbbbb"], ["2"], ["/w"], ["1/2"])
    assert opts(guard)["--name"] == ["fullscore-labels-dev-x-9_1"]
    assert o["--error-file"] == [f"{tmp}/c/status/fullscore-labels-dev-x-9_1.error.txt"]
    assert "--relabel" not in cmd                                # beyond plan §9 only when asked for
    _, cmd = split(job(stubs, "fullscore_labels.sbatch", **BASE, RELABEL="1", ATTEMPT="3"))
    assert "--relabel" in cmd and opts(cmd)["--attempt"] == ["3"] and "--only" not in opts(cmd)
    _, cmd = split(job(stubs, "fullscore_labels.sbatch", **BASE, RELABEL="1", ONLY="aaaaaaaaaaaa"))
    assert opts(cmd)["--only"] == ["aaaaaaaaaaaa"] and cmd[-1] == "--relabel"


def test_the_compare_job_passes_attempt_and_name_and_expects_the_repeat(stubs):
    tmp = stubs[0]
    guard, cmd = split(job(stubs, "fullscore_compare.sbatch", **BASE))
    scores = f"{tmp}/c/results/fullscore/dev-x/full_scores.json"
    o = opts(cmd)
    assert cmd[1:4] == ["-m", "clinforma.eval.fullscore", "compare"]
    assert (o["--out"], o["--attempt"], o["--name"], o["--work"]) == (
        [scores], ["1"], ["dev-x"], [f"{tmp}/c/work/fullscore-mimiciv_full"])
    error = f"{tmp}/c/status/fullscore-compare-dev-x-77.error.txt"
    assert opts(guard)["--expect"] == [scores, str(fs.repeat_path(scores)), error] and o["--error-file"] == [error]
    guard, cmd = split(job(stubs, "fullscore_compare.sbatch", **BASE, SCORES=f"{tmp}/s/x.json", ATTEMPT="2",
                           FS_WORK="/w"))
    o = opts(cmd)
    assert (o["--out"], o["--attempt"], o["--work"]) == ([f"{tmp}/s/x.json"], ["2"], ["/w"])
    assert opts(guard)["--expect"] == [f"{tmp}/s/x.json", f"{tmp}/s/x.repeat.sh",
                                       f"{tmp}/c/status/fullscore-compare-dev-x-77.error.txt"]
    assert "--stopped-twice-pending" not in cmd                       # beyond plan §9 only when asked for
    _, cmd = split(job(stubs, "fullscore_compare.sbatch", **BASE, STOPPED_TWICE_PENDING="1", ATTEMPT="2"))
    assert cmd[-1] == "--stopped-twice-pending" and opts(cmd)["--attempt"] == ["2"]


def test_the_repeat_labels_each_config_in_its_own_array_task_then_runs_compare_attempt_2(stubs):
    tmp, calls, _, bin_ = stubs
    needed = sorted(fs.config_sha(f"kind: {i}\n") for i in range(9))
    need = fs.RepeatNeeded(needed[2:7:2], needed)
    scores = tmp / "results" / "dev-x" / "full_scores.json"
    need.commands = fs.repeat_commands(need.configs, needed, meds_root=tmp / "d" / "mimiciv_full",
                                       export_dir=tmp / "e", work=tmp / "w", scores=scores, name="dev-x")
    path = fs.write_repeat(fs.repeat_path(scores), need)
    subprocess.run(["bash", str(path)], env={"PATH": f"{bin_}{os.pathsep}{os.environ['PATH']}"}, check=True,
                   capture_output=True, text=True)
    labels, compare = ((calls / "sbatch" / str(i)).read_text().splitlines() for i in range(2))
    assert not (calls / "sbatch" / "2").exists()
    assert labels[:4] == ["--parsable", "--mem=192G", "--time=16:00:00", "--array=0-2"]
    assert labels[-1] == str(fs.LABELS_JOB) and compare[-1] == str(fs.COMPARE_JOB)
    assert compare[0] == "--dependency=afterany:4242"
    env_labels, env_compare = exported(labels), exported(compare)
    assert env_labels["ATTEMPT"] == env_compare["ATTEMPT"] == "2" and "SCORES" not in env_labels
    assert env_compare["SCORES"] == str(scores.resolve()) and env_labels["FS_WORK"] == str((tmp / "w").resolve())
    got = []
    for i in range(3):                       # each array task of the repeat labels one of the configs
        o = opts(split(job(stubs, "fullscore_labels.sbatch", **env_labels, SLURM_ARRAY_JOB_ID="4242",
                           SLURM_ARRAY_TASK_ID=str(i), SLURM_ARRAY_TASK_MIN="0", SLURM_ARRAY_TASK_COUNT="3"))[1])
        assert o["--attempt"] == ["2"] and o["--work"] == [env_labels["FS_WORK"]]
        chosen = fs.select_configs(needed, o["--only"], fs.parse_slice(o["--slice"][0]))
        assert len(chosen) == 1
        got += chosen
    assert sorted(got) == need.configs
    o = opts(split(job(stubs, "fullscore_compare.sbatch", **env_compare, SLURM_JOB_ID="4243"))[1])
    assert (o["--attempt"], o["--out"], o["--name"]) == (["2"], [str(scores.resolve())], ["dev-x"])
    assert Path(env_compare["SCORES"]).parent == scores.resolve().parent
