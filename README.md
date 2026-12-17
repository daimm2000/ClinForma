# ClinForma

ClinForma turns a plain-language request for an EHR prediction task, such as "predict 30-day readmission among
adults with heart failure", into a structured task spec and then into an executable
[ACES](https://github.com/justin13601/ACES) config over [MEDS](https://github.com/Medical-Event-Data-Standard/meds)
data. Specialty agents propose the parts of the spec they own, the user is asked only about decisions that change
some patient's label, and an independent auditing agent tests the config on synthetic boundary patients before it
is accepted.

Video demo: [demo](https://github.com/Medical-Event-Data-Standard/meds](https://drive.google.com/drive/folders/1wskO-l1cpYrWpTPFqu3DgLoU1D79FX8K)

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
| `adaptive` | Triage calls only the specialists the request needs; the auditor labels each failure and code routes it (config bug → implementer, spec ambiguity → the field's owner, who may ask the user, expectation error → auditor). After the audit the spec changes only on a user's answer: without one, the spec is put back and the config stands for that patient. A question about a code set that the usual definitions already settle is asked last, only if a question slot is left (r6, taken from the SQL multi-agent study in `SQL_multiagent/`). |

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
# the demo app (one screen, live; http://localhost:8501): pick one of the examples or type your own request
streamlit run demo/app.py
# offline replay of a saved run (the heart-failure example of the Dec 7 demo), labelled REPLAY on screen
streamlit run demo/app.py --server.port 8502 -- --replay demo/replays/hf_adaptive_gemini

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
- Dev tasks (`eval/tasks/dev/`) were used for development. The 15 held-out tasks (`eval/tasks/heldout/`) were
  drafted in a separate, isolated Claude Code session, reviewed, and frozen (git tag `heldout-freeze`, and
  `heldout-freeze-2` after one correction) before any system ran on them; the systems were frozen
  (`system-freeze`) before the first held-out run.
- A simulated user answers each question from the reference spec only.
- Primary metric: whole-task correctness, i.e. the same rows (patient, prediction time, label) as the reference
  on full MIMIC-IV and on every hidden boundary patient. Secondary: must-ask answers received, questions,
  configs repaired or broken by the audit, tokens and time. Intervals are Wilson 95%; systems are compared with
  an exact sign test on tasks where exactly one system is correct.

**Results** (15 held-out tasks, one run per system and task, claude-sonnet-5-5; `results/eval/heldout-rev6a-full/`):

| System | Exactly right | Must-ask answers received | Median tokens per run |
|---|---|---|---|
| single | 8/15 | 62% | 212k |
| fixed | 10/15 | 90% | 171k |
| adaptive | 10/15 | 92% | 156k |

These numbers come from the final revision. The first held-out run used the code at `system-freeze` (5, 3 and
2 of 15; `results/eval/heldout-full/`); all three systems were then revised with those results in view (r1 to
r3), and the adaptive graph twice more (r4, r6). Every revision's batch is kept and labelled in
`results/eval/` (see `results/README.md`), so the final numbers are not a clean held-out estimate.

## Cost

On the held-out tasks a run's median was 156k–212k tokens (table above). With `LLM_PROVIDER=claude_code` the
calls run on the Claude subscription and are not billed; Gemini calls are billed and metered against `MAX_USD`
(a run of the heart-failure example costs about $0.30).

## Data and privacy

The system, the agents and the tests use only the public MIMIC-IV demo and synthetic patients. Credentialed
MIMIC-IV data never reaches an LLM: scoring on full MIMIC-IV runs as batch jobs on a credentialed cluster
(`scripts/downstream/`), which write only status files and aggregate outputs, never patient-level data. See
`data/README.md`.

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
results/eval/    scores, tables and figures per batch (index: results/README.md)
scripts/         build_demo_data.sh, preflight.py, figure scripts, downstream/
docs/            architecture.md, analysis_plan.md, decision_point_keys.md, task_authoring.md, demo_vocab.md,
                 demo_runbook.md, slides/ (the Dec 7 deck, one HTML file per slide), figures/, proposal.pdf
tests/           unit, integration and demo smoke tests
```

## Use of AI tools

Claude Code helped write the code, tests and documentation of this project, and a person reviewed every change.
Commits made with its help keep their co-author lines. The agents inside ClinForma call a pretrained LLM
(Claude Sonnet via the Claude Code CLI by default); no model was fine-tuned. Comments in the code cite the
project's rules for that assistant as "CLAUDE.md hard rule N": 1, credentialed data never reaches an LLM; 2, the
held-out tasks stay unseen during development and are reported in aggregate only; 4, the three systems get the
same model, tools and caps; 6, no full-data outputs in git. Citations of PROGRESS.md or ROADMAP.md refer to the
development log, which is not part of this repository.

## References

- Xu, Gallifant, Johnson, McDermott. ACES: Automatic Cohort Extraction System for Event-Stream Datasets. ICLR 2025.
- Medical Event Data Standard (MEDS), https://github.com/Medical-Event-Data-Standard/meds
- Johnson et al. MIMIC-IV Clinical Database Demo (v2.2). PhysioNet, 2023. https://doi.org/10.13026/dp1f-ex47
- Model Context Protocol, https://modelcontextprotocol.io

## SQL correction experiments (0.7.4)

[SQL_multiagent](SQL_multiagent/README.md) contains the SCARE SQL correction subproject, unified B0–B3 workflows, local schema knowledge, a runnable notebook and diagnostic evaluation. Its SQLite workflow is separate from the MEDS/ACES application above.


## Naive benchmarking

[Naive_benchmarking](Naive_benchmarking/README.md) groups the initial [ClinSQL experiments](Naive_benchmarking/ClinSQL_benchmarking/) and [SM3 benchmark reproduction](Naive_benchmarking/SM3_benchmarking/README.md). The SCARE multi-agent workflows and their [40-task results](SQL_multiagent/README.md#results-on-40-scare-tasks) remain in `SQL_multiagent/`.
