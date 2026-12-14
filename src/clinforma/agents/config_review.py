"""r6 step B: two independent reviews of the final config, then one revision that the implementer judges (adaptive
graph only; ``workflow.config_review_round``).

After the teammate's B2 design (SQL_multiagent v0.7.4 on origin/main: two reviewers with distinct lenses, each
returning at most three issues that quote a citable source verbatim; review boundaries; one revision in which the
writer judges the reports as fallible proposals; execution feedback without rows). In ClinForma the spec is the
question-first plan and the audit is the execution check, so the reviews come last, on the config the audit
leaves, and look at what the auditor's patients do not test. ClinForma adds checks by code (LLMs propose, code
decides):

- a quote must be found in the source the issue names (``quote_problems``), as in the teammate's
  ``requirement_quote`` check;
- every issue carries a synthetic patient with the rows its quoted words imply, and code runs the current config
  on it: an issue whose patient the config already gets right is refuted (``classify``);
- the revision is kept only when it runs on the demo data, loses no test patient of the auditor's that the current
  config passes, and gives the quoted rows to the patient of an applied issue (``gate_problems``).
"""

from __future__ import annotations

from clinforma.agents import grounding
from clinforma.agents.schemas import ConfigIssue
from clinforma.audit import AUDIT_ID_BASE, AuditReport

LENSES = {
    "semantic": ("meaning", "Your lens is the config's meaning: check it against the request, the user's answers and "
                 "the spec, for the population (the trigger, each trigger or only the first, every inclusion and "
                 "exclusion and the time it covers), the prediction time, the outcome (which records count and the "
                 "window they must fall in) and every decision the spec records."),
    "aces": ("ACES semantics", "Your lens is how ACES evaluates the config: for each window, its anchors and "
             "duration, which events exactly at each bound count (the inclusive flags; events of one minute are "
             "merged), which event a `->` bound finds (one at the trigger's own minute, one of another stay), what "
             "each `has` constraint removes; each predicate (regex breadth, exact codes, value bounds and their "
             "flags); the label window and the index timestamp. A config that runs is not therefore correct."),
}
ROLE = {lens: f"reviewer_{lens}" for lens in LENSES}
SOURCES = ("request", "answer", "spec", "conventions", "guide")
MIN_QUOTE_TOKENS = 3
REVIEW_ID_BASE = AUDIT_ID_BASE + 100_000  # the reviewers' patients, apart from the auditor's


def quote_problems(issues: list[ConfigIssue], sources: dict[str, list[str]]) -> list[str]:
    """Each issue's quote has at least ``MIN_QUOTE_TOKENS`` words and is found (``grounding.quote_found``) in the
    source it names."""
    errs = []
    for i, iss in enumerate(issues):
        if len(grounding.tokens(iss.quote)) < MIN_QUOTE_TOKENS:
            errs.append(f"issues[{i}]: quote at least {MIN_QUOTE_TOKENS} words of the {iss.source}")
        elif not grounding.quote_found(iss.quote, sources.get(iss.source, [])):
            errs.append(f"issues[{i}]: the quote is not in the {iss.source}; copy words of that source exactly "
                        f"(sources: {', '.join(SOURCES)})")
    return errs


def code_problems(issues: list[ConfigIssue], known: frozenset[str] | set[str]) -> list[str]:
    """Each patient's timed events use codes of the demo vocabulary."""
    errs = []
    for i, iss in enumerate(issues):
        bad = sorted({e.code for e in iss.patient.events if e.time is not None and e.code not in known})
        if bad:
            errs.append(f"issues[{i}].patient: codes not in the demo vocabulary: {', '.join(bad)}")
    return errs


def valid_issues(issues: list[ConfigIssue], sources: dict[str, list[str]],
                 known: frozenset[str] | set[str]) -> list[ConfigIssue]:
    """The issues that pass both checks (a reply whose every retry failed them keeps these)."""
    return [iss for iss in issues if not quote_problems([iss], sources) and not code_problems([iss], known)]


def classify(rep: AuditReport) -> str:
    """One issue's patient run on the current config: ``shown`` (the config gives other rows than the quoted words
    imply), ``refuted`` (it already gives them) or ``unverifiable`` (the patient or the config did not run)."""
    if not rep.ok or not rep.results:
        return "unverifiable"
    return "refuted" if rep.results[0].passed else "shown"


def gate_problems(before: AuditReport, after: AuditReport | None, applied: AuditReport | None,
                  demo_ok: bool) -> list[str]:
    """Why a revision is refused ([] = keep it): it does not run on the demo data; it fails on the auditor's
    patients or loses one that the current config passes; it gives the quoted rows to no applied issue's patient."""
    if not demo_ok:
        return ["the revision does not run on the demo data"]
    errs = []
    if after is None or not after.ok:
        errs.append("the revision does not run on the auditor's test patients")
    else:
        passed = {r.index for r in before.results if r.passed} if before.ok else set()
        lost = sorted(passed - {r.index for r in after.results if r.passed})
        if lost:
            errs.append(f"the revision loses the auditor's test patients {lost}")
    if applied is None or not applied.ok or not any(r.passed for r in applied.results):
        errs.append("the revision gives the quoted rows to no applied issue's patient")
    return errs
