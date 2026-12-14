"""The report's method text agrees with the analysis plan and with hard rule 1 as amended on Dec 4.

These read the LaTeX sources and the report outline only. They keep out three things a review found: statistics
that plan §6 does not use, a data statement that says a person scored the runs without any language model (since
Dec 4 Claude Code submits the full-data jobs and reads only their status files and aggregate outputs), and a code
count that does not belong with the 96 codes of plan §17.
"""
import pytest

from clinforma.paths import REPO_ROOT

REPORT = REPO_ROOT / "docs" / "report"
pytestmark = pytest.mark.skipif(not (REPORT / "sections").is_dir(),
                                reason="the report draft is a working file, not part of the repository")


def _text(path) -> str:
    return " ".join(path.read_text().split())          # one line: a phrase may break across source lines


def _sources() -> dict[str, str]:
    return {p.name: _text(p) for p in [*sorted((REPORT / "sections").glob("*.tex")), REPORT / "outline.md"]}


def test_the_statistics_are_those_of_plan_5_and_6():
    for name, text in _sources().items():
        assert "bootstrap interval" not in text, name                      # plan §6: not used
        assert "exact sign test on the tasks where exactly one" not in text, name
        assert "paired sign tests" not in text, name
    setup = _text(REPORT / "sections" / "setup.tex")
    for part in ("sign-flip permutation test over tasks", "at least six tasks", "Holm's step-down procedure",
                 "whose $n$ is the number of tasks", "Newcombe's interval for paired proportions",
                 "no bootstrap over tasks"):
        assert part in setup, part


def test_the_data_statement_follows_hard_rule_1_as_amended():
    for name, text in _sources().items():
        for old in ("A person runs the scoring script", "by one person and without any language model",
                    "by a person, with no language model involved", "a person runs both on a cluster"):
            assert old not in text, (name, old)
    for name in ("setup.tex", "backmatter.tex"):
        text = _text(REPORT / "sections" / name)
        assert "status files and aggregate outputs" in text and "no patient-level data" in text, name


def test_the_demo_code_counts_agree_with_plan_17():
    # plan §17 counts the 96 codes that the full data lack against the demo's 11,292; the events use 10,286 of them
    setup = _text(REPORT / "sections" / "setup.tex")
    assert "10,286 of the 11,292 codes" in setup and "Of the demo's 11,292 codes, 96 do not occur" in setup
    assert "10,286 distinct codes." not in setup
