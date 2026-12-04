"""second_reference: a second, independently written reference config for a task (authoring kit).

    python -m clinforma.eval.second_reference <task_folder>... [--out reference_g.yaml] [--provider gemini]

A model of another family than the one that wrote ``reference.yaml`` (default: Gemini) writes an ACES
config from ``hidden_spec.yaml`` alone: the keys, values and notes. It never sees ``reference.yaml``,
``timelines.yaml``, ``request.md`` or the system under evaluation; its ACES primer is section 4 of
``docs/task_authoring.md``, the same text the first reference's author had. The reply is accepted once
it loads in ACES and runs on the demo data; the ACES error goes back to the model up to two times.

Then ``python -m clinforma.eval.compare_refs <task_folder> --other reference_g.yaml`` lists every patient
whose rows differ between the two configs, and the task author settles each difference against
``hidden_spec.yaml``. This replaces the proposal's check by a second teammate (brief §5.3).

Nothing is cached, so no text derived from a held-out task stays inside the repository. Exit code 0 when
every task got a config, 1 otherwise.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml
from pydantic import BaseModel, Field, ValidationError

from clinforma.llm import LLMClient, LLMConfig, LLMError, SpendCapReached
from clinforma.paths import REPO_ROOT, demo_data_path
from clinforma.spec import HiddenSpec
from clinforma.tools.aces_runner import AcesError, load_config, run_aces_df

PRIMER_DOC = REPO_ROOT / "docs" / "task_authoring.md"
PRIMER_START, PRIMER_END = "## 4. ACES in brief", "## 5. check_task"

SYSTEM = """You write ACES task configs (es-aces 0.8.2) for prediction tasks over MEDS data built from MIMIC-IV.

You get the settled decisions of one task: decision-point keys, each with a precise value and a one-sentence
note. Write one ACES config that implements exactly these decisions. Rules:
- Implement every decision that changes which samples exist or what their labels are. Add no criterion that
  the decisions do not state.
- Use the codes and regular expressions given in the values, character for character.
- Follow the values on what each window is anchored to, on durations, and on whether each bound is inclusive.
- Exactly one window carries `label`, and exactly one carries `index_timestamp` (the prediction time).

Reply with the config as YAML text in `config_yaml`, and one or two sentences in `remarks` on any decision
whose value you found ambiguous (empty if none).

"""


class SecondReference(BaseModel):
    config_yaml: str = Field(description="The complete ACES config, as YAML text")
    remarks: str = Field(default="", description="Ambiguities in the decisions, if any; otherwise empty")


def aces_primer() -> str:
    """Section 4 of the task-authoring guide ("ACES in brief")."""
    text = PRIMER_DOC.read_text(encoding="utf-8")
    start, end = text.index(PRIMER_START), text.index(PRIMER_END)
    return text[start:end].strip()


def decisions_text(hidden: HiddenSpec) -> str:
    lines = [f"# Task {hidden.task_id}: settled decisions", ""]
    for key, f in hidden.fields.items():
        value = f.value if isinstance(f.value, str) else yaml.safe_dump(f.value, default_flow_style=True).strip()
        lines += [f"- `{key}`", f"  value: {value}", f"  note: {f.note}"]
    lines += ["", "Write the ACES config for this task."]
    return "\n".join(lines)


def _check(reply: SecondReference) -> None:
    """Raise ValueError (the model sees it and retries) unless the config loads and runs on the demo data."""
    text = reply.config_yaml.strip()
    if text.startswith("```"):
        raise ValueError("config_yaml must be plain YAML text, without a code fence")
    try:
        load_config(text)
        run_aces_df(text, demo_data_path())
    except AcesError as e:
        raise ValueError(f"ACES rejected the config: {e}") from e


def write_second_reference(folder: str | Path, llm: LLMClient, out_name: str = "reference_g.yaml") -> Path:
    """Write ``<folder>/<out_name>`` from ``<folder>/hidden_spec.yaml`` alone; returns the path written."""
    folder = Path(folder)
    if out_name == "reference.yaml":
        raise ValueError("refusing to overwrite reference.yaml")
    try:
        hidden = HiddenSpec.model_validate(yaml.safe_load((folder / "hidden_spec.yaml").read_text()))
    except (OSError, ValidationError, yaml.YAMLError) as e:
        raise ValueError(f"{folder.name}: hidden_spec.yaml: {e}") from e
    reply = llm.structured("second_reference", SYSTEM + aces_primer(), decisions_text(hidden), SecondReference,
                           check=_check)
    header = (f"# Second reference for {hidden.task_id}: written by {llm.cfg.model} from hidden_spec.yaml alone\n"
              f"# (python -m clinforma.eval.second_reference). Compare with: python -m clinforma.eval.compare_refs\n")
    if reply.remarks.strip():
        header += "".join(f"# remark: {line}\n" for line in reply.remarks.strip().splitlines())
    out = folder / out_name
    out.write_text(header + reply.config_yaml.strip() + "\n")
    return out


def main(argv: list[str] | None = None, llm: LLMClient | None = None) -> int:
    ap = argparse.ArgumentParser(description="Have a model of another family write a second reference config "
                                             "from hidden_spec.yaml alone.")
    ap.add_argument("folders", nargs="+", help="task folder(s)")
    ap.add_argument("--out", default="reference_g.yaml", help="file name inside each task folder")
    ap.add_argument("--provider", default="gemini", choices=["gemini", "claude_code"])
    ap.add_argument("--effort", default="high", help="thinking level for the second model (default high)")
    ap.add_argument("--force", action="store_true", help="overwrite an existing file")
    args = ap.parse_args(argv)
    if llm is None:
        llm = LLMClient(LLMConfig.from_env(provider=args.provider, effort=args.effort), use_cache=False)
    failed = 0
    for f in args.folders:
        folder = Path(f)
        if (folder / args.out).exists() and not args.force:
            print(f"second_reference {folder.name}: {args.out} exists, kept (use --force to rewrite it)")
            continue
        try:
            out = write_second_reference(folder, llm, args.out)
        except SpendCapReached as e:
            print(f"second_reference {folder.name}: STOPPED: {e}")
            return 1
        except (LLMError, ValueError) as e:
            failed += 1
            print(f"second_reference {folder.name}: FAILED: {type(e).__name__}: {str(e)[:600]}")
            continue
        print(f"second_reference {folder.name}: wrote {out} ({llm.cfg.model})")
    usage = llm.budget.to_dict().get("total", {})
    print(f"  calls: {usage.get('calls', 0)}, tokens: {usage.get('tokens', 0)}, "
          f"billed: ${usage.get('usd_billed', 0.0):.3f}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
