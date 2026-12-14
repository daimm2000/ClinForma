# Clinical SQL multi-agent workflows

Compare four ways to check a clinical question and its candidate SQL against MIMIC-IV: a direct answer, one agent with tools, fixed multi-agent review, and selective multi-agent review. All roles use the same configured Gemini model.

## Data and task

We use the **MIMIC-IV portion of [SCARE](https://github.com/glee4810/SCARE)**. Each task supplies a clinical question and candidate SQL; the environment supplies the local database schema, released relationships, and benchmark conventions. The system returns SQL for an answerable question, asks for clarification for an ambiguous question, or explains why the database cannot answer it.

The default selection is `manifests/mimic_iv_followup_seed20261206_n40.json`:

| Input category | Expected action | Tasks |
|---|---|---:|
| Answerable, correct candidate SQL | Preserve a correct result | 10 |
| Answerable, incorrect candidate SQL | Correct the query | 10 |
| Ambiguous question | Identify missing context and request clarification | 10 |
| Unanswerable question | Explain the unavailable information or unsupported request | 10 |

These 40 examples are development cases, not a held-out test set. A second manifest, `mimic_iv_pilot_seed42_n8.json`, contains a balanced eight-task smoke selection. `--limit` selects the first N task IDs in a manifest; increasing it does not create additional tasks. The runner rejects limits larger than the selection or batches larger than 100 tasks.

**Data access:** full [MIMIC-IV](https://physionet.org/content/mimiciv/) requires a credentialed PhysioNet account, the required training, and a signed data-use agreement. This implementation reproduces SCARE using its separately distributed benchmark SQLite database, based on the MIMIC-IV demo data. Obtain that file through SCARE's documented distribution and follow its terms. PhysioNet credentials are not entered into this runner. Google Cloud credentials, configured below, are separate and authorize model calls. Queries execute locally in SQLite; this package does not query MIMIC through BigQuery.

SCARE question/candidate files and evaluation helpers come from the pinned `vendor/SCARE` Git submodule (`ee26606edb32b1a8fe3ef1603b8d1dc78e024e3b`). Gold SQL and labels are used only after inference, never in agent prompts or review feedback. SQLite databases, credentials, caches, and run output are not committed.

## Workflows

| Method | Process | Agent-requested tools | Review |
|---|---|---|---|
| **B0: Direct answer** | Reads question, candidate SQL, schema, and conventions; submits an answer | None | None |
| **B1: Single agent with tools** | One agent retrieves evidence or validates SQL as needed, then submits an answer | Available | No separate planner or reviewer |
| **B2: Fixed multi-agent** | Coordinator → SQL agent → both reviewers → SQL agent considers feedback | Available before final revision | Semantic and SQL reviewers |
| **B3: Selective multi-agent** | Coordinator selects 0–2 reviewers; otherwise follows B2 | Available before final revision | Selected semantic and/or SQL reviewers |

For B2/B3, the coordinator first determines whether the question is answerable and extracts its requirements. Ambiguous or unanswerable requests stop there. For answerable requests, the SQL agent checks the supplied candidate and prepares a draft, which may preserve the original query. The program validates and executes that draft. Reviewers receive the requirements, draft, and execution status/errors, without patient-level result rows.

```mermaid
flowchart TD
    C["Coordinator: classify question and extract requirements"] --> A{"Answerable?"}
    A -->|No| N["Clarification or explanation"]
    A -->|Yes| S["SQL agent: check candidate and prepare draft"]
    S --> E["Program: validate and execute"]
    E --> R["B2: both reviewers; B3: selected 0–2 reviewers"]
    R --> D{"Cited issue or execution error?"}
    D -->|No| K["Keep draft"]
    D -->|Yes| V["Same SQL agent: judge feedback and revise at most once"]
    V --> F["Program: final validation and execution"]
```

The semantic reviewer checks the population, requested measure, and clinical meaning. The SQL reviewer checks joins, counting level, aggregation, and temporal conditions. Reviewers propose changes supported by requirement quotes and evidence IDs; the SQL agent can accept or reject them. Quote/source checks verify references mechanically, not whether the proposal is true. Successful SQL execution does not establish that the query answers the intended question.

B3 chooses reviewers during planning, before inspecting the candidate SQL. Reviewers run sequentially and do not see each other's reports, though retrieved evidence is shared. B0/B1 receive a final programmatic SQL check, but do not get an automatic review or repair stage after submission. B1 can change its SQL while interacting with tools before submitting.

### Agent environment

All methods receive the same supplied schema, relationships, and conventions. B1–B3 can request:

| Tool | Purpose |
|---|---|
| `schema` | Inspect the actual local schema and released relationships |
| `code_lookup` | Retrieve local diagnosis, procedure, laboratory, chart-item, or medication dictionary entries when present |
| `search_pubmed` | Retrieve general clinical literature through NCBI PubMed |
| `validate_sql` | Check read-only SQL and whether SQLite can resolve it |

Actual query execution is controlled by the program. PubMed uses direct HTTP, not a separate MCP server, and needs no extra credentials in this implementation. Literature cannot establish which fields exist locally or supply missing patient facts. Use general clinical search terms without patient identifiers.

Defaults: `gemini-3-flash-preview`, Vertex AI location `global`, high thinking for answer generation, low thinking for planning/review. Each method/task has caps of 16 model calls, 6 requested tools, 2 PubMed searches, 65,536 generated-plus-thinking tokens, and 8,192 output tokens per call. B1 may use its six-tool allowance within one answer stage; B2/B3 allow two tool rounds per stage. Format/truncation retries can add calls. Equal caps do not mean equal actual cost.

## Results on 40 SCARE tasks

All four methods used Gemini-3-Flash on the same balanced 40-task MIMIC-IV selection above. B0/B1 results come from run `9ef3af08bc43` (the simplified baselines); B2/B3 results come from run `702f13f0ea62`. The [aggregate result record](results/scare_40_task_summary.json) preserves these run IDs and counts.

| Metric | B0: direct, no tools | B1: single agent with tools | B2: fixed multi-agent | B3: selective multi-agent |
|---|---:|---:|---:|---:|
| Answerability classification | 27/40 | 24/40 | 33/40 | 32/40 |
| Repair of incorrect candidate SQL (round3) | 5/10 | 7/10 | 8/10 | 8/10 |
| Correct candidate SQL: final result match (round3) | 7/10 | 8/10 | 8/10 | 7/10 |
| Ambiguous recognition (recall) | 2/10 | 2/10 | 8/10 | 8/10 |
| Unanswerable recognition (recall) | 6/10 | 3/10 | 5/10 | 4/10 |
| Model calls | 54 | 105 | 317 | 339 |
| Generated + thinking tokens | 254,802 | 349,125 | 299,189 | 346,150 |
| Completed task-method outcomes | 39/40 | 38/40 | 40/40 | 39/40 |

SQL rows use complete-result comparison after rounding both predictions and references to three decimal places. The correct-SQL row uses SCARE's supplied category: two of its ten initial candidates already fail our reference comparison, so 7/10 or 8/10 should not be read as three or two harmful agent edits. Failures remain in denominators. Model-call and token totals cover dataset tasks, excluding provider preflight; tokens include thinking.

In this sample, multi-agent workflows repaired more incorrect queries and recognized more ambiguous questions, while requiring more model calls. Selecting reviewers did not improve accuracy or reduce calls relative to fixed review. These are development diagnostics from two runs, not the official SCARE score or proof that multiple reviewers alone caused the difference: the workflows also differ in planning and tool use.

## 1. Install

Use Python 3.11 or later. From a fresh checkout:

```bash
git clone --recurse-submodules https://github.com/daimm2000/ClinForma.git
cd ClinForma/SQL_multiagent
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

For an existing checkout, initialize the submodule from the repository root before continuing:

```bash
git submodule update --init --recursive
```

Optional notebook interface:

```bash
python -m pip install -r requirements-notebook.txt
python -m ipykernel install --user --name clinforma-sql --display-name "ClinForma SQL"
```

## 2. Prepare the MIMIC-IV benchmark database

Download the database archive linked by the [pinned SCARE README](https://github.com/glee4810/SCARE/tree/ee26606edb32b1a8fe3ef1603b8d1dc78e024e3b), then run from `SQL_multiagent/`:

```bash
python scripts/setup_data.py --database-archive /absolute/path/to/databases.zip
```

Alternatively, use the optional archive downloader:

```bash
python -m pip install -r requirements-data.txt
python scripts/setup_data.py --download-databases
```

Only `mimic_iv.sqlite` is installed from the archive. The required local layout is `data/databases/mimic_iv/mimic_iv.sqlite`; released metadata and conventions are already included. Verify the submodule revision and database checksum without downloading anything:

```bash
python scripts/setup_data.py
```

Do not replace this benchmark database with an arbitrary full MIMIC export: SCARE references depend on the distributed database and preprocessing.

## 3. Connect your Google Cloud project

Install the [Google Cloud CLI](https://cloud.google.com/sdk/docs/install). Use a project with billing enabled, model access, and permission to make Vertex AI requests (typically the Vertex AI User role). Configure your own project ID and Application Default Credentials:

```bash
export GOOGLE_CLOUD_PROJECT="your-project-id"
gcloud auth login
gcloud config set project "$GOOGLE_CLOUD_PROJECT"
gcloud services enable aiplatform.googleapis.com --project "$GOOGLE_CLOUD_PROJECT"
gcloud auth application-default login
gcloud auth application-default set-quota-project "$GOOGLE_CLOUD_PROJECT"
```

`gcloud auth login` alone does not configure the Python SDK's Application Default Credentials. The environment variable selects the project; it is not a credential. The runner also accepts `--project your-project-id`. Model requests use Vertex AI, so a Gemini API key alone is not the configured authentication path. See [Google's authentication guide](https://cloud.google.com/docs/authentication/provide-credentials-adc).

If you set the environment variable after starting Jupyter, restart Jupyter or assign `PROJECT` explicitly in the notebook. If the default model is unavailable in your project, use `--model MODEL_ID` or change `MODEL` in the notebook.

## 4. Preview and run

All commands below run inside `SQL_multiagent/` with the virtual environment active.

```bash
# Check code using synthetic model responses; no cloud calls.
python -m unittest discover -s tests -q

# Preview the default 40 tasks across all four methods; no model calls.
python run.py

# Run B0/B1 on the same 40 examples.
python run.py --methods b0 b1 --execute

# Run all four methods on the same 40 examples.
python run.py --methods b0 b1 b2 b3 --execute

# Smaller balanced smoke run.
python run.py --manifest manifests/mimic_iv_pilot_seed42_n8.json --limit 8 --methods b0 b1 b2 b3 --execute
```

`--execute` starts paid model calls. Before tasks begin, the runner makes one synthetic provider/schema check for a B0/B1-only run, or three checks when B2/B3 are included. `--preflight-only` runs those checks without starting dataset tasks; it still calls the model.

The default PubMed mode is `live`. Add `--pubmed off` to disable literature requests, or `--pubmed cache-only` to use only existing cached observations. B0 never requests tools, regardless of this setting. Keep the evidence mode consistent across methods you intend to compare.

Progress includes task/method starts, completions, and detailed B0/B1 call/tool events. Methods are shuffled within each task, so B1 may appear before B0. Results checkpoint after each task/method. Repeating an identical configuration reuses existing checkpoints, including recorded failures; changed code, settings, or data produce a new fingerprint.

### Notebook

Open **[SQL_multiagent.ipynb](SQL_multiagent.ipynb)** with the `ClinForma SQL` kernel and run cells in order. It uses the same scripts as the command line.

| Variable | Setting |
|---|---|
| `PROJECT` | Your Google Cloud project ID; defaults to `GOOGLE_CLOUD_PROJECT` |
| `MODEL` | Vertex AI model ID |
| `METHODS` | `["b0", "b1"]` for baselines, or all four methods |
| `MANIFEST` | Task selection JSON |
| `N_TASKS` | Default 40; cannot exceed the manifest size |
| `PUBMED` | `live`, `off`, or `cache-only` |
| `RUN_EXPERIMENTS` | Defaults to `False`; set `True` to execute |
| `RUN_DIR` | Filled automatically after execution; set it manually to evaluate an existing run |

The number of unit tests is unrelated to `N_TASKS`. Forty tasks with four methods yield 160 task-method outcomes, plus provider preflight calls.

## 5. Evaluate results

Execution prints `Run saved: /absolute/path/to/runs/RUN_ID`. Use that directory in the following commands; evaluation/reporting do not call the model:

```bash
python evaluate.py --run runs/RUN_ID
python report.py --run runs/RUN_ID
```

| Output | Contents |
|---|---|
| `runs/RUN_ID/b0/` through `b3/` | Per-task responses, tool traces, execution status, and usage |
| `scare_provenance.json` | Task selection, settings, preflight, and source/database hashes |
| `evaluation_v2/metrics.json` | Classification, SQL repair/preservation, failures, latency, and tokens |
| `evaluation_v2/details.json` | Per-task scores |
| `evaluation_v2/official_export/` | Records for use with upstream evaluation tooling |
| `lite_report.json` | Draft-to-final transitions and reviewer availability |

SQL diagnostics compare complete result-row multisets with original column order, including numeric tolerance and a separate symmetric three-decimal comparison. Classification reports precision, recall, and F1. Failures remain in denominators; reference errors and truncated results are tracked separately. These diagnostics are not the official SCARE score. The `lite_report.json` filename is retained for compatibility; for B0/B1, the recorded draft is already the submitted answer, so draft-to-final transitions do not measure a separate review benefit.

## Troubleshooting

| Symptom | What to check |
|---|---|
| Missing `correction-data` or upstream helpers | Run `git submodule update --init --recursive` from the repository root |
| Missing SQLite database | Run the database setup step above |
| `Set PROJECT` or `YOUR_GCP_PROJECT` assertion | Set `GOOGLE_CLOUD_PROJECT` before starting Jupyter, or edit notebook `PROJECT` |
| Missing/default credentials or 401 | Run `gcloud auth application-default login` |
| 403 | Check billing, enabled API, project IAM, quota-project permission, and model access |
| 404 / unavailable model | Choose a model ID available in your project and the configured `global` location |
| Requested 40 tasks but manifest has 8 | Select the 40-task manifest, rather than only changing `N_TASKS` |
| 504 or truncated model response | Inspect the saved trace and recorded failure; increasing task count does not fix provider errors |

## Code map

- `workflow.py`: B0–B3 roles, prompts, review/revision rules, and tool budgets.
- `engine/clinforma_sql.py`: Gemini client, local read-only SQL backend, and shared result helpers.
- `common.py`: SCARE adapter, task manifests, local dictionaries, and conventions.
- `pubmed_search.py`: PubMed retrieval and cache.
- `run.py`, `evaluate.py`, `report.py`: execution and post-inference analysis.
- `scripts/setup_data.py`: pinned upstream and MIMIC-IV database setup.
- `manifests/`: balanced 8- and 40-task selections.
- `knowledge/`: schema reference; runtime reads the actual local database.
- `tests/`: offline workflow and baseline checks.

## References

Lee, G., Chay, W., & Choi, E. (2026). [SCARE: A Benchmark for SQL Correction and Question Answerability Classification for Reliable EHR Question Answering](https://proceedings.mlr.press/v297/lee26b.html). PMLR, 297, 1446–1466. See the [upstream repository](https://github.com/glee4810/SCARE) for data/code terms.
