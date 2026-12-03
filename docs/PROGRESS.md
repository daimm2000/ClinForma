# ClinForma progress

Read this at the start of every session; update it at the end of every milestone.
Plans: `docs/superpowers/plans/`. Design and schedule: `docs/PROJECT_BRIEF.md`.

## Status (2026-12-03, evening)

| Milestone | State |
|---|---|
| M1 Start-up | done: repo inspected, §12 questions sent to Howie (Dec 3, 11:20) |
| M2 Scaffold | done |
| M3 Demo data | done: `scripts/build_demo_data.sh`, `data/meds/demo_all.parquet`, `vocab.parquet`, `docs/demo_vocab.md` |
| M4 Tools | done: `lookup_codes`, `run_aces`, `build_timeline`, MCP server (stdio) and `ToolClient` (mcp/local), 26 tests |
| M5 Evaluation kit | done: TaskSpec v1.0 + frozen keys (`docs/decision_point_keys.md`), `check_task` with mutation check, dev tasks `hf_readmission_30d` and `meds_dev_mortality_in_icu` (both PASS), `docs/task_authoring.md`, 67 tests |
| M6 Held-out hand-off | done: `/Users/gin/Desktop/COMSE6998/ClinForma-heldout/` (CLAUDE.md = brief §5.8 text with paths adjusted, demo_vocab.md, task_authoring.md, decision_point_keys.md); deny rules active (verified: Read refused). Waiting for Howie to open the authoring session |
| M7 Single-agent baseline | done: `llm.py` (claude CLI / Gemini / fake backends, validation retries, JSON-action tool loop, cache, per-role metering, token cap, spend ledger), `trace.py`, question desk + simulated user, `audit.py`, `RunState`, scorer, single agent, `python -m clinforma.run`; third dev task `readmission_30d_plain` (PASS). Live dev runs (single, claude-sonnet-5-5, effort low): HF correct, ICU and plain readmission runs-but-wrong; 94k-134k tokens, 5-9 calls, 36-61 s per run. Token cap set to 600k. 103 tests |
| M8 ClinForma (fixed + adaptive) | done: triage, planner, 5 specialist profiles, implementer, auditor (`agents/workflow.py`); fixed and adaptive routing, question queue, repair loop; `experiments/evaluate.py` + `config.yaml` + results table and figures (`eval/report.py`, `eval/figures.py`). All three systems finish every dev task without crashing (batches `dev`, `dev-m8b`, `dev-m8c`, `dev-m8d` in `results/eval/`). Fourth dev task `meds_dev_hyponatremia` (abnormal lab) |
| M9 Demo | done: `demo/app.py` (one screen; live with Run/Stop/Retry; `--replay` labelled REPLAY), `clinforma/live.py`, `demo/sample_inputs.json`, `scripts/preflight.py` (8/8 offline), smoke tests; the heart-failure example ran end to end live through the UI (76 s, 4 questions, 2 audit rounds), saved as `demo/replays/hf_adaptive` |
| M10 Formal run + slides material | in progress. **System frozen** (tag `system-freeze`, Dec 3) after dev-m8f (single 4/8, fixed 6/8, adaptive 6/8) and a fresh-cache check (dev-scope: 3/3 correct, 0 cached calls); preflight 9/9. Done: `docs/slides_outline.md` (15 slides, held-out numbers as placeholders), `docs/figures/architecture.png` and `day30_patients.png` (scripts in `scripts/`), `docs/demo_runbook.md`, README, case-study renderer (`python -m clinforma.eval.case_study <run_dir>`); dev candidates for the case studies chosen. Waiting for `heldout-freeze` |
| M11 After Dec 7 | not started |

## Next

M10: when `heldout-freeze` exists: 3 systems x held-out x 1 run, table + figures (`python experiments/evaluate.py --config experiments/config.yaml --name heldout --task-set heldout`), fill the `[[...]]` placeholders in `docs/slides_outline.md`, held-out case studies, tag `demo-dec7`.

## Blockers / waiting on Howie

- **Held-out set:** Howie opens a Claude Code session in `/Users/gin/Desktop/COMSE6998/ClinForma-heldout/` and types "开始"; the session stops at step 6 for his review of `review.md`, then freezes (`heldout-freeze`) when he says so. Needed by Sat Dec 5 for the Dec 6 formal run.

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
| 12-03 | **Decision-point keys frozen** (TaskSpec v1.0): 9 fixed keys + 4 parametric families (`docs/decision_point_keys.md`, generated from `spec.py`; a test keeps it in sync). Howie may still object. | Both dev tasks express every decision with them (brief §4.1, M5). |
| 12-03 | Aliases are allowed only on parametric keys; fixed keys always match exactly (validation error otherwise). | Aliases on fixed keys did nothing in `match_key` and would mislead authors. |
| 12-03 | The simulated user replies to a question about key K with `hidden_spec.fields[K].note` (one plain sentence); unknown keys get "No preference; use the usual definition." `must_ask.yaml` answers are for review tables. | One source of truth for answers; documented in `docs/task_authoring.md` before held-out authoring starts. |
| 12-03 | Mutation check compares each mutant with the **reference's own output** on the hidden patients (not with the expected rows). Row comparison is multiset-aware: duplicate rows count as a difference. | With a failing reference every mutant trivially "differed" from the expected rows (hid surviving mutants); ACES can emit duplicate rows. |
| 12-03 | HF task: dropped the same-minute transfer patient and the "transfer is not a readmission" clause; added a newborn patient (birth at the admission minute) for the age window; 2 equivalent mutants waived with reasons. ICU task: 10 patients, 3 equivalent mutants waived (each verified to leave all demo rows unchanged). | ACES emits two identical rows for same-minute transfers, so the expected rows could not be written down. |
| 12-03 | Held-out workspace CLAUDE.md: brief §5.8 text with repo paths changed to `../ClinForma/ClinForma/...`, plus one line on where the git repo is and one deadline line (freeze by Sat Dec 5). | The repo is one level deeper than the brief assumed; the formal run is on Dec 6. |
| 12-03 | Deny rules with absolute paths in `.claude/settings.local.json` of both the launch folder (`ClinForma/`, this session) and the repo: held-out workspace (Read/Edit), plus, in the launch folder, `eval/tasks/heldout/**` (Read/Edit) and `.env` (Read). | This session was launched in the parent folder, so the repo's `.claude/settings.json` (paths relative to the launch folder) does not bind it. |
| 12-03 | Added CLI `python -m clinforma.tools.aces_runner <config> [--data demo\|<parquet>]`. | Lets the authoring session run a config without reading `src/`. |
| 12-03 | Tool use is a provider-agnostic JSON-action loop in `llm.py`: each step is one stateless structured call that returns `{thought, action, args, final}`; code runs the action and appends the result to the next prompt. The same loop and the same tool functions serve every system and provider. | Brief §4.6 asks for a tool loop with a call cap in the wrapper; native CLI tool use would put the loop outside our code and differ between providers. |
| 12-03 | The claude backend appends a fixed "reply format" note to every system prompt (StructuredOutput is the only tool). | Without it the model first tries to call action names as tools (`No such tool available`), costing 1-2 extra turns per call (verified with stream-json). |
| 12-03 | Single agent: step cap 24, `test_config` at most 1 + 3 calls (same repair cap as the other systems), and `finish` is rejected until it has run `test_config` once. | Brief §4.4: it writes its own test patients and repairs its own config. In early runs it skipped self-testing. |
| 12-03 | Audit and self-test patients get subject ids 9,800,001+ (task authors use 9,0NN,NNN). The scorer's audit quality (a) runs the reference config on the system's final audit patients. | Keeps ids disjoint; brief §5.4. |
| 12-03 | Third dev task `readmission_30d_plain`: first admission per patient, day 30 exclusive, in-hospital deaths excluded, deaths after discharge are negatives; must_ask = sampling, boundary (both differ from the HF task). | Brief §5.2 (plain readmission adapted from the starter). |
| 12-03 | **Shared token cap: 600,000 tokens per run** (input incl. cache reads + output, main model only), all systems. | Single-agent dev runs used 94k-134k (median 116k); the multi-agent systems make more calls. Revisit only before `system-freeze` if fixed/adaptive dev runs hit it routinely. |
| 12-03 | The agents' key list adds one line on where exclusions go (gap vs `cohort.exclusion.<name>` vs `outcome.censoring`), consistent with `docs/decision_point_keys.md`. | A dev run keyed a gap exclusion as `cohort.exclusion.early_exit`, which the simulated user cannot match. |
| 12-03 | Bulk run traces (`results/runs/`) are gitignored; selected traces are copied for the demo replay and case studies. | They are large and regenerable. |
| 12-03 | Five specialist profiles (cardiology, critical care, lab, nephrology, pharmacy), each a prompt file with general domain notes for this data; nothing task-specific. | Brief §4.2; the cut order allows 3 if needed. |
| 12-03 | Spec ownership is code: fixed keys only by the planner; a parametric key by its owner (the specialist triage assigned, else the first proposer); the user's answers are never overwritten. | Brief §4.3 (LLMs propose, code decides). |
| 12-03 | Adaptive: triage picks specialists (selected + concept owners); proposals run in parallel (4 threads) and are applied in a fixed order. Fixed: planner + all five specialists in file order, each sees the spec so far; on a failed audit the implementer revises, all five specialists review, the implementer revises again if they found issues. | Brief §4.4. |
| 12-03 | Questions: proposals rank their own questions; code asks them round-robin by rank across proposers until the shared cap (4); the planner proposes at most 3 and each specialist at most 2. The planner must put every open fixed key it owns (triage) either in a question or in `not_asked` with a reason (validation check). | In dev runs the planner sometimes defaulted every open key without asking (0 questions on the ICU task). |
| 12-03 | Auditor: 6-10 patients asked, 4-16 accepted (schema); written from the request and spec in a thread alongside the implementer, never sees the config. Failures go to one review call that labels each config_bug / spec_ambiguity / expectation_error; an expectation is corrected at most once per patient, a repeated one goes to the key's owner. All patients rerun after every repair; at most 3 repair rounds. | Brief §4.4. |
| 12-03 | Static audit-patient events with unknown codes (a bare `GENDER`) are dropped in code; timed events with unknown codes still fail validation. | The model kept writing `GENDER` after two validation retries (~13k tokens each). |
| 12-03 | The decisions requests usually leave open and the usual defaults live in the shared ACES guide (read by the single agent, planner, implementer, auditor and reviewers); the planner prompt keeps only its procedure. The planner owns non-clinical criteria (age, in-hospital death, length of stay). | Equal domain knowledge for all three systems; an age criterion went missing from the spec in two runs. |
| 12-03 | Fourth dev task `meds_dev_hyponatremia` from MEDS-DEV (MIMIC-IV predicates inlined): request states the threshold, windows, adults and the 48-h stay; must_ask = earlier low sodium, measurement required in the outcome window, which sodium codes count. | No dev task covered labs; abnormal lab is a held-out task type (brief §5.3). |
| 12-03 | Batch runner: each run is its own process (`python -m clinforma.run --score-out`); `results/eval/<name>/scores.jsonl` makes re-runs resume; held-out progress prints counts only; table + figures from `python experiments/evaluate.py --table <dir>`. Per-task matrix only for dev tasks unless `--per-task`. | Brief §5.6; crash isolation; hard rule 2. |
| 12-03 | Demo live runs bypass cached replies by default (a fresh run index per click; replies are still written, so Retry resumes from the cache); a sidebar box turns reuse on for rehearsal; the UI shows how many calls were cached. Replays are saved with demo-data rows removed (counts kept). | Honest live demo with a quick retry (brief §8). |
| 12-03 | Results figures: correctness with Wilson 95% intervals, outcome breakdown, clarification recall/precision and tokens (median, IQR); fixed colour per system; PNG next to `table.md`. matplotlib 3.11.2 added to requirements. | M10 needs figures from one command. |
| 12-03 | **Coverage rule for all three systems** (`coverage_problems`): the planner, every specialist and the single agent (at `finish`) must give each open key and each key settled with source `default` either a question or a `not_asked` reason; "question budget" is accepted only once the agent's own allowance (capped by what the shared cap has left) is used. The shared ACES guide adds the abnormal-lab decision it lacked (an abnormal value at or before the prediction time excludes the sample). | dev-m8d: the planner claimed "question budget" for three open keys after asking one of three questions (fixed, plain readmission: wrong); lab decisions were defaulted silently (hyponatremia 0/6). Giving the single agent the same rule keeps the comparison about architecture, not prompt tuning. dev-m8e: single 2/8 -> 4/8, fixed 5/8 -> 6/8, adaptive 6/8 -> 6/8. |
| 12-03 | Source `user` only for keys the user was asked about (code check in all systems; `apply_proposal` writes any remaining claim as `default`). | dev-m8e: the planner marked two unasked keys `user`, so their questions were skipped and two of four slots went unused; the single agent did it in 5 of ~30 runs. |
| 12-03 | Specialists may propose up to 3 questions, like the planner (was 2). Code still asks round-robin by rank up to the shared cap of 4. | The allowance only matters when other proposers leave slots unused (a lab task where the planner's keys are settled). |
| 12-03 | The adaptive failure review and the fixed system's specialist review are traced (`review` events, with where code sent each verdict); the demo app shows them under each audit round; `clinforma.eval.case_study` renders a run as a case study. | Case studies and the M11 error analysis need the verdicts; the demo script narrates this routing. |
| 12-03 | Dev task `meds_dev_hyponatremia` stays as written although no system solves it (0/12 over dev-m8d/e): five label-changing decisions are open and the question cap is 4. | Changing a task to fit the system would be wrong; it is a failure case study (question budget) and a limitation to report. |
| 12-03 | The LLM response-cache key includes the system (`cache_scope`). | Fixed and adaptive send identical triage (and often planner) prompts: in dev-m8e every fixed and adaptive run replayed one from the cache, so the systems shared samples and one system's time was understated. Reruns of the same system, task and run index still resume from the cache. |
| 12-03 | **`system-freeze` tagged** (Dec 3) on the commit after dev-m8f, the cache-scope change and a fresh-cache check. From here on: no prompt or code changes that could affect the systems' behaviour before the formal held-out run; fixes to reporting, docs and the demo UI only. | Brief §7 M10; the system is frozen before the held-out set, so no held-out information can reach it. |

## Gotchas

- `meds-extract-run` fails with `MEDS_transform-stage: command not found` unless `.venv-etl/bin` is on PATH: activate the ETL venv first (`scripts/build_demo_data.sh` does).
- ACES Python API: `label` is the **count** of label-predicate events in the label window, not a boolean (e.g. MEDS-DEV anemia: 15 rows, label sum 50). The CLI casts it to bool; our `run_aces` does `label > 0`.
- MIMIC_IV_MEDS 0.5.0: all `DIAGNOSIS//ICD//…`, `PROCEDURE//ICD//…` and `DRG//…` events carry the admission's **discharge** time (4506/4506 diagnoses). A current-stay diagnosis is not available before discharge; using it at admission time leaks future data.
- The `claude` CLI alias `sonnet` resolves to `claude-sonnet-5`, not 5.5; pin full model IDs. Each CLI call also makes a small `claude-haiku-4-5` side call (included in `total_cost_usd`).
- The demo has no readmission at exactly day 30 (53 live discharges are readmitted within 30 days, all strictly before day 30), so the day-30 boundary is only testable with synthetic patients.
- The Nov 18 `starter/` scripts were not in the repo. `starter/aces_boundary_demo.py` was rewritten and re-verified Dec 3 (es-aces 0.8.2): day-30 readmission label 1 with `end_inclusive: True`, 0 with `False`; a follow-up window (`_ANY_EVENT: (1, None)` after the target) cuts 7 rows to 4. Note it also drops a positive whose record ends before day 30 + follow-up.

- Synthetic subject ids must be 9,000,001–9,999,999: MIMIC-IV ids are 10,000,000–19,999,999, so "9,000,001+" alone would allow collisions. `build_timeline` enforces the range.
- `clinforma.tools/__init__.py` must not re-export `lookup_codes`: the function would shadow the submodule and break `from clinforma.tools import lookup_codes as lc`.
- ACES 0.8.2: events at the same minute merge into one row. `start -> discharge` can resolve to a discharge at the trigger's own minute even with `start_inclusive: False`; two same-minute admissions resolving to one discharge produce two identical rows (verified with a synthetic transfer patient; contradicts the docs).
- YAML: `has: {death: (None, 0)}` (flow style) is split at the comma and ACES rejects it ("Invalid constraint format"). Use block style or quote the tuple. Tested in `tests/test_docs.py`.
- Demo death times: in-hospital deaths have `MEDS_DEATH` at the same minute as `HOSPITAL_DISCHARGE//DIED` in 11/15 and 21-23 h after it in 4/15; in-ICU deaths are recorded before the ICU discharge (12, none at the same minute); out-of-hospital deaths (16) are date-only 00:00. A `->` window with no closing event drops the sample.
- `lookup_codes "heart failure"` ranks `MEDICATION//...Furosemide-Heart Failure...` first, because codes that contain the words rank first. `--prefix DIAGNOSIS` gives the right codes. Revisit the ranking in M7 if agents stumble.
- Claude Code permission rules: paths starting with `/` resolve from the launch folder. This session was launched in `ClinForma/` (not the repo root), so the repo's `.claude/settings.json` rules point at the wrong place for it; use `//absolute/path` rules in the launch folder's `.claude/settings.local.json` (a new `.claude/` folder was picked up mid-session).
- google-genai 3.7.0 (installed source): `genai.Client(enterprise=True, project=..., location=...)`; `vertexai=` is the legacy alias. Env vars: `GOOGLE_GENAI_USE_ENTERPRISE`, `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION`. If `GOOGLE_API_KEY`/`GEMINI_API_KEY` is set in the environment, explicit project/location still take precedence. Structured output: `response_mime_type="application/json"` + `response_json_schema=<pydantic schema>`. `ThinkingConfig(thinking_level="LOW")`.
- gcloud: the Homebrew cask failed on this Mac; installed the official tarball to `~/google-cloud-sdk` (`CLOUDSDK_PYTHON=/opt/miniconda3/bin/python3.13`). The Vertex AI API keeps the service name `aiplatform.googleapis.com` (title "Agent Platform API").
- mcp 2.3.0: `mcp.Client(server)` connects in-process to an `MCPServer` (used in tests); `Client(StdioServerParameters(...))` spawns the stdio server. `CallToolResult` fields are snake_case (`structured_content`, `is_error`).

- claude CLI: `--bare` would skip CLAUDE.md, hooks and plugins, but it only accepts `ANTHROPIC_API_KEY` (no subscription login), so we use `--safe-mode` + `--tools ""` + an empty working directory outside the repo. In structured-output mode the model sees one tool, StructuredOutput, and tries to call any action names from the prompt as tools unless told not to.
- Streamlit 1.68: `st.fragment(run_every=...)` polls a background run; `AppTest` drives the app in tests (buttons by label). `use_container_width` is deprecated: use `width="stretch"`.
- Loading `experiments/evaluate.py` with importlib needs `sys.modules[name] = module` before `exec_module` (dataclasses with postponed annotations).
- The main venv has no pip: install with `uv pip install --python .venv <pkg>`, then regenerate `requirements.txt` with `uv pip freeze`.
- Cached runs replay in about 1 s, so the time columns of a dev table are meaningless for runs replayed from the cache (formal held-out runs are never cached).
- LLM day arithmetic is unreliable: a live auditor wrote a patient "born exactly 6570 days" before admission who was 6571 days old; the review correctly labelled it an expectation error.
- claude CLI token usage: `modelUsage[<model>]` holds the main model's tokens (`inputTokens` excludes cache reads/creation, which we add); a small `claude-haiku-4-5` side call per CLI call is in `total_cost_usd` but not in our token counts.

- `git stash -u` before `git pull --rebase` also moves untracked result folders away; never do it while a batch writes to `results/eval/<name>/` (it did no harm once: 9/9 rows intact). Use plain `git stash` (tracked files only) or `git pull --rebase --autostash`.
- Do not edit `src/` while a batch runs: every run is a new process that imports the current code.

## Spend (API-list-price equivalent)

| Milestone | USD | Notes |
|---|---|---|
| M1 | 0.02 | CLI smoke tests |
| M5 (Gemini setup) | <0.01 billed | 3 tiny Gemini 3.8 Flash calls (~250 tokens) |
| M7 | 1.22 (CLI, not billed) | 6 live single-agent runs on dev tasks; Gemini 2 tiny live tests (<0.01 billed) |
| M8-M9 | 6.89 (CLI, not billed) | 251 uncached calls: workflow development, dev batches, the live demo run |
| M10 (to the system freeze) | 16.16 (CLI, not billed) | dev-m8d (second half, about $4.8), dev-m8e, dev-m8f, dev-scope: 375 uncached calls after dev-m8d; all traces since M7: $24.06 |
