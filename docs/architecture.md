# Architecture

ClinForma turns a request for an EHR prediction task into a task spec and an ACES config, asks the user about the
decisions that change labels, and tests the config on synthetic patients before accepting it. This page describes
how the parts fit together and where each lives in the code. The figure is `docs/figures/architecture.png`
(`scripts/make_architecture_figure.py`).

One principle runs through the design: **language models propose, code decides.** Routing, budgets, who may write
which field, which question reaches the user, pass/fail and retries are all plain Python.

## The task spec (`src/clinforma/spec.py`)

A spec holds one field per decision point. Each field records its value, its source (`request`, `user`,
`default` or `agent`), its owner, who decided it, and why. The keys are frozen (TaskSpec v1.0,
`docs/decision_point_keys.md`):

- nine fixed keys: `cohort.trigger`, `cohort.sampling`, `timing.prediction_time`, `timing.input_window`,
  `timing.gap`, `outcome.event`, `outcome.window`, `outcome.boundary`, `outcome.censoring`;
- four key families for task-specific decisions: `cohort.inclusion.<name>`, `cohort.exclusion.<name>`,
  `codes.<concept>` and `codes.<concept>.threshold`.

The keys serve three purposes: agents exchange decisions through them, the simulated user answers by key, and the
scorer matches the questions a system asked against the decisions a task needs (with aliases on family keys).

## Agents (`src/clinforma/agents/`, prompts in `src/clinforma/prompts/`)

Every agent call returns a pydantic object; there is no free-form chat between agents.

| Agent | Output | Notes |
|---|---|---|
| Triage | which fixed keys the request settles; the clinical concepts and their owner; which specialists to call or skip, with reasons | one structured call |
| Planner | spec fields for cohort structure, timing and non-clinical criteria (age, in-hospital death, length of stay); up to 3 questions; `not_asked` reasons | one structured call |
| Specialists (cardiology, critical care, lab, nephrology, pharmacy) | `codes.<concept>`, thresholds and the criteria that use them; up to 3 questions; `not_asked` reasons | a tool loop with `lookup_codes`, at most 6 steps; each profile is one prompt file (`prompts/profiles/`) |
| Implementer | the ACES config | must run on the demo data; up to 3 attempts per call |
| Auditor | 6–10 synthetic patients with expected rows, written from the request and spec only | never sees the config; runs in a thread alongside the implementer |
| Failure review (auditor) | for each failing patient: config bug, spec ambiguity or expectation error | adaptive system only |
| Reviewers (each specialist) | issues in the config against the spec | fixed system only |
| Single agent | spec, `not_asked`, config and its own test patients | the baseline: one tool loop with every tool, at most 24 steps |

All agents share the same domain notes (`prompts/aces_guide.md`, `prompts/data_guide.md`), including the list of
decisions requests usually leave open and their usual defaults, so the three systems start from the same knowledge.

## Rules that code enforces

- **Ownership** (`workflow.may_write`, `apply_proposal`). Fixed keys belong to the planner. A family key belongs to
  the specialist triage assigned its concept to, otherwise to its first proposer. The user's answers are never
  overwritten. Only the user's answers carry source `user`.
- **Coverage** (`questions.coverage_problems`). Every open key, and every key settled with a usual definition, needs
  either a question or a `not_asked` reason. "Question budget" is accepted only once the agent has used its own
  question allowance. The same rule holds for the planner, each specialist and the single agent.
- **Questions** (`questions.QuestionDesk`). A question names one key, gives two alternatives and a concrete
  synthetic patient whose outcome differs between them, using codes from the demo vocabulary. Anything else is
  rejected without counting against the cap. The cap is 4 per run, shared by all agents. Proposals rank their own
  questions; code asks them round-robin by rank across proposers until the cap is used.
- **Audit** (`src/clinforma/audit.py`). The audit patients become a MEDS file; the config runs on them with ACES;
  each patient passes only if its rows (prediction time, label) equal the expected rows. After every repair, all
  patients run again.
- **Budgets** (`src/clinforma/llm.py`, `state.Caps`). A token cap of 600,000 per run, at most 3 repair rounds,
  step caps on tool loops, and `MAX_USD` on billed spend. At the token cap a run stops and keeps its best config.

## The three systems (`src/clinforma/orchestrator.py`, `agents/workflow.py`, `agents/single_agent.py`)

| | single | fixed | adaptive |
|---|---|---|---|
| Who proposes | the one agent | planner and all five specialists, in a fixed order, each seeing the spec so far | planner and the specialists triage chose, in parallel |
| Questions | the agent calls `ask_user` | round-robin queue, cap 4 | round-robin queue, cap 4 |
| Testing | its own test patients | independent auditor | independent auditor |
| On a failed audit | the agent repairs its own config | the implementer revises; every specialist reviews the config; the implementer revises again if they found issues | the failure review labels each failure; code routes a config bug to the implementer, a spec ambiguity to the field's owner (who may ask the user), an expectation error to the auditor (once per patient); after the audit the spec changes only on a user's answer (r4): without one, code puts the spec back and the patient takes the config's rows |
| Stops | `finish`, step cap or token cap | all patients pass, 3 repair rounds, or the token cap | same as fixed |

All three use the same model, tools, token cap, question cap and repair cap.

## Tools (`src/clinforma/tools/`, `src/clinforma/mcp_server.py`)

- `lookup_codes`: search the demo vocabulary by words or by code regex; returns codes with counts, units and
  value ranges.
- `run_aces`: run an ACES config on the demo data or on given patients; returns rows, positives and errors.
- `build_timeline`: turn synthetic patient events into a MEDS file.

The agents reach them through an MCP server over stdio (`mcp` 2.3.0); an in-process fallback (`TOOLS_BACKEND=local`)
calls the same functions.

## LLM wrapper (`src/clinforma/llm.py`)

One interface for every provider (the `claude -p` CLI by default; Gemini and the Anthropic API optional):

- structured output against the pydantic schema, with validation retries that send the error back;
- a provider-independent tool loop: each step is one structured call returning `{thought, action, args, final}`;
  code runs the action and appends the result to the next prompt;
- per-role token metering, the token cap, and a spend ledger for billed providers;
- a response cache keyed by the model, prompts, schema, run index and system, so a crashed run can resume
  without paying twice.

## Runs, traces and scoring

- `RunState` (`state.py`) is checkpointed to `state.json` after each step; `trace.jsonl` records every LLM call,
  tool call, question, answer, config, audit round and failure review.
- `python -m clinforma.run` runs one system on one task; `experiments/evaluate.py` runs systems x tasks x runs,
  each run in its own process, and writes `results/eval/<name>/` (scores, `table.md`, figures).
- The scorer (`eval/scorer.py`) compares the final config's rows with the reference config's rows on the demo
  data and on the task's hidden patients (whole-task correctness), and computes clarification recall and
  precision, audit agreement, repaired and regressed configs, tokens, calls and time.
- `python -m clinforma.eval.case_study <run_dir>` renders one run as a Markdown case study.

## Demo (`demo/app.py`, `src/clinforma/live.py`)

A Streamlit app on one screen: triage, questions (answered in the UI), the spec with who decided each field, the
config, the audit rounds with the failure review, and the result. A run executes in a background thread and the
page polls its checkpoint. A replay mode plays back a saved run, labelled REPLAY. `scripts/preflight.py` checks the
environment before a demo.
