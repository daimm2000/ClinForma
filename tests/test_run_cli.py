from types import SimpleNamespace

import pytest

import clinforma.orchestrator
from clinforma import run
from clinforma.paths import REPO_ROOT

HF = REPO_ROOT / "eval" / "tasks" / "dev" / "hf_readmission_30d"


class _Stop(Exception):
    pass


@pytest.mark.parametrize("extra, informative", [([], True), (["--user", "hidden-spec"], True),
                                                (["--user", "no-answers"], False)])
def test_run_builds_the_simulated_user_from_the_user_flag(monkeypatch, extra, informative):
    seen = SimpleNamespace()

    def fake_run_system(system, request, user, **kw):
        seen.user = user
        raise _Stop

    monkeypatch.setattr(clinforma.orchestrator, "run_system", fake_run_system)
    with pytest.raises(_Stop):
        run.main(["--system", "adaptive", "--task", str(HF), "--quiet", *extra])
    assert seen.user.informative is informative


def test_run_rejects_an_unknown_user_mode():
    with pytest.raises(SystemExit):
        run.main(["--system", "adaptive", "--task", str(HF), "--user", "silent"])
