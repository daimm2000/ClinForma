# ClinForma: project brief

Last updated 2026-12-03. Read it all in your first session. Later, read the section for the part you are working on.

This brief replaces the schedule in the Nov 18 execution plan. The design and evaluation decisions carry over from that plan and from the Oct 26 proposal (`docs/proposal.pdf`). If this brief conflicts with the proposal, the proposal wins unless Howie decides otherwise. Record any such decision in `docs/PROGRESS.md`.

## 1. The project

**Problem.** Take a request such as "predict 30-day readmission among patients with heart failure". It leaves several choices open:
- how heart failure is identified;
- which admissions count;
- whether a readmission on exactly day 30 is positive;
- what happens to patients whose record ends before day 30.

ACES can extract a cohort from MEDS data once the task is defined precisely. Writing that definition is where the errors happen. A config can run without errors and still describe the wrong task.

**System.** ClinForma turns the request into a structured task spec, then into an ACES config.
- Specialty agents (critical care, cardiology, nephrology, pharmacy, lab) propose the fields they own.
- A planner owns the timing fields.
- An implementer writes the ACES YAML.
- An auditor writes synthetic patients and their expected labels, working from the spec alone. It then runs the config on those patients and sends any failures back for repair.
- The user is asked a question only when the two possible answers would give some concrete patient different labels.

**Research question** (from the proposal). Does selectively involving the relevant specialty agents make the translation of clinical research requests into executable EHR tasks more correct and more efficient?

**Compared systems.** All three use the same model, tools, token cap and question cap, and all three can ask the user.
1. *Single agent with self-repair.* One agent writes its own tests and fixes its own config.
2. *Fixed workflow.* All specialists are consulted, in a fixed order.
3. *Adaptive graph (ClinForma).* Triage picks the relevant specialists. Each open field goes to its owner. Audit failures are routed by cause.

**Hypotheses, written before the results.**
- H1: an independent auditor lowers the runs-but-wrong rate.
- H2: both multi-agent systems have higher clarification recall than the single agent.
- H3: the adaptive graph is about as correct as the fixed workflow and uses fewer tokens.

A tie on overall correctness is a legitimate result. Report it as it is.

**Users.** Researchers preparing labelled cohorts for clinical prediction studies.

## 2. Where things stand (Dec 3)

**Done**
- The proposal.
- Verified starter scripts in `starter/`:
  - ACES running on hand-written MEDS data;
  - the day-30 boundary flip;
  - MEDS-Tab on synthetic data.
- This brief.

**Repo.** https://github.com/daimm2000/ClinForma. Inspect what is already there before adding anything, and keep existing files unless Howie says otherwise.

**Who does the work.** Howie does all of it: the system, the held-out set, the slides, the demo, the report and the downstream experiment. Plan every task as his, and don't assign work to or wait on anyone else. His time is the bottleneck, so decide reversible details yourself, log them in PROGRESS.md, and batch your questions.

**Not started:** data, tools, agents, evaluation and the demo. The presentation is four days away, so the scope rules (§6) and the schedule (§7) are strict.

## 3. Deliverables and grading

This section condenses the course deliverables document; a local copy may be in `docs/course/`. Each component's share of the project grade is in parentheses.

**Presentation (30%).** Shares a slot with the demo. Chen Wang's slot is Mon Dec 7; Parijat Dube's slot is still TBD. It has three parts, each worth 10%:
- *Problem.* Context, limits of current methods, why generative AI fits, the target users, the research question, the hypotheses and the scope.
- *Contributions.* The method, why the architecture looks the way it does, the gain over the baseline, how the parts connect, real-world use, scalability, cost and user experience.
- *Evaluation.* Metrics, baselines, uncertainty, ablations, case studies, error analysis and limitations.

**Demo (30%).** Held in the same slot as the presentation. Graders want a live, end-to-end run of the core use case; a live run scores higher than a recording.
- Explanation (15%).
- Simple, reliable, easy to start, responsive, and handles failures gracefully (15%).
- More features do not earn more credit. A backup recording is allowed if it is clearly labelled.

**GitHub repo (15%).** Due Dec 15.
- *Code (5%).* Modular, documented, with unit, integration and demo smoke tests, and error handling.
- *Results and data (5%).* Configs, model versions, prompts, scripts that regenerate the tables, and failure cases.
- *Tutorial (5%).* Tested setup and launch commands, costs, `.env.example`, sample inputs and troubleshooting.

**Report (15%).** Due Dec 15. Use the ACM or IEEE template.
- Methodology (5%): setup, data, how evaluation data was kept separate from development decisions, versions, prompts and iterations.
- Depth (4%), results (4%), structure (1%), writing (1%).

**Applies to everything**
- Stay aligned with the proposal, or the team loses the proposal credit.
- Record the October TA feedback and how each item was addressed, in `docs/ta_feedback.md`.
- Acknowledge AI tool use. The syllabus says: "Any use of AI applications must be clearly acknowledged and properly cited in the submitted work."
- Late work gets zero.

## 4. System design

### 4.1 Task spec

All agents write into one shared, typed spec (pydantic). Each field carries:
- a status: unresolved, proposed or confirmed;
- a source: request, user, default or agent;
- an owner.

Each field also has a decision-point key. The evaluation uses the same keys (`must_ask.yaml` and the simulated user). Freeze the key list in M5 and copy it into the authoring workspace (§5.8).

| Field | Decision-point key | Question it answers | Owner |
|---|---|---|---|
| Trigger | `cohort.trigger` | Which event starts a sample: hospital admission, ICU admission or discharge | planner |
| Sampling | `cohort.sampling` | Every qualifying event, or only the first per patient | planner |
| Inclusion | `cohort.inclusion.<name>` | Age, prior diagnoses, labs, medications, each with a time range relative to the trigger | relevant specialist |
| Exclusion | `cohort.exclusion.<name>` | For example, died or left within the first 24 h | relevant specialist or planner |
| Prediction time | `timing.prediction_time` | When the prediction is made | planner |
| Input window | `timing.input_window` | Which data the model may use | planner |
| Gap | `timing.gap` | Gap between input and target, and who is excluded during it | planner |
| Outcome event | `outcome.event` | Which event counts as positive | relevant specialist |
| Outcome window | `outcome.window` | What the window is anchored to, and its length | planner |
| Boundary | `outcome.boundary` | Whether the window end counts (is day 30 positive?) | planner |
| Censoring | `outcome.censoring` | What to do when a record ends before the window closes | planner |
| Code set | `codes.<concept>` | Which codes define a concept. Evidence: code descriptions and demo counts | relevant specialist |
| Threshold | `codes.<concept>.threshold` | Lab threshold, unit, and whether the cut-off is inclusive | lab or relevant specialist |
| Decision log | n/a | Each field's value, who decided it (user, default or which agent) and why | system |
| Open questions | n/a | A field, two alternatives, and a patient whose label differs between them | the agent that raised it |

### 4.2 Roles

- **Triage.** Reads the request and marks which fields it settles and which are open. In the adaptive system only, it also picks specialists and gives a one-line reason for each.
- **Planner.** Owns the cohort structure and timing fields.
- **Specialists.** One prompt template plus five profiles: critical care, cardiology, nephrology, pharmacy and lab. Each proposes values for the fields it owns, backs its code sets with `lookup_codes` evidence, and raises open questions. Adding or removing a specialist should only mean editing a profile.
- **Implementer.** Turns the confirmed spec into ACES YAML and checks that it runs on the demo data.
- **Auditor.** Works from the request and the spec, never the config.
  - Writes 6–10 synthetic patients at the decision boundaries. Each patient is tagged with the decision point it tests and has an expected outcome: one or more (prediction time, label) rows, or "excluded".
  - Code then runs the config on these patients and reports mismatches.
  - The auditor labels each mismatch as `config_bug`, `spec_ambiguity` or `expectation_error`.
- **Simulated user.** Used only in evaluation; see §5.5.

### 4.3 Design rules

1. **LLMs propose, code decides.** Routing, budgets, pass/fail and retries are deterministic code.
2. **Agents exchange structured objects through the spec.** No free-form chat between agents.
3. **The auditor commits to expected labels before it sees the config.** After every repair, rerun all audit patients so regressions show up.
4. **Ask only questions that change a label.** `ask_user` requires five things:
   - a decision-point key;
   - the question;
   - two alternatives;
   - a concrete synthetic patient;
   - that patient's label under each alternative.

   Code rejects a question if the two labels are the same. All three systems use this same tool and the same question cap (default 4).

### 4.4 Control flow

**Adaptive**
```
triage -> each open field goes to its owner (only the selected specialists + planner)
       -> questions queued (cap) -> user answers -> spec updated
       -> implementer -> run on demo data (must execute; on error, back to implementer with the ACES message)
auditor (from the spec only, can run alongside the implementer)
       -> run config on audit patients -> compare
mismatch routing:
   config_bug        -> implementer
   spec_ambiguity    -> field owner (who may ask the user)
   expectation_error -> auditor revises that expectation (once per patient)
stop when all audit patients pass, or after 3 repair rounds, or at the token cap -> return the best config so far
```

**Fixed.**
- On every task, all five specialists and the planner run in a fixed order.
- When the audit fails, the implementer revises the config and all specialists review it again.
- Same caps as the adaptive system.

**Single.**
- One agent has all the tools and the same spec schema.
- It writes its own test patients and repairs its own config.
- Same caps as the other two.

**Resumable orchestrator.** Make the orchestrator run until it needs user input or finishes. The answer comes from the demo UI or from the simulated user, and the run resumes. This keeps the UI, the evaluation and replay simple.

### 4.5 Tools

Write each tool as a plain Python function with tests. Then expose all three through one MCP server.
- **`lookup_codes(query, limit=20)`** returns code, description, count in the demo data, and units and value range for labs. It returns vocabulary and counts only, never patient rows.
- **`run_aces(config_yaml, dataset)`** where `dataset` is `"demo"` or a synthetic-timeline parquet. It returns:
  - ok, or the ACES error message verbatim;
  - the row count and number of positives;
  - up to N rows.

  Build it on `run_aces()` from `starter/aces_boundary_demo.py`.
- **`build_timeline(patients)`** writes a MEDS parquet file. It checks every code against the demo vocabulary and reports unknown codes. Its input uses the same YAML shape as `timelines.yaml` (§5.1).

The MCP server lives at `src/clinforma/mcp_server.py` (mcp 2.3.0, `MCPServer`). Agents reach tools through a `ToolClient` with two backends:
- MCP over stdio (the default);
- in-process calls (fallback, `--tools local`). If MCP gives trouble, it must not block the main line of work.

### 4.6 Implementation notes

**LLM wrapper (`src/clinforma/llm.py`)**
- Provider and model come from `.env`.
- Structured output is validated with pydantic. On failure, retry up to 2 times and include the validation error in the retry.
- Tool-use loop with a call cap.
- Token and cost metering per role.
- A per-run token cap: when it is hit, raise `BudgetExceeded` and return the best result so far.
- An on-disk cache keyed by model, messages, schema and run index.

**Orchestrator.** A plain-Python state machine over one `RunState`. The three systems are three routing policies over the same node functions. LangGraph is optional; decide before M7 and do not switch later.

**Prompts.** Versioned files in `src/clinforma/prompts/`. Each run records the model ID, temperature, prompt hashes, caps and git commit. Use one fixed temperature for all systems.

**Trace.** Log every LLM call and tool call (inputs, outputs, tokens, latency) to `results/runs/<run_id>/trace.jsonl`. Scoring, error analysis and demo replay all read the traces.

## 5. Evaluation

### 5.1 Task folders

```
eval/tasks/{dev,heldout}/<task_id>/
  request.md        # what the user types; underspecified tasks leave out 2-3 label-changing decisions
  hidden_spec.yaml  # the intended value for every decision point, each with a one-line plain-language note
  must_ask.yaml     # decision points left out of request.md, with their answers ([] if fully specified)
  reference.yaml    # reference ACES config, written from hidden_spec only
  timelines.yaml    # hidden boundary patients + expected labels, written from hidden_spec only
  notes.md          # Chia source criterion, who wrote each part, disagreements and how they were resolved
```

Example `timelines.yaml`. Codes must exist in `docs/demo_vocab.md`.
```yaml
patients:
  - subject_id: 9000001            # 9,000,001+ never collides with MIMIC ids
    probes: [outcome.boundary]
    note: readmitted exactly 30 days after the first discharge
    events:
      - {time: "2100-01-01 00:00", code: MEDS_BIRTH}
      - {time: "2170-03-01 08:00", code: "HOSPITAL_ADMISSION//EW EMER.//EMERGENCY ROOM"}
      - {time: "2170-03-04 08:00", code: "HOSPITAL_DISCHARGE//HOME"}
      - {time: "2170-04-03 08:00", code: "HOSPITAL_ADMISSION//EW EMER.//EMERGENCY ROOM"}
      - {time: "2170-04-06 08:00", code: "HOSPITAL_DISCHARGE//HOME"}
      - {time: "2170-06-01 09:00", code: "LAB//RESULT//50912//mg/dL", value: 1.0}  # record continues
    expected:                      # one row per prediction time; [] = excluded from the cohort
      - {prediction_time: "2170-03-04 08:00", label: true}
      - {prediction_time: "2170-04-06 08:00", label: false}
```

`python -m clinforma.eval.check_task <folder>` must:
1. Validate the files and the decision-point keys.
2. Check that every timeline code exists in the demo vocabulary.
3. Load `reference.yaml` in ACES.
4. Run it on the timelines and compare the result with `expected`.
5. Run it on the demo data and report rows and positives. Warn on 0 rows or a single label value.
6. Run a mutation check. Each mutant makes one change:
   - flip one `*_inclusive` flag;
   - shift one window duration by ±1 unit;
   - drop one `has` constraint.

   List every mutant that no hidden patient catches, so the author can add a patient.

Also write `docs/task_authoring.md` for the authoring session (§5.8): setup, the folder format, the decision-point keys, the lookup CLI and `check_task`.

### 5.2 Dev tasks (development only)

**MEDS-DEV's 8 tasks:** `src/MEDS_DEV/tasks/**/first_24h.yaml` in https://github.com/Medical-Event-Data-Standard/MEDS-DEV.
- 7 are abnormal-lab tasks; the eighth is `mortality/in_icu`.
- They use `???` placeholders. Load them with `TaskExtractorConfig.load(config_path, predicates_path=".../datasets/MIMIC-IV/predicates.yaml")`.
- Clone the repo into a gitignored `third_party/`.

**ACES sample configs (6):** in the `sample_configs/` folder of the ACES repo.

**Hand-made**
- Heart-failure 30-day readmission (also used as the demo script).
- Plain 30-day readmission (adapted from the starter script).

Each dev task you use needs a full task folder (request, timelines and the rest) so that it can be scored.

### 5.3 Held-out tasks

**Composition**
- 15 tasks: 5 types × 3 variants.
- 10 underspecified, each leaving out 2–3 label-changing decisions. 5 fully specified.

**Types.** Fix the final list after `docs/demo_vocab.md` exists. Proposed:
- in-hospital or ICU mortality after the first 24 h;
- 30-day readmission;
- abnormal lab in the next 24 h;
- post-discharge mortality (30 days or 1 year);
- prolonged ICU stay (≥3 days) or ICU transfer.

**Eligibility wording** comes from Chia. Use only criteria the demo data can express: age (via `MEDS_BIRTH` windows), labs, prior diagnoses and medications.

**Authoring.** Howie works alone, so no second teammate checks the reference answers as the proposal planned. The procedure below replaces that check, and the report must say so (§11).
- A separate Claude Code session writes the tasks in a separate workspace, `../ClinForma-heldout/`, following §5.8. Development sessions in this repo never open that workspace.
- The writing order keeps the two halves of each reference answer independent:
  1. For every task, write `request.md`, `hidden_spec.yaml`, `must_ask.yaml` and `notes.md`.
  2. A fresh subagent writes each `reference.yaml` from `hidden_spec.yaml` alone, before any timelines exist.
  3. The authoring session writes `timelines.yaml` and the expected labels from `hidden_spec.yaml`, without opening `reference.yaml`.
  4. `check_task` reconciles the two halves. Each disagreement is settled against `hidden_spec.yaml` and recorded in `notes.md`.
  5. Run the mutation check and add patients until no mutant survives.
  6. Howie reviews one table listing each task's decision points and their intended answers.
- In the underspecified tasks, roughly half of the hidden answers should differ from the common default. Otherwise asking the user can never pay off. Fix these choices before any system is run on the tasks.

**Freeze.** Freeze before any system is run on the held-out tasks, and before `system-freeze`.
- The authoring session copies the task folders into `eval/tasks/heldout/`, writes `eval/tasks/heldout/MANIFEST.sha256`, commits, and tags `heldout-freeze`.
- After the freeze, only fix errors in the reference answers. Log each fix and re-score all systems.

**Separation.** Development sessions do not see held-out tasks before the system freeze. `.claude/settings.json` blocks `eval/tasks/heldout/`, and `.claude/settings.local.json` blocks the authoring workspace (§9.3). Howie has seen the tasks, so he does not edit prompts with particular test tasks in mind, and every prompt change is logged.

### 5.4 Metrics

| Metric | Definition |
|---|---|
| Whole-task correctness (primary) | Correct only if both hold. (1) On the full demo data, the final config's rows (subject_id, prediction_time, label) exactly equal the reference config's rows. (2) On every hidden patient, they exactly equal the expected labels |
| Runs-but-wrong rate | The config executes but is not whole-task correct |
| Failure rate | No config was produced, or the config errors |
| Clarification recall | Share of `must_ask` decision points the system asked about |
| Clarification precision | Share of the system's questions whose key is in `must_ask` |
| Audit quality | (a) Share of the auditor's expected labels that the reference config reproduces on the auditor's own patients. (b) Repair success: wrong before the audit, right after. (c) Regressions: right before, wrong after |
| Cost | Input and output tokens, LLM calls, wall time and dollars per task; latency p50/p90 |
| Secondary | Row-level Jaccard against the reference on demo data; per-decision-point accuracy of the final spec against `hidden_spec` (for error analysis) |

### 5.5 Simulated user

The simulated user is deterministic.
- It answers each question by looking up its decision-point key in `hidden_spec.yaml` and replying in plain language.
- Anything the spec does not settle gets: "No preference; use the usual definition."
- It never volunteers other details.

Log every question → key → answer. Spot-check 20 answers by hand.

### 5.6 Runs and statistics

**For Dec 7** (run on Dec 6): 3 systems × all frozen held-out tasks × 1 run, plus the dev results.

**By Dec 14**
- 3 runs each (135 runs with 15 tasks).
- Ablations of the adaptive system, 1 run each: no clarification, and no auditor.

**Statistics**
- Accuracy with Wilson 95% intervals (about ±19–23 points at n = 15).
- Systems paired by task (exact sign test on discordant tasks).
- Cost as median and IQR.
- No strong claims.

**Budget**
- Measure tokens on 3 dev tasks first, then fix the token cap for all systems.
- Track spending against `MAX_USD` in `.env`, and stop and ask Howie before going past it.
- Rough guide: under about $200 in total, including development.

### 5.7 Downstream experiment (after Dec 7)

Pick 1–2 held-out tasks that have enough positives on full MIMIC-IV.

Howie runs the following on a machine with credentialed access, outside Claude Code and with no LLM involved:
1. Run ACES on full MIMIC-IV MEDS with the reference config and with each system's final config.
2. For each definition D, build a label directory: train and tuning labels come from D, held_out labels come from the reference.
3. Run MEDS-Tab (xgboost) on each directory.
4. Read the test AUC from `performance.log`.
5. Report cohort size, prevalence and overlap with the reference.

Templates: `starter/downstream_demo_prep.py` and `starter/downstream_demo_run.sh` (meds-tab 0.4.3).

If a MEDS build of full MIMIC-IV already exists on a machine Howie can use, use it, and build the demo data with the same ETL version. Otherwise, build the full data with the same `MIMIC_IV_MEDS` version as the demo data. Claude Code writes the scripts. Howie runs them, and only aggregate numbers come back.

### 5.8 Held-out authoring workspace

Create `../ClinForma-heldout/` as a sibling folder of the repo, outside git, once `docs/demo_vocab.md` and `docs/task_authoring.md` exist. Put into it:
- copies of those two files;
- the decision-point key list;
- a `CLAUDE.md` containing the text below.

The development session tells Howie when the workspace is ready. He opens a separate Claude Code session in that folder and types "开始" (start). That session uses the repo's Python environment to run the kit (`check_task`, `lookup_codes`, `build_timeline`).

Text of the authoring workspace's CLAUDE.md:
```
# Held-out task authoring for ClinForma

You write the held-out evaluation tasks for ClinForma. When Howie says to start, work through the steps below without waiting for further prompts, and stop after step 6 for his review. A different Claude Code session builds the system that will be evaluated on them. You never read that system's code or prompts (../ClinForma/src/), and it never reads this folder. If the kit (check_task, lookup_codes, build_timeline) fails, report the error to Howie instead of patching it.

The task folder format and the decision-point keys are in task_authoring.md. Every code must come from demo_vocab.md. Use the repo's environment (../ClinForma/.venv).

Target: 15 tasks, 5 types x 3 variants (minimum 10). Name the task folders H01 to H15.
- 10 underspecified: each leaves out 2-3 label-changing decisions, listed in must_ask.yaml.
- 5 fully specified.
Types:
- in-hospital or ICU mortality after the first 24 h
- 30-day readmission
- abnormal lab in the next 24 h
- post-discharge mortality (30 days or 1 year)
- prolonged ICU stay (3 days or more) or ICU transfer
Eligibility wording comes from the Chia corpus; record the source criterion in notes.md. Use only criteria the demo data can express.

Work in this order, which keeps the two halves of each reference answer independent:
1. For every task, write request.md, hidden_spec.yaml, must_ask.yaml and notes.md. In the underspecified tasks, about half of the hidden answers should differ from the common default.
2. Spawn a fresh subagent that writes reference.yaml for each task from hidden_spec.yaml alone. Do not read reference.yaml yourself until step 4.
3. Write timelines.yaml from hidden_spec.yaml: 4-8 boundary patients per task, each tagged with the decision point it probes, with expected labels.
4. Run check_task on every task. Settle each disagreement against hidden_spec.yaml and record it in notes.md.
5. Run the mutation check, and add patients until no mutant survives.
6. Write review.md: one table per task (decision point, intended answer, whether it is in must_ask). Howie approves it.
7. Freeze, only when Howie says so:
   - copy the task folders into ../ClinForma/eval/tasks/heldout/;
   - write MANIFEST.sha256 there;
   - commit, and tag heldout-freeze.

Reply in the language Howie writes in, and write all files in English. Never read full MIMIC-IV.
```

## 6. Scope and cut order

**Must exist by Dec 7:**
- a live demo of the core use case;
- a results table comparing the three systems on the held-out tasks.

**When time runs short, cut in this order.** Log every cut; most come back for Dec 15.
1. Optional extras: voting baseline, SCARE, a second model.
2. 1 run per system and task for Dec 7 (the report gets 3).
3. Ablations move to after Dec 7.
4. The downstream experiment moves to after Dec 7, and drops to 1 task if needed.
5. Held-out tasks: 15 → 12 → 10 at minimum.
6. Specialists: 5 → 3.

**Never cut:** the single-agent baseline, the hidden boundary patients and the live demo.

## 7. Work order

Work through the milestones below in order, in one continuous run. Don't wait for a new prompt between milestones. Howie checks in, asks questions or pauses you when he chooses, so keep `docs/PROGRESS.md` current enough that he can see where things stand at any moment.

**Hard dates**
- Evening of Sun Dec 6: the demo works and the 1-run comparison on the held-out set exists (M1–M10).
- Mon Dec 7: presentation and demo.
- Mon Dec 14: submit the report and repo (due Dec 15).

If a milestone runs long, cut scope in the order of §6 rather than letting M1–M10 slip past Dec 6.

**When to stop and wait for Howie.** Only in these cases:
- you need an answer from §12 and no remaining work can proceed without it;
- you are about to go over `MAX_USD` or do something hard to undo;
- a milestone needs the frozen held-out set and it isn't frozen yet. Remind Howie, and work on something else meanwhile.

Otherwise make the call yourself, log it under "Decisions" in PROGRESS.md, and keep going.

**After each milestone:** run the tests, commit, update PROGRESS.md (done, next, blockers, decisions, gotchas), post a one-line status, and continue. If your context gets compacted, re-read CLAUDE.md and PROGRESS.md before you continue.

**M1. Start-up.** Inspect the repo and report what is there. Ask every open question from §12 in one message. Then continue with work that doesn't depend on the answers.

**M2. Scaffold.**
- Environments and pinned requirements (§9.1).
- `.env.example`, `.gitignore` and `.claude/settings.json` (§9.3).
- `docs/PROGRESS.md` and `data/README.md`.

**M3. Demo data.** Wait for Howie's answer on full MIMIC-IV (§12, item 3), so that the demo is built with the same `MIMIC_IV_MEDS` version (§9.2). Then write `docs/demo_vocab.md` with:
- code prefixes and their counts;
- lab codes with units;
- the code formats for diagnoses and medications;
- timestamp conventions, including when diagnoses are timestamped;
- counts of admissions, ICU stays, deaths and 30-day readmissions.

**M4. Tools.** `lookup_codes`, `run_aces` and `build_timeline` with tests, and the MCP server listing all three (§4.5).

**M5. Evaluation kit.**
- TaskSpec v1 and the decision-point keys (§4.1). Freeze the keys yourself once they work on the dev tasks, and log them; Howie may still object.
- `check_task` with the mutation check, and `docs/task_authoring.md` (§5.1).
- Two dev tasks: heart-failure 30-day readmission, and MEDS-DEV in-ICU mortality.
- Done when `pytest -q` passes and `check_task` passes on both dev tasks.

**M6. Hand off the held-out set.**
- Create `../ClinForma-heldout/` (§5.8) and add its deny rules (§9.3).
- Tell Howie it is ready: he opens a second Claude Code session there and types "开始".
- Don't wait for it; go on to M7. The authoring session stops for Howie's review before it freezes the set.

**M7. Single-agent baseline.**
- The LLM wrapper, trace logging, the scorer, the simulated user and `python -m clinforma.run`.
- The single agent, end to end.
- Done when at least 3 dev tasks are scored and the cost per run is measured. Then set the shared token cap.

**M8. ClinForma.**
- Triage, planner, specialists, implementer and auditor.
- `ask_user`, fixed and adaptive routing, and the repair loop.
- `experiments/evaluate.py` with `experiments/config.yaml`, plus the script that builds the results table.
- Done when all three systems finish every dev task without crashing.

**M9. Demo.**
- The Streamlit app with a replay mode, `scripts/preflight.py` and a demo smoke test (§8).
- Done when the heart-failure example runs end to end live.

**M10. Formal run and presentation material.**
- Tag `system-freeze` and tell Howie.
- Check that `heldout-freeze` exists, then run 3 systems × all frozen held-out tasks × 1 run.
- Results table and figures, generated by one command.
- 2–3 case studies: one success, one failure, and one runs-but-wrong config that the auditor caught.
- `docs/slides_outline.md`: one block per slide, with title, content, figure and short talk notes. Also the architecture diagram.
- Remind Howie to record the backup video, rehearse twice, and run preflight 30 minutes before the slot. Tag the demo commit `demo-dec7`.

**M11. After Dec 7.**
- The 3-run evaluation, the ablations, and error analysis (failure categories with counts).
- Downstream: write the scripts; Howie runs the full-data steps (§5.7).
- The report (ACM or IEEE template) in `docs/report/`.
- A README tutorial tested on a clean clone.
- Docs: architecture, task authoring, TA feedback response, AI-use statement.
- Tests.
- Done when everything is submitted by Mon Dec 14.

## 8. Demo

**Script (about 5 minutes)**
1. Enter the request "Predict 30-day readmission among adults with heart failure."
2. Triage shows which specialists were called and which were skipped, with a reason for each.
3. The system asks two questions. Each shows a concrete patient (for example, readmitted on exactly day 30: positive or not?).
4. Show the spec, including who decided each field.
5. Show the generated config.
6. Show the audit table: one patient fails, the config is repaired, and every patient passes.
7. Show the cohort size and prevalence on the demo data.

**Reliability**
- One screen and one flow.
- Progress is shown for every step.
- API errors give a clear message and a retry.
- A replay mode plays back a saved trace, clearly labelled "replay".
- `scripts/preflight.py` checks the API key, the model, the data, ACES and MCP.
- The backup recording is labelled as a recording.

## 9. Setup, data and environment

### 9.1 Environments

**Python version:** 3.12 or 3.13. Both `meds-tab` and `MIMIC_IV_MEDS` require a version below 3.14.

**Main environment**
- `es-aces==0.8.2`. It resolved polars 1.44.2 on Dec 3. Do not move to polars 2.x without re-running the tests.
- `mcp==2.3.0`.
- pydantic, the LLM SDK, streamlit, pyyaml and pytest.

**Separate environments**
- `.venv-etl` for `MIMIC_IV_MEDS`, used once to build the data.
- `.venv-tab` for `meds-tab==0.4.3`, used for the downstream experiment.

Pin exact versions in the requirements files.

### 9.2 Demo data

**Primary route.** Build it with the same ETL that will build the full data:
```
pip install MIMIC_IV_MEDS          # record the exact version in data/README.md
meds-extract-run spec=MIMIC-IV dataset_key=demo \
  download_dest_dir=data/raw/mimiciv_demo output_dir=data/meds/mimiciv_demo
```
- This command form comes from MEDS-DEV. The README form is `meds-extract-run spec=MIMIC-IV output_dir=$MEDS_OUTPUT_DIR dataset_key=demo`.
- The demo is MIMIC-IV demo v2.2: 100 patients, open access, no credentials.

**Fallback,** if the build still fails after about 30 minutes: the prebuilt "MIMIC-IV demo data in MEDS" v0.0.1 on PhysioNet.
- It was made with the older ETL 0.0.6, so its codes may not match the MEDS-DEV predicates.
- Check and adapt.

**Scoring and git**
- For scoring, concatenate the train, tuning and held_out shards into one file. It is only 100 patients.
- `data/` stays out of git except `data/README.md`.

### 9.3 `.claude/settings.json` (create in M2)

```json
{
  "permissions": {
    "deny": [
      "Read(./.env)",
      "Read(/eval/tasks/heldout/**)",
      "Edit(/eval/tasks/heldout/**)"
    ]
  }
}
```
- Paths starting with `/` resolve from the directory where Claude Code was started. Start it at the repo root.
- Deny rules cover Claude Code's file tools and simple shell reads such as `cat` and `head`. They do not cover Python scripts that open files, so the CLAUDE.md rules still apply.
- Once `../ClinForma-heldout/` exists, add `"Read(//<absolute path>/ClinForma-heldout/**)"` and the matching `Edit(...)` rule to `.claude/settings.local.json`, which is personal and gitignored.
- Reading outside the working directory already makes Claude Code ask Howie first; he declines for that folder.
- Howie removes the held-out rules after the formal run, for error analysis.
- If full MIMIC-IV is on the same machine, also add `"Read(//absolute/path/to/full_mimic/**)"` there.

### 9.4 Secrets

- `.env` is gitignored. It holds `LLM_PROVIDER`, `LLM_MODEL`, the API key and `MAX_USD`.
- `.env.example` has the same keys with placeholder values.

## 10. Verified facts, gotchas and unknowns

### Verified by running

- **es-aces 0.8.2** (Dec 3; Python 3.13, polars 1.44.2) reproduces the `starter/aces_boundary_demo.py` results:
  - a readmission on exactly day 30 gets label 1 with target `end_inclusive: True` and 0 with `False`;
  - a follow-up window cuts the result from 8 rows to 4;
  - each run takes about 0.02 s.
- **Incomplete follow-up** is silently labelled 0 unless a window requires events after the target window.
- **ACES config errors** point to the faulty part of the config: bad predicate names, window names or times. When all labels are the same, ACES only warns. Pass these messages to agents verbatim.
- **No nested expressions.** `and()`/`or()` cannot nest inside one `expr`. Define an intermediate derived predicate instead; a derived predicate may reference another derived predicate.
- **Separate predicates file.** `TaskExtractorConfig.load(config_path, predicates_path=...)` merges a separate predicates file into the config.
- **Output columns.**
  - Python API: `subject_id`, `index_timestamp` (rename it to `prediction_time`) and `label`.
  - CLI: MEDS label columns (`subject_id`, `prediction_time`, `boolean_value`, and the rest).
- **Demographics and age.** ACES supports static `patient_demographics`. Age is expressed with a `MEDS_BIRTH` window; see the `no_children` window in MEDS-DEV `elevated_creatinine/first_24h.yaml`.
- **mcp 2.3.0**
  - Server: `from mcp.server.mcpserver import MCPServer`. Importing `mcp.server.fastmcp` raises `ModuleNotFoundError`.
  - Client: `from mcp.client.stdio import stdio_client, StdioServerParameters` and `from mcp import ClientSession`.
  - Most online tutorials still show 1.x code.
- **meds-tab 0.4.3** (Nov 18) ran on synthetic data:
  - the full pipeline: describe → tabularize-static → tabularize-time-series → model (xgboost);
  - `performance.log` reports `tuning_auc` and `test_auc`;
  - mixed label directories work.
- **MEDS-DEV MIMIC-IV code formats:**
  - `HOSPITAL_ADMISSION//…`, `HOSPITAL_DISCHARGE//…`
  - `ICU_ADMISSION//…`, `ICU_DISCHARGE//…`
  - `ED_REGISTRATION`, `ED_OUT`
  - `LAB//RESULT//50912//mg/dL`, `ICU_CHART//220645//mEq/L`
  - `MEDS_DEATH`, `MEDS_BIRTH`

### From documentation only (not run)

- **MIMIC_IV_MEDS** (PyPI latest is 0.5.0, released Nov 27). The demo build command is in §9.2. For the full data:
  - the raw download is 9.9 GiB and can take hours to a day;
  - extraction then takes about 32 minutes and peaks at 20.3 GB RAM (measured on a 20-core, 121 GB machine).
- **ACES at scale.** Table 2 of the ACES paper reports 3–6 minutes and 30–109 GB RAM per task on a MIMIC-IV shard of about 48k patients.

### Unknown: check before relying on it

- **The demo vocabulary and counts.** Also check when diagnoses are timestamped. If they carry the admission's discharge time, then using them at admission time leaks future information.
- **LangGraph:** untested.
- **meds-tab 0.6.0** was released Nov 26 and is untested. Stay on 0.4.3 unless it is re-verified.
- **MEDS-Tab runtime on full MIMIC-IV:** unknown.

## 11. Writing: report, slides and README

**Style**
- Plain, concise English with short sentences.
- Define MEDS, ACES, cohort and prediction time at first use.
- No hype words such as "revolutionary", "seamless" or "production-ready".
- No repeated summaries.
- Keep measured results separate from features that were built but not evaluated, and report n and confidence intervals.
- Talk notes: short, plain sentences. Say what a number means instead of reading it off the slide.

**Required pieces**
- An AI-use statement in the README and in the report: Claude Code helped write code, tests and documentation, and a person reviewed every change. Commits keep their co-author lines.
- `docs/ta_feedback.md`: a table of each TA comment, what we changed, and where.
- A note in the methods section on test-set separation:
  - one person built the system and also reviewed the held-out tasks, which a separate Claude Code session drafted;
  - the tasks were kept apart from development through an isolated authoring session, reference configs written by an independent subagent, the mutation check, freezing the tasks before any system was run on them, and technical read blocks;
  - present this as a deviation from the proposal's second-teammate check.

**Citations**
- The proposal's 10 references have been checked; reuse them.
- Add citations for ACES, MEDS, MEDS-Tab, the MIMIC-IV demo and full data, and MCP.

## 12. Open decisions (ask Howie in M1 if still open)

1. **LLM.** Which provider and model (one model for all systems), the API key, and the spending cap.
2. **Presentation slot.** Dec 7 or Dube's slot. Also check the talk length on the sign-up sheet.
3. **Full MIMIC-IV.** Does a MEDS build already exist that Howie can use, and which `MIMIC_IV_MEDS` version made it? Ask in M1, because the answer decides how the demo data is built. If no build exists, which machine will build it? That needs PhysioNet credentials and a large-memory machine.
4. **TA feedback.** What the TA said in October.
