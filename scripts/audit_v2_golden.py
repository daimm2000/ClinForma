"""Fingerprints of what the v1 systems send to the LLM, for the auditor-v2 identity test (plan §7).

    PYTHONPATH=<checkout at system-freeze>/src python scripts/audit_v2_golden.py --out tests/fixtures/audit_v2/v1_golden.json
    PYTHONPATH=src python scripts/audit_v2_golden.py --print [--with-variant]

Written once from the code at git tag ``system-freeze``; the test recomputes it from the current code, without the
variant and after importing it and entering and leaving ``enabled()``, and compares. It holds: the prompt hashes a run
records in meta['prompts'], the sha256 of every v1 system prompt, of every agents/schemas.py JSON schema, and the
response-cache key of a fixed request. Reads prompt files and code only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def compute() -> dict:
    from pydantic import BaseModel

    from clinforma import prompts
    from clinforma.agents import schemas, workflow
    from clinforma.agents.profiles import load_profiles, roster_text
    from clinforma.llm import ResponseCache

    profiles = load_profiles()
    systems = {
        "auditor": workflow.sys_prompt("auditor"),
        "auditor_review": workflow.sys_prompt("auditor_review"),
        "implementer": workflow.sys_prompt("implementer"),
        "implementer_fix": workflow.sys_prompt("implementer_fix"),
        "planner": workflow.sys_prompt("planner"),
        "triage": workflow.sys_prompt("triage", guides=("data_guide",)) + "\n\n# Specialists\n" + roster_text(profiles),
    }
    for name, p in profiles.items():
        systems[f"specialist/{name}"] = workflow.sys_prompt(
            "specialist", guides=("data_guide",), repl={"{title}": p.title, "{domain}": p.domain, "{profile}": p.notes})
        systems[f"reviewer/{name}"] = workflow.sys_prompt("reviewer", repl={"{title}": p.title, "{domain}": p.domain})
    classes = {n: c for n, c in vars(schemas).items()
               if isinstance(c, type) and issubclass(c, BaseModel) and c.__module__ == schemas.__name__}
    key = ResponseCache.key(provider="claude_code", model="claude-sonnet-5-5", effort="low", system="system text",
                            prompt="prompt text", schema={"title": "X", "type": "object"}, run_index=0,
                            scope="adaptive", backend_version=2)
    return {
        "prompt_hashes": prompts.hashes(workflow.all_prompt_names()),
        "system_prompts": {k: _sha(v) for k, v in sorted(systems.items())},
        "schemas": {n: _sha(json.dumps(c.model_json_schema(), sort_keys=True)) for n, c in sorted(classes.items())},
        "cache_key": key,
        "run_adaptive_module": workflow.run_adaptive.__module__,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", help="write the fingerprints to this JSON file")
    ap.add_argument("--print", action="store_true", help="print the fingerprints as JSON")
    ap.add_argument("--with-variant", action="store_true",
                    help="import the auditor-v2 variant and enter and leave enabled() first")
    a = ap.parse_args(argv)
    if a.with_variant:
        from clinforma.variants.audit_v2 import enabled

        with enabled():
            pass
    out = compute()
    text = json.dumps(out, indent=1, sort_keys=True) + "\n"
    if a.out:
        Path(a.out).write_text(text)
    if a.print or not a.out:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
