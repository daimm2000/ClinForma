# ClinForma

ClinForma turns a plain-language request for an EHR prediction task, such as "predict 30-day readmission among
adults with heart failure", into a structured task spec and then into an executable
[ACES](https://github.com/justin13601/ACES) config over [MEDS](https://github.com/Medical-Event-Data-Standard/meds)
data. Specialty agents propose the parts of the spec they own, the user is asked only about decisions that change
some patient's label, and an independent auditing agent tests the config on synthetic boundary patients before it
is accepted.

Course project for COMS E6998-007 (Columbia, Fall 2026): Michelle Dai, Mingyang Li, Haoyu (Howie) Gong.

![Architecture](docs/figures/architecture.png)

- **MEDS** (Medical Event Data Standard): EHR data as a stream of timestamped events per patient.
- **ACES** (Automatic Cohort Extraction System): a YAML config language that extracts a cohort, prediction
  times and labels from MEDS data.
- **Cohort**: the patients and time points a task uses. **Prediction time**: when the model predicts; only data
  before it may be used.

LLM agents propose; deterministic code decides routing, budgets, pass/fail and retries. Agents exchange pydantic
objects through the shared task spec. Every question to the user must carry a concrete synthetic patient whose
label differs between the two alternatives.

## Three systems compared

All three get the same model, tools (over MCP), token cap (600,000 per run), question cap (4) and repair cap
(3 rounds):

| System | What it does |
|---|---|
| `single` | One agent with all tools: asks, writes the config, writes its own test patients and repairs. |
| `fixed` | Triage, the planner and all five specialists in a fixed order; implementer and auditor; on a failed audit the implementer revises and every specialist reviews. |
| `adaptive` | Triage calls only the specialists the request needs; the auditor labels each failure and code routes it (config bug → implementer, spec ambiguity → the field's owner, who may ask the user, expectation error → auditor). After the audit the spec changes only on a user's answer (r4): without one, the spec is put back and the config stands for that patient. |

## Setup

Requirements: macOS or Linux, Python 3.13 (the tested version; 3.14 is not supported), [uv](https://docs.astral.sh/uv/), and
the [Claude Code](https://claude.com/claude-code) CLI logged in (the default LLM backend calls `claude -p`, so it
uses your Claude subscription and needs no API key).

```bash
git clone https://github.com/daimm2000/ClinForma.git && cd ClinForma

# main environment
uv venv --python 3.13 .venv
uv pip install --python .venv -r requirements.txt
uv pip install --python .venv -e .
source .venv/bin/activate

# configuration: copy and edit (the defaults use the claude CLI with claude-sonnet-5-5)
cp .env.example .env

# MIMIC-IV demo in MEDS (open access, 100 patients; about 1 minute, ~25 MB); separate ETL environment
uv venv --python 3.13 .venv-etl
uv pip install --python .venv-etl/bin/python -r requirements-etl.txt
bash scripts/build_demo_data.sh

# check everything (python, packages, data, ACES, MCP, model, demo app)
python scripts/preflight.py
pytest -q
```

## Usage

```bash
# the demo app (one screen, live; http://localhost:8501)
streamlit run demo/app.py
# offline replay of a saved run, labelled REPLAY on screen
streamlit run demo/app.py -- --replay demo/replays/hf_adaptive_final

# one system on one task folder (the simulated user answers; prints the score)
python -m clinforma.run --system adaptive --task eval/tasks/dev/hf_readmission_30d
# one system on your own request (you answer the questions at the terminal)
python -m clinforma.run --system adaptive --request "Predict 30-day readmission among adults with heart failure."

# the batch evaluation (systems x tasks x runs) and its table and figures
python experiments/evaluate.py --config experiments/config.yaml
python experiments/evaluate.py --table results/eval/dev

# tools on their own
python -m clinforma.tools.lookup_codes "creatinine"
python -m clinforma.tools.aces_runner <config.yaml> --data demo
python -m clinforma.mcp_server                 # stdio MCP server: lookup_codes, run_aces, build_timeline
python -m clinforma.eval.check_task eval/tasks/dev/hf_readmission_30d
```

`docs/demo_runbook.md` is the step-by-step demo script with fallbacks.

## Configuration (`.env`)

| Variable | Meaning |
|---|---|
| `LLM_PROVIDER` | `claude_code` (default: the `claude -p` CLI), `gemini` (Gemini on Google Cloud with application-default credentials), or `anthropic` (Messages API key) |
| `LLM_MODEL`, `LLM_EFFORT` | the Claude model (pin the full ID, e.g. `claude-sonnet-5-5`) and one fixed effort level for every call |
| `MAX_USD` | hard cap on **billed** spend; the runner stops before going past it |
| `TOOLS_BACKEND` | `mcp` (default: agents reach the tools through the stdio MCP server) or `local` (in-process) |
| `DEMO_DATA` | the MEDS demo file built by `scripts/build_demo_data.sh` |

`.env` is gitignored; never commit keys.

## Evaluation

- Task folders (`eval/tasks/<set>/<id>/`): the request, a reference spec and ACES config, hidden synthetic
  boundary patients with expected rows, the decisions a good system should ask about, and a mutation check
  showing that the hidden patients detect small config changes (`docs/task_authoring.md`).
- Dev tasks (`eval/tasks/dev/`) were used for development. Held-out tasks were drafted in a separate, isolated
  Claude Code session, reviewed, and frozen (git tag `heldout-freeze`) before any system ran on them; the system
  was frozen (`system-freeze`) before the formal run.
- A simulated user answers each question from the reference spec only.
- Primary metric: whole-task correctness, i.e. the same rows (patient, prediction time, label) as the reference
  on the MIMIC-IV demo and on every hidden patient. Secondary: clarification recall and precision, configs
  repaired or broken by the audit, tokens, calls and time. Intervals are Wilson 95%; systems are compared with
  an exact sign test on tasks where exactly one system is correct.
- Results: `results/eval/<name>/table.md` and figures next to it; dev batches are in `results/eval/dev*`.

## Cost

On the dev tasks a run used about 50k–130k tokens and 30–70 s (median per system in
`results/eval/<name>/table.md`), roughly $0.20–0.30 per run at API list price. With `LLM_PROVIDER=claude_code`
the calls run on the Claude subscription and are not billed; Gemini calls are billed and metered against
`MAX_USD`.

## Data and privacy

The system, the agents and the tests use only the public MIMIC-IV demo and synthetic patients. Credentialed
MIMIC-IV data never reaches an LLM: the downstream scripts (`scripts/downstream/`) are run by a credentialed
person outside Claude Code and print aggregate numbers only. See `data/README.md`.

## Troubleshooting

| Problem | Fix |
|---|---|
| `claude: command not found`, or the LLM preflight check fails | Install Claude Code and log in (`claude`), or set `CLAUDE_CLI` to its path. |
| `MEDS_transform-stage: command not found` | Build the demo data with `bash scripts/build_demo_data.sh` (it activates `.venv-etl`). |
| Tests marked `demo_data` fail | Build the demo data first. Live LLM tests are skipped unless `CLINFORMA_LIVE=1`. |
| The MCP server does not start | Run with `TOOLS_BACKEND=local` to call the tools in-process. |
| Port 8501 in use | `streamlit run demo/app.py --server.port 8502` |
| Python 3.14 | Not supported by the pinned packages; use 3.13. |

## Repository layout

```
src/clinforma/   spec.py (TaskSpec, decision-point keys), llm.py, tools/, mcp_server.py, agents/, prompts/,
                 orchestrator.py, eval/ (check_task, scorer, simulated user, report), run.py, live.py
demo/            app.py (Streamlit), sample_inputs.json, replays/
experiments/     evaluate.py, config.yaml
eval/tasks/      dev/ and heldout/ task folders
results/eval/    scores, tables and figures per batch
scripts/         build_demo_data.sh, preflight.py, figure scripts, downstream/
docs/            PROJECT_BRIEF.md, PROGRESS.md, decision_point_keys.md, demo_vocab.md, task_authoring.md,
                 slides_outline.md, slides/ (the Dec 7 deck, one HTML file per slide), demo_runbook.md, figures/
tests/           unit, integration and demo smoke tests
```

## Use of AI tools

Claude Code helped write the code, tests and documentation of this project, and a person reviewed every change.
Commits made with its help keep their co-author lines. The agents inside ClinForma call a pretrained LLM
(Claude Sonnet via the Claude Code CLI by default); no model was fine-tuned.

## References

- Xu, Gallifant, Johnson, McDermott. ACES: Automatic Cohort Extraction System for Event-Stream Datasets. ICLR 2025.
- Medical Event Data Standard (MEDS), https://github.com/Medical-Event-Data-Standard/meds
- Johnson et al. MIMIC-IV Clinical Database Demo (v2.2). PhysioNet, 2023. https://doi.org/10.13026/dp1f-ex47
- Model Context Protocol, https://modelcontextprotocol.io

## SQL correction experiments (0.7.4)

[SQL_multiagent](SQL_multiagent/README.md) contains the SCARE SQL correction subproject, unified B0–B3 workflows, local schema knowledge, a runnable notebook and diagnostic evaluation. Its SQLite workflow is separate from the MEDS/ACES application above.


## Naive benchmarking

[Naive_benchmarking](Naive_benchmarking/README.md) groups the initial [ClinSQL experiments](Naive_benchmarking/ClinSQL_benchmarking/) and [SM3 benchmark reproduction](Naive_benchmarking/SM3_benchmarking/README.md). The SCARE multi-agent workflows and their [40-task results](SQL_multiagent/README.md#results-on-40-scare-tasks) remain in `SQL_multiagent/`.
