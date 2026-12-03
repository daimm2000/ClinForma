# ClinForma progress

Read this at the start of every session; update it at the end of every milestone.
Plans: `docs/superpowers/plans/`. Design and schedule: `docs/PROJECT_BRIEF.md`.

## Status (2026-12-03)

| Milestone | State |
|---|---|
| M1 Start-up | done: repo inspected, §12 questions sent to Howie (Dec 3, 11:20) |
| M2 Scaffold | done |
| M3 Demo data | done: `scripts/build_demo_data.sh`, `data/meds/demo_all.parquet`, `vocab.parquet`, `docs/demo_vocab.md` |
| M4 Tools | done: `lookup_codes`, `run_aces`, `build_timeline`, MCP server (stdio) and `ToolClient` (mcp/local), 26 tests |
| M5 Evaluation kit | in progress |
| M6 Held-out hand-off | not started |
| M7 Single-agent baseline | not started |
| M8 ClinForma (fixed + adaptive) | not started |
| M9 Demo | not started |
| M10 Formal run + slides material | not started |
| M11 After Dec 7 | not started |

## Next

M5: `spec.py` (keys + task-folder models), `check_task` with mutation, two dev tasks, `docs/task_authoring.md`.

## Blockers / waiting on Howie

Answers to the M1 questions (sent Dec 3):
1. LLM model for all systems (`claude-sonnet-5-5` recommended vs `claude-haiku-5-5`) and `MAX_USD` (API-equivalent; default $200). Claude plan (Pro/Max)?
2. Presentation slot (Dec 7 or Dube's) and talk length.
3. Full MIMIC-IV: existing MEDS build and its `MIMIC_IV_MEDS` version? If none, which machine builds it? Credentialed access?
4. October TA feedback.
5. `starter/` scripts were missing; rewritten from the brief (see Gotchas). Originals welcome if they exist.
6. Disk: ~3.7 GB free on this Mac. Please free 10+ GB.
7. `ClinSQL_benchmarking/data_test.ipynb` (Michelle's) stores outputs of queries on credentialed MIMIC-IV 3.1; consider clearing them before the repo is shared with graders. Not touched.

## Decisions

| Date | Decision | Reason |
|---|---|---|
| 12-03 | Repo root is the git clone `ClinForma/ClinForma`; `CLAUDE.md`, the brief and the proposal were copied in (`docs/`), originals kept. | The session was launched in the parent folder, which is not a git repo. |
| 12-03 | Held-out workspace: `/Users/gin/Desktop/COMSE6998/ClinForma-heldout/`, with its CLAUDE.md paths adjusted to `../ClinForma/ClinForma/`. | A folder inside the parent would inherit the parent's development CLAUDE.md; this location is outside this session's working directory, so reads prompt Howie. |
| 12-03 | LLM backend: the local `claude -p` CLI (Howie's Claude subscription), structured output via `--json-schema`, built-in tools off (`--tools ""`), `--safe-mode`. Optional Anthropic API backend kept behind `LLM_PROVIDER`. | Howie asked to use Sonnet/Haiku from the existing LLM quota instead of a paid API key. Verified Dec 3: ~1.5–2.5 s per short call; the CLI reports tokens and list-price cost. |
| 12-03 | The CLI cannot set temperature; all systems use the CLI default plus one fixed `--effort` level (recorded per run). | Brief §4.6 asks for one fixed temperature; this is the closest equivalent. |
| 12-03 | Orchestrator: plain-Python state machine, no LangGraph. | Brief §4.6: decide before M7. Fewer dependencies; resumable state is a pydantic object. |
| 12-03 | Demo data built with `MIMIC_IV_MEDS 0.5.0` (dataset_version `2.2:0.5.0`, MEDS-transforms 0.7.4, meds 0.4.1) before Howie's answer on full data. | The demo build takes 35 s; it is rebuilt if the full data uses another version. |
| 12-03 | Question cap 4 per run (brief default). | Brief §4.3. |
| 12-03 | Second model: Gemini 3.8 Flash (`gemini-3.8-flash`, location `global`) on GCP project `clinforma-0a4553` (billing: "Billing Account for Education"), via `google-genai` 3.7.0 with `enterprise=True` and application-default credentials. No API key exists. All three systems can run on it (`LLM_PROVIDER=gemini`); Claude via the CLI stays the default. | Howie's Dec 3 message: extra baseline/comparison on the course credit. Newest GA text Flash model listed for the project. |
| 12-03 | `MAX_USD=50` caps **billed** spend (Gemini). Metering uses conservative prices $1.50 / $7.50 per 1M input / output tokens (thinking tokens bill as output); intro list price through 2026-12-31 is $0.75 / $3.75 (third-party sources; Google's page did not show 3.8 Flash). Claude CLI calls are logged at list-price equivalent but are not billed. | Overestimating cost keeps us under the cap; Howie also sets a console spend cap. |
| 12-03 | Gemini thinking level `low` for every call (recorded per run). | Matches the fixed Claude `--effort low`; `minimal` is rejected by 3.8 Flash. |

## Gotchas

- `meds-extract-run` fails with `MEDS_transform-stage: command not found` unless `.venv-etl/bin` is on PATH: activate the ETL venv first (`scripts/build_demo_data.sh` does).
- ACES Python API: `label` is the **count** of label-predicate events in the label window, not a boolean (e.g. MEDS-DEV anemia: 15 rows, label sum 50). The CLI casts it to bool; our `run_aces` does `label > 0`.
- MIMIC_IV_MEDS 0.5.0: all `DIAGNOSIS//ICD//…`, `PROCEDURE//ICD//…` and `DRG//…` events carry the admission's **discharge** time (4506/4506 diagnoses). A current-stay diagnosis is not available before discharge; using it at admission time leaks future data.
- The `claude` CLI alias `sonnet` resolves to `claude-sonnet-5`, not 5.5; pin full model IDs. Each CLI call also makes a small `claude-haiku-4-5` side call (included in `total_cost_usd`).
- The demo has no readmission at exactly day 30 (53 live discharges are readmitted within 30 days, all strictly before day 30), so the day-30 boundary is only testable with synthetic patients.
- The Nov 18 `starter/` scripts were not in the repo. `starter/aces_boundary_demo.py` was rewritten and re-verified Dec 3 (es-aces 0.8.2): day-30 readmission label 1 with `end_inclusive: True`, 0 with `False`; a follow-up window (`_ANY_EVENT: (1, None)` after the target) cuts 7 rows to 4. Note it also drops a positive whose record ends before day 30 + follow-up.

- Synthetic subject ids must be 9,000,001–9,999,999: MIMIC-IV ids are 10,000,000–19,999,999, so "9,000,001+" alone would allow collisions. `build_timeline` enforces the range.
- `clinforma.tools/__init__.py` must not re-export `lookup_codes`: the function would shadow the submodule and break `from clinforma.tools import lookup_codes as lc`.
- google-genai 3.7.0 (installed source): `genai.Client(enterprise=True, project=..., location=...)`; `vertexai=` is the legacy alias. Env vars: `GOOGLE_GENAI_USE_ENTERPRISE`, `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION`. If `GOOGLE_API_KEY`/`GEMINI_API_KEY` is set in the environment, explicit project/location still take precedence. Structured output: `response_mime_type="application/json"` + `response_json_schema=<pydantic schema>`. `ThinkingConfig(thinking_level="LOW")`.
- gcloud: the Homebrew cask failed on this Mac; installed the official tarball to `~/google-cloud-sdk` (`CLOUDSDK_PYTHON=/opt/miniconda3/bin/python3.13`). The Vertex AI API keeps the service name `aiplatform.googleapis.com` (title "Agent Platform API").
- mcp 2.3.0: `mcp.Client(server)` connects in-process to an `MCPServer` (used in tests); `Client(StdioServerParameters(...))` spawns the stdio server. `CallToolResult` fields are snake_case (`structured_content`, `is_error`).

## Spend (API-list-price equivalent)

| Milestone | USD | Notes |
|---|---|---|
| M1 | 0.02 | CLI smoke tests |
| M5 (Gemini setup) | <0.01 billed | 3 tiny Gemini 3.8 Flash calls (~250 tokens) |
