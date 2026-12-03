# Foundation (M2–M6) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Everything the held-out authoring session needs before it can start: pinned environments, demo MEDS data and its vocabulary document, the three tools (plain functions + one MCP server), the frozen decision-point keys, `check_task` with the mutation check, two dev task folders, `docs/task_authoring.md`, and the `../ClinForma-heldout/` workspace.

**Architecture:** A `src/clinforma` package. Tools are plain functions over one demo parquet (`data/meds/demo_all.parquet`) plus a precomputed vocabulary table (`data/meds/vocab.parquet`). The MCP server and a `ToolClient` wrap the same functions. `spec.py` owns the decision-point keys and the task-folder file models; `eval/check_task.py` and `eval/mutation.py` build on the tools.

**Tech Stack:** Python 3.13, es-aces 0.8.2 (polars 1.44.2), mcp 2.3.0 (`MCPServer`), pydantic 2, PyYAML, pytest. ETL: MIMIC_IV_MEDS 0.5.0 in `.venv-etl`.

**Spec:** `docs/PROJECT_BRIEF.md` (§4.1 keys, §4.5 tools, §5.1 task folders, §5.8 workspace, §9 setup).

## Global Constraints

- `es-aces==0.8.2`, `mcp==2.3.0`, Python `<3.14`; pin exact versions in `requirements*.txt`.
- Never read full MIMIC-IV; only the public demo and synthetic timelines.
- Never read `eval/tasks/heldout/` or `../ClinForma-heldout/`.
- Synthetic subject ids start at 9,000,001.
- ACES Python API: rename `index_timestamp` → `prediction_time`; `label` is an event count, cast to bool (`> 0`), as the ACES CLI does.
- Diagnoses, ICD procedures and DRGs are timestamped at the admission's **discharge** time in MIMIC_IV_MEDS 0.5.0.
- Every tool function gets a unit test; `pytest -q` passes before each commit.

## Review Focus

1. A config whose YAML is malformed or names an undefined predicate/window: `run_aces` must return `ok=False` with ACES's message verbatim, never raise.
2. A config that runs but yields 0 rows on a synthetic timeline: comparison must report every expected row as missing, not crash on empty frames.
3. A timeline event with `time: null` (static code such as `GENDER//F`) or a code not in the vocabulary: `build_timeline` keeps the static row and lists unknown codes instead of raising.
4. `lookup_codes` queries with ICD-style input (`I50`, `428`) or mixed case: must match code text as well as descriptions.
5. Mutants that make a config invalid (e.g. a shifted duration of 0): the mutation check must count them as "invalid" and not as "survived".

---

### Task 1: Scaffold (M2)

**Files:** Create `requirements.txt`, `requirements-etl.txt`, `requirements-tab.txt`, `docs/PROGRESS.md`, `data/README.md`, `src/clinforma/__init__.py`, `tests/test_smoke.py`. (`.gitignore`, `.env.example`, `.claude/settings.json`, `pyproject.toml` already written.)

- [ ] Freeze `.venv` and `.venv-etl` with `uv pip freeze` into the two requirements files; `requirements-tab.txt` pins `meds-tab==0.4.3` (installed in M11 only).
- [ ] `uv pip install -e .` into `.venv`; `tests/test_smoke.py::test_import` asserts `import clinforma` works.
- [ ] Run `pytest -q` → 1 passed. Commit `chore: scaffold environment, settings and docs`.

### Task 2: Demo data and vocabulary (M3)

**Files:** Create `scripts/build_demo_data.sh`, `scripts/build_vocab.py`, `scripts/make_demo_vocab_doc.py`, `docs/demo_vocab.md`, `src/clinforma/paths.py`. Test `tests/test_vocab.py`.

**Interfaces — produces:**
- `clinforma.paths.demo_data_path() -> Path` (env `DEMO_DATA`, default `data/meds/demo_all.parquet`), `vocab_path() -> Path` (`data/meds/vocab.parquet`).
- `vocab.parquet` columns: `code, description, prefix, count, n_subjects, unit, n_numeric, value_min, value_p50, value_max`. One row per code **observed** in the demo data.

- [ ] `build_demo_data.sh`: runs the ETL with `.venv-etl` activated (stage runner needs PATH), concatenates the three splits into `demo_all.parquet` with only `subject_id, time, code, numeric_value, text_value, hadm_id, icustay_id`, then runs `build_vocab.py`.
- [ ] Test `test_vocab_has_core_codes`: vocab contains `MEDS_BIRTH`, `MEDS_DEATH`, `LAB//RESULT//50912//mg/dL` with `unit == "mg/dL"` and `count > 0`; every `code` is unique.
- [ ] `make_demo_vocab_doc.py` writes `docs/demo_vocab.md` with: prefixes and counts; lab codes with units (top 60 by count + named key labs); diagnosis/medication/procedure formats; timestamp conventions (diagnoses at discharge time); counts of admissions, ICU stays, deaths, 30-day readmissions.
- [ ] Commit `feat: demo MEDS data build, vocabulary table and demo_vocab.md`.

### Task 3: Tools (M4)

**Files:** Create `src/clinforma/tools/{__init__,lookup_codes,aces_runner,timelines}.py`, `src/clinforma/tools/client.py`, `src/clinforma/mcp_server.py`. Tests `tests/tools/test_lookup_codes.py`, `test_aces_runner.py`, `test_timelines.py`, `test_mcp_server.py`.

**Interfaces — produces:**
- `lookup_codes(query: str, limit: int = 20) -> list[dict]` with keys `code, description, count, n_subjects, unit, value_min, value_p50, value_max`. Tokens are AND-matched case-insensitively over `code + " " + description`; ranked by (exact-code-prefix match, count). CLI: `python -m clinforma.tools.lookup_codes "creatinine"`.
- `run_aces(config_yaml: str, dataset: str = "demo", max_rows: int = 20) -> dict` with keys `ok: bool, error: str | None, n_rows, n_positive, n_subjects, rows: list[{subject_id, prediction_time (ISO str), label (bool)}]`. `dataset` is `"demo"` or a parquet path.
- `run_aces_df(config_yaml: str, data_path: Path) -> pl.DataFrame` (`subject_id: i64, prediction_time: datetime, label: bool`), raises `AcesError(message)`.
- `build_timeline(patients: list[dict], out_path: str | None = None) -> dict` with keys `ok, path, n_patients, n_events, unknown_codes: list[str], errors: list[str]`. Input is the `timelines.yaml` `patients` shape; `expected` and `probes` are ignored.
- `timelines_to_frame(patients: list[dict]) -> pl.DataFrame` (MEDS schema), `known_codes() -> set[str]`.
- `ToolClient(backend: Literal["mcp","local"])` with `.call(name: str, args: dict) -> Any` and `.close()`; tool names `lookup_codes`, `run_aces`, `build_timeline`.

- [ ] Tests first (each listed assertion is one test):
  - `lookup_codes("creatinine")` returns `LAB//RESULT//50912//mg/dL` in the top 5; `lookup_codes("I50")` returns only codes containing `I50`; `limit` is honoured; an unknown query returns `[]`.
  - `run_aces` on the starter readmission config with the day-30 patient: label `True` with target `end_inclusive: True`, `False` with `False`.
  - `run_aces("predicates: {", ...)` → `ok is False` and `error` non-empty; a config with an undefined predicate in `label` → `ok is False` with the predicate name in `error`.
  - `run_aces` on a config matching nothing → `ok is True, n_rows == 0`.
  - `build_timeline` with a `GENDER//F` row with `time: null` keeps it with null time; an unknown code is listed in `unknown_codes` and `ok is False`.
  - MCP: an in-process client session lists exactly the three tools and `lookup_codes` returns the same top code as the plain function.
- [ ] Implement; run `pytest -q tests/tools` → all pass. Commit `feat: lookup_codes, run_aces, build_timeline tools and MCP server`.

### Task 4: Spec keys and task-folder models (M5)

**Files:** Create `src/clinforma/spec.py`. Test `tests/test_spec.py`.

**Interfaces — produces:**
- `FIXED_KEYS: tuple[str, ...]` = `cohort.trigger, cohort.sampling, timing.prediction_time, timing.input_window, timing.gap, outcome.event, outcome.window, outcome.boundary, outcome.censoring`.
- `PARAM_FAMILIES` = `cohort.inclusion.<name>, cohort.exclusion.<name>, codes.<concept>, codes.<concept>.threshold`; names match `[a-z0-9_]+`.
- `parse_key(key: str) -> tuple[str, str | None]` (family, name); `is_valid_key(key: str) -> bool`; `default_owner(key: str) -> str`.
- `match_key(asked: str, candidates: dict[str, list[str]]) -> str | None` (candidates map hidden key → aliases): exact match, else same family and normalised-name or alias match.
- Pydantic file models: `HiddenSpec{task_id, fields: dict[key, HiddenField{value, note, aliases: list[str] = []}]}`, `MustAsk = list[MustAskItem{key, answer}]`, `Timelines{patients: list[Patient{subject_id ≥ 9_000_001, probes: list[key], note, events: list[Event{time: str|None, code, value: float|None}], expected: list[ExpectedRow{prediction_time, label: bool}]}]}`.
- `TaskSpec` runtime model: `fields: dict[key, SpecField{key, value: str, status: unresolved|proposed|confirmed, source: request|user|default|agent|None, owner, rationale, decided_by}]` plus `decision_log()`.

- [ ] Tests: every fixed key is valid; `codes.heart_failure.threshold` parses to family `codes.threshold`; `cohort.inclusion.Heart Failure` is invalid; `match_key("codes.hf", {"codes.heart_failure": ["hf","chf"]}) == "codes.heart_failure"`; `match_key("codes.diabetes", {"codes.heart_failure": []}) is None`; `Timelines` rejects subject_id 100; `MustAsk` rejects an invalid key.
- [ ] Implement, test, commit `feat: TaskSpec, decision-point keys and task-folder models`.

### Task 5: check_task and mutation (M5)

**Files:** Create `src/clinforma/eval/{__init__,check_task,mutation,compare}.py`. Tests `tests/eval/test_mutation.py`, `tests/eval/test_check_task.py`.

**Interfaces — produces:**
- `compare_rows(actual: pl.DataFrame, expected: list[ExpectedRow] | pl.DataFrame) -> RowDiff{missing, extra, wrong_label, equal: bool}` keyed on (subject_id, prediction_time).
- `per_patient_mismatches(actual: pl.DataFrame, timelines: Timelines) -> dict[int, RowDiff]`.
- `mutants(config_yaml: str) -> list[Mutant{kind: flip_inclusive|shift_duration|drop_has, path: str, description, yaml}]`.
- `check_task(folder: Path, run_mutation: bool = True) -> CheckReport{ok: bool, errors, warnings, demo_rows, demo_positives, timeline_diffs, surviving_mutants, invalid_mutants}`; CLI `python -m clinforma.eval.check_task <folder>` exits 1 when `ok` is False and prints the report.

- [ ] Tests: `mutants()` on the starter config yields one flip per `*_inclusive` key, two shifts per duration, one drop per `has` entry; a mutant that fails to load is `invalid`, not surviving; `check_task` on a fixture folder with a deliberately wrong expected label reports `ok False` and names the patient.
- [ ] Implement, test, commit `feat: check_task with mutation check`.

### Task 6: Dev tasks and authoring guide (M5)

**Files:** Create `eval/tasks/dev/hf_readmission_30d/*`, `eval/tasks/dev/meds_dev_mortality_in_icu/*`, `docs/task_authoring.md`.

- [ ] Write `request.md`, `hidden_spec.yaml`, `must_ask.yaml`, `notes.md`; reference configs written from `hidden_spec.yaml` alone by a fresh subagent; timelines written from `hidden_spec.yaml` without reading the reference.
- [ ] `python -m clinforma.eval.check_task` passes on both, with no surviving mutants.
- [ ] Freeze the key list (log in PROGRESS.md). Commit `feat: two dev tasks and task_authoring.md`.

### Task 7: Held-out workspace (M6)

- [ ] Create `/Users/gin/Desktop/COMSE6998/ClinForma-heldout/` with `CLAUDE.md` (brief §5.8 text, paths adjusted to `../ClinForma/ClinForma/`), `demo_vocab.md`, `task_authoring.md`, `decision_point_keys.md`.
- [ ] Add deny rules for that folder to `.claude/settings.local.json` (repo) and the outer launch folder's `.claude/settings.local.json`.
- [ ] Tell Howie to open a session there and type "开始".
