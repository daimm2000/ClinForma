# SQL_multiagent · 0.7.4

SCARE clinical SQL correction with a shared B0–B3 interface. This subproject preserves the pruned **0.7.4-review-boundaries** B2/B3 workflow and adapts B0/B1 to the same backend, evidence tools, budgets, output contract and diagnostic scorer. The repository's MEDS/ACES application remains a separate system.

There is **no LoRA or training**. Agent names describe roles calling the same configured Gemini model, not separately trained models. Calls carry explicit task/state/evidence JSON; B1 is one logical agent across stages, rather than a persistent SDK chat session. Earlier experiments are not relabeled as results of this unified implementation.

## B0–B3 at a glance

| Method | Roles and review | Main calls for an answerable task, without tools/retries | Revision |
|---|---|---:|---|
| B0 | Direct single agent | 1 | No automatic execution-feedback repair |
| B1 | Single agent plans, drafts and self-reviews | 3; 4 if revised | At most once |
| B2 | Coordinator + SQL agent + fixed semantic and SQL reviewers | 4; 5 if revised | At most once |
| B3 | Coordinator + SQL agent + 0–2 selected reviewers | 2–4; one more if revised | At most once |

Ambiguous/unanswerable B1–B3 plans stop after planning, before drafting or reviewing. Tool requests and format retries add model calls. Each answerable draft/final SQL receives programmatic read-only validation and execution; successful execution does not prove semantic correctness.

### B0 · Direct agent

```mermaid
flowchart TD
    Q["Question + candidate SQL"] --> A["Single agent"]
    A --> T["Shared evidence tools"]
    T --> A
    A --> O{"Answerability"}
    O -->|answerable| E["Read-only validation + execution"]
    O -->|ambiguous / unanswerable| N["Abstain with explanation"]
    E --> F["Final result or execution error"]
```

### B1 · Single agent with self-review

```mermaid
flowchart TD
    P["Question-first plan"] --> D{"Answerable?"}
    D -->|no| N["Abstain"]
    D -->|yes| S["Draft SQL + execution feedback"]
    S --> R["Same agent: semantic + SQL self-review"]
    R --> G{"Concrete issue or execution error?"}
    G -->|no| K["Keep draft"]
    G -->|yes| V["Same agent: optional revision once"]
    V --> E["Final read-only check"]
```

### B2 · Fixed multi-agent review

```mermaid
flowchart TD
    P["Coordinator: question-first plan"] --> D{"Answerable?"}
    D -->|no| N["Abstain"]
    D -->|yes| S["SQL agent: draft + execution"]
    S --> M["Semantic reviewer"]
    S --> R["SQL reviewer"]
    M --> G["Deduplicate cited issues + execution error"]
    R --> G
    G --> V{"Actionable defect?"}
    V -->|no| K["Keep draft"]
    V -->|yes| F["SQL agent: revise once + final check"]
```

### B3 · Selective multi-agent review

```mermaid
flowchart TD
    P["Coordinator: question-first plan"] --> D{"Answerable?"}
    D -->|no| N["Abstain"]
    D -->|yes| S["SQL agent: draft + execution"]
    S --> C{"Planned reviewer selection"}
    C -->|0| G["Collect issues + execution error"]
    C -->|semantic| M["Semantic reviewer"]
    C -->|SQL| R["SQL reviewer"]
    C -->|both| B["Both reviewers"]
    M --> G
    R --> G
    B --> G
    G --> V{"Actionable defect?"}
    V -->|no| K["Keep draft"]
    V -->|yes| F["SQL agent: revise once + final check"]
```

Reviewers are invoked sequentially in code. The B2 branches show two distinct opinions, not concurrent execution: neither reviewer receives the other's report, although retrieved tool observations are shared. B3's coordinator selects reviewers during planning, before seeing candidate SQL or the draft. The SQL agent sees the original candidate; planning and review hide that original candidate to limit anchoring. Reviewers see the new draft and execution status/error, without result rows.

## Shared evidence and revision rules

Every method receives the original question, actual SQLite schema, released table relationships and database assumptions. `knowledge/` exports schema-only snapshots; the runtime adapter reads the actual local database.

| Tool | Purpose | Boundary |
|---|---|---|
| `schema` | Inspect the actual schema and released relationships | Cannot supply an absent clinical variable |
| `code_lookup` | Query local diagnosis/procedure/lab/chart/medication dictionaries | Exact labels preferred per term; substring fallback only if no exact match; keep full code strings |
| `search_pubmed` | Retrieve general clinical literature through NCBI ESearch/EFetch | Cannot establish patient identity, local codes, schema availability or the question's intended proxy |
| `validate_sql` | Read-only SQL checks / SQLite query validation | Syntax and execution feasibility do not establish meaning |

PubMed uses direct HTTP through `pubmed_search.py`; an MCP server is not required. Searches are cached locally and can be disabled or run cache-only. The agent is instructed to send general clinical concepts, never patient identifiers, into literature queries. The implementation does not use an automated patient-data redactor.

Source IDs are `question`, `schema`, `definitions`, and retrieved observations `e1`, `e2`, etc. Review issues must give an issue, a verbatim requirement quote, existing evidence IDs and a proposed action. Code checks that the quote exists in cited content; this is **not** an entailment test or a numerical credibility score. Role instructions are policies, not citable database facts. A malformed review becomes `unavailable`; a budget-skipped review is recorded separately from a successful review with no issues.

The SQL agent judges proposals against the original request and evidence, preserving supported mappings and correct clauses. Concrete issues or execution errors trigger at most one revision. Unsupported reinterpretations may be rejected. Final revision cannot retrieve new tools. There is no extra conclusion model, independent final adjudicator or final model audit in 0.7.4. The last check is deterministic SQL validation/execution.

Default per-task, per-method caps: 16 model calls, 6 agent-requested tools, 2 PubMed searches, 65,536 generated/thinking tokens, and 8,192 output tokens per call. Two tool rounds and one format retry are allowed per stage; the final revision has reserved call/token budget. Controlled validation/execution is metered separately from requested tools. Equal caps do not imply equal actual cost. SQLite execution timeout is 60 seconds; runs contain at most 100 tasks per batch.

## Setup

Python 3.11 was used for offline verification. From a new checkout:

```bash
git clone --recurse-submodules https://github.com/daimm2000/ClinForma.git
cd ClinForma
git checkout sql-multiagent-0.7.4
git submodule update --init --recursive
cd SQL_multiagent
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

SCARE is a pinned git submodule at `ee26606edb32b1a8fe3ef1603b8d1dc78e024e3b`. Its question/correction files are available through the submodule. The separately distributed SQLite databases stay local rather than being duplicated in this Git repository. Released catalogs, relationships, assumptions and schema snapshots are committed.

Use the database archive linked by the [upstream SCARE README](https://github.com/glee4810/SCARE/tree/ee26606edb32b1a8fe3ef1603b8d1dc78e024e3b), or the optional downloader:

```bash
python scripts/setup_data.py --database-archive /path/to/databases.zip
# Alternative: download the public archive referenced by upstream.
pip install -r requirements-data.txt
python scripts/setup_data.py --download-databases
# Verification only; prints revision checks, sizes and SHA-256 hashes.
python scripts/setup_data.py
```

Set up Vertex AI credentials in your own environment; no credentials or personal cloud project are committed:

```bash
gcloud auth application-default login
export GOOGLE_CLOUD_PROJECT=your-project-id
gcloud auth application-default set-quota-project "$GOOGLE_CLOUD_PROJECT"
```

Enable the necessary Vertex AI service and model access in that project. The default model is `gemini-3-flash-preview`, location `global`; deployment access and model availability depend on your account. Override with `--model` if needed.

## Run

Open **[SQL_multiagent.ipynb](SQL_multiagent.ipynb)** and confirm `PROJECT`, `METHODS`, `MANIFEST`, `N_TASKS` and `RUN_EXPERIMENTS`. The execution flag defaults to `False`; notebook outputs are cleared.

```bash
# Offline tests; no cloud or literature requests.
python -m unittest discover -s tests -q

# Preview only: no model calls or literature searches.
python run.py --manifest manifests/mimic_iv_pilot_seed42_n8.json --limit 8 --methods b0 b1 b2 b3

# Paid execution, with three synthetic provider/schema preflight calls.
python run.py --manifest manifests/mimic_iv_pilot_seed42_n8.json --limit 8 --methods b0 b1 b2 b3 --execute

# Score only after inference. Replace the path with "Run saved:" output.
python evaluate.py --run runs/RUN_ID
python report.py --run runs/RUN_ID
```

Use `--pubmed off` or `--pubmed cache-only` for other evidence modes. A preflight verifies JSON parsing and provider compatibility, not exact reproduction of a synthetic answer or clinical quality. Runs checkpoint per task/method and resume under an identical fingerprint. Changing code/settings/data produces a different fingerprint. Run artifacts, diagnostic output, literature caches, SQLite databases and credentials are ignored by Git.

### Included selections and evaluation limits

| Manifest | Purpose |
|---|---|
| `mimic_iv_pilot_seed42_n8.json` | Previously inspected exploratory pilot: 2 per category, including correct SQL to monitor harmful changes |
| `diagnostic_errors_n8.json` | Outcome-selected development set: 3 incorrect answerable SQL, 3 ambiguous, 2 unanswerable |
| `diagnostic_flow_n2.json` | Two previously observed abstention/workflow failures |

`run.py` defaults to the diagnostic error set; the notebook defaults to the balanced pilot so that correct-SQL preservation is visible too. These sets are **not held-out validation**. To evaluate a larger frozen selection, supply a manifest with dataset, source SHA-256 and task IDs, and keep each batch within 100 tasks; increasing `--limit` cannot add tasks beyond that manifest.

Gold labels/SQL/results are used only in post-inference evaluation, not agent prompts or revision feedback. `evaluate.py` compares complete result row multisets in original column order with numeric tolerance for up to 1,000 rows (larger sets use stringified row counts), and also reports a symmetric three-decimal diagnostic. Failures remain in denominators; unknown references/truncation are tracked. It exports upstream-compatible records but does not claim the official SCARE score. The gold preprocessing comes from the pinned upstream helper functions and can disagree with released conventions; a match is not universal semantic proof.

`report.py` writes `lite_report.json`, including improved/regressed/unchanged draft-to-final transitions and review availability. The filename is retained for continuity. No new B0/B1 clinical performance claim is made by this release: they have been verified offline and need fresh runs for comparable numbers.

## Files and provenance

- `workflow.py`: active B0–B3 control flow, schemas, source boundaries and budgets.
- `common.py`: SCARE adapter, pinned selections, dictionaries and local definitions.
- `engine/`: shared provider, read-only backend and scoring primitives; archived orchestration is removed.
- `pubmed_search.py`: cached direct NCBI retrieval.
- `run.py`, `evaluate.py`, `report.py`: inference / post-inference diagnostics.
- `knowledge/`, `data/databases/`: schema-only knowledge and released metadata.
- `manifests/`: explicit historical diagnostic/pilot selections, without gold answers.
- `tests/`: synthetic-model and SQLite tests, without network/model calls.
- `SOURCE_PROVENANCE.json`: original 0.7.4 source hashes and adaptation scope.
- `docs/VALIDATION.md`: release verification record and practical limits.

This work is part of the ClinForma course project. SCARE data and helpers remain attributed to [the upstream project](https://github.com/glee4810/SCARE); consult its distribution terms for reuse. The upstream submodule is not relicensed here.
