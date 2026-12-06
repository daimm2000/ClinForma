# Report outline: ClinForma (due Dec 15, submit Dec 14)

This is the plan for the final report: the configuration, the sources, a section-by-section outline with word
budgets, and an evidence map that ties every claim to a file, a result or a reference. The LaTeX source is in
`docs/report/` (`main.tex`, `refs.bib`); build it with `tectonic main.tex`. Numbers that do not exist yet are
placeholders in square brackets, as on the slides, and the "Placeholders" section says where each comes from.

Made with the academic-paper skill in outline-only mode (configuration, sources, structure). Decisions that the
skill would put to the author are made here and logged in `docs/PROGRESS.md`; the questions that only Howie can
answer are at the end.

## 1. Paper configuration

| Item | Choice | Why |
|---|---|---|
| Title | ClinForma: A Multi-Agent System for Defining and Validating EHR Research Tasks | the proposal's title (brief §3: stay aligned with the proposal) |
| Type | systems paper with a controlled evaluation (conference pattern, IMRaD-like) | the contribution is a system plus a comparison of three systems |
| Template | ACM `acmart`, `sigconf`, `nonacm` (no ACM rights block or conference line) | brief §3 allows ACM or IEEE; `acmart` builds with tectonic on this Mac |
| Citations | `ACM-Reference-Format` (numeric), BibTeX in `refs.bib` | the template's own style |
| Length | at most 8 pages of body including figures and tables, then references, then an appendix of at most 2 pages; about 5,600 words of body text | no limit is given in the course text we have; 8 pages fit the material without padding |
| Language | English only; no bilingual abstract | CLAUDE.md: report text in English |
| Audience | the course staff (instructor and TA), who grade methodology, depth, results, structure and writing (brief §3) | |
| Tone | brief §11: plain, short sentences; define MEDS, ACES, cohort and prediction time at first use; no hype words; no repeated summaries; measured results kept apart from features built but not evaluated; n and confidence intervals with every rate | |
| Required pieces | AI-use statement; the test-set separation note as a deviation from the proposal's second-teammate check; citations for ACES, MEDS, MEDS-Tab, the MIMIC-IV demo and full data, and MCP; the proposal's 10 references | brief §11 |
| Back matter | AI use; data, code and ethics; author contributions; acknowledgments (course staff) | course rules and the skill's required statements, cut to what a course report needs |

## 2. Sources

The proposal's 10 references are reused. A background agent is checking every new entry against its DOI or
publisher page; results go to `refs.bib` only once verified (the verification table is kept with the outline's
working files). Each source has a role:

| Role | Sources |
|---|---|
| Data standards and tools | MEDS (Arnrich et al.), ACES [1], MEDS-Tab [9], MEDS-DEV, the MIMIC_IV_MEDS ETL, MCP (announcement and specification) |
| Data | MIMIC-IV demo 2.2 [6], MIMIC-IV (Scientific Data) [10] and its PhysioNet version, PhysioNet (Goldberger et al.) |
| Why definitions matter | Ostropolets et al. (investigator discordance), OHDSI (cohort definitions written by hand) |
| Natural language to cohorts and queries | Criteria2Query, Criteria2Query 3.0, LLM phenotyping (Yan et al.), ClinQueryAgent [2], EHRSQL, SCARE [3] |
| Testing generated programs | distilled test suites [4], CodeT, AgentCoder, self-repair (Olausson et al.), Self-Refine |
| Clarifying questions | Aliannejadi et al., CLAM |
| Multi-agent work in medicine | MedAgents, MDAgents, knowledge-aware co-reasoning [5], debate or vote [8] |
| Task wording | Chia [7] |
| Statistics | Wilson (1927); Holm (1979) and Newcombe (1998) are named in the text and still need verified entries in `refs.bib` |
| Model and tools used | Claude Sonnet 5.5 and Claude Code (Anthropic documentation) |

Bracketed numbers are the proposal's reference numbers. Entries the agent cannot verify are dropped, not
guessed.

## 3. Structure

### Overview

The paper argues one thing: a task definition can run and still be wrong, so a system that writes one should
ask about the decisions that change labels and test the result against labels written independently. The
introduction shows the problem on one request and two patients. Related work places the system between
text-to-query tools, which do not test what they produce against intended labels, and multi-agent medical
reasoning, which does not produce executable artifacts. A short formal section defines a task, whole-task
correctness and a label-changing question, so the later sections can refer to them exactly. The system section
describes the spec, the agents, the question rule, the audit and the two baselines. The evaluation section
explains the task kit, how the held-out set was kept apart, the simulated user, the metrics and the statistics.
The results answer P and H1–H3 in order, then cost, ablations, the downstream models and the errors. The discussion
says when the adaptive graph helps and what the evaluation cannot show.

### Word budget

| Section | Words | Share | Note |
|---|---|---|---|
| Abstract | 180 | — | not counted |
| 1 Introduction | 700 | 12.5% | |
| 2 Background and related work | 750 | 13.4% | |
| 3 Problem definition | 350 | 6.3% | |
| 4 ClinForma | 1,050 | 18.8% | |
| 5 Evaluation setup | 1,050 | 18.8% | |
| 6 Results | 1,000 | 17.9% | |
| 7 Discussion and limitations | 550 | 9.8% | |
| 8 Conclusion | 150 | 2.7% | |
| **Body total** | **5,600** | 100% | |
| Back matter (AI use, data and ethics, contributions, acknowledgments) | about 250 | — | not counted |
| Appendix | at most 2 pages | — | not counted |

This shifts words from background and results towards method and setup, compared with the skill's default
split for conference papers (15/20/15/25/20/5). Methodology is the largest graded part of the report (5 of 15
points, brief §3), and its required items (setup, data, separation of the evaluation data, versions, prompts,
iterations) need room. No section exceeds 35% of the body.

### Figures and tables

| # | Content | Source | Width |
|---|---|---|---|
| Fig. 1 | Architecture: agents dark, code grey, the three repair routes | `docs/figures/architecture.png` (`scripts/make_architecture_figure.py`) | full width |
| Fig. 2 | Two patients, two reasonable answers (day-30 readmission; death at home on day 10) | `docs/figures/day30_patients.png` | one column |
| Fig. 3 | Whole-task correctness per system: the mean over tasks with a Wilson 95% interval whose n is the number of tasks (plan §6) | `results/eval/heldout-full*/confirm.json` (`secondary.accuracy`: `mean`, `low`, `high`, `n_tasks`), drawn from it | one column |
| Fig. 4 | Must-ask answers received (key-matched) with the questions under an unmatched key, clarification precision and median tokens (IQR) per system | `confirm.json` (`secondary.recall`: Wilson over the underspecified tasks, `unmatched_questions`; `secondary.tokens`: median and quartiles) and `describe.json` (`clarification`: precision), drawn from them | one column |

Figures 3 and 4 enter the report when their PDFs are saved in `docs/figures/` as `fig_correctness.pdf` and `fig_questions_cost.pdf` (`\resultfig` in `main.tex` checks `docs/figures/` and `docs/report/figures/`; until then a violet placeholder box prints). The batch folder's `fig_correctness.*` and `fig_questions_cost.*` (`eval/figures.py`, from `summary.json`) are the operational view, with intervals over runs, which plan §6 does not use: they are not copied into the report.
| Table 1 | The three systems: who proposes, who asks, how the config is tested, what happens after a failed audit, stop rules | `docs/architecture.md` | one column |
| Table 2 | Main results: correct (95% CI), runs but wrong, failed, must-ask answers received (key-matched), precision, questions, repaired, regressed, tokens, $ | `results/eval/heldout-full*/confirm.json` (`secondary.accuracy`, `secondary.recall`, `secondary.tokens`) and `describe.json` (`clarification`, `gate`, `cost`); `table.md` is the operational view and is not the source | full width |
| Table 3 | Downstream: rows, positives, prevalence, overlap with the reference, tuning and test AUC per definition | `results/downstream/<id>/downstream.md` | one column |
| Table 4 | Failure categories with counts | the error analysis (M11) | one column |
| Table A1 | Development iterations: batch, change, effect on dev correctness | `results/eval/dev*/table.md`, Decisions in `docs/PROGRESS.md` | appendix |
| Table A2 | Decision-point keys | `docs/decision_point_keys.md` | appendix |

Decision: `eval/figures.py` also writes PDF copies of the figures, so the report gets vector graphics. This is a
reporting change only; the frozen systems are not touched.

## 4. Detailed outline

### Abstract (about 180 words)

One sentence each: the problem (a request leaves label-changing decisions open, and a config can run but encode
the wrong task); the approach (owned spec fields, questions that must carry a patient whose label differs, an
auditor that writes expected labels before it sees the config, code that decides routing and pass/fail); the
evaluation ([N] held-out tasks built from Chia criteria on the MIMIC-IV demo in MEDS, hidden boundary patients, a
simulated user, three systems under one budget; the systems see only the demo, and every run is scored on full
MIMIC-IV and the hidden patients); the results ([k/N] correct for each system with intervals; must-ask answers
received (key-matched); tokens); what follows (the auditor's effect, the limits of a small task set).

### 1. Introduction (about 700 words)

**Purpose:** state the problem on a concrete example, the research question and the contributions.

- 1.1 The task-definition problem
  - A prediction task fixes the cohort (the patients and time points that get a label), the prediction time
    (the moment a prediction is made, which bounds the data a model may use), the inputs and the outcome. Define
    both terms here.
  - The heart-failure request and the decisions it leaves open: how heart failure is identified, which
    admissions count, whether day 30 is positive, what happens when a record ends early.
  - Fig. 2: patient A (readmitted on day 30) and patient B (dies at home on day 10) get different labels under
    two reasonable definitions.
  - Different teams implementing the same study produce different cohorts [Ostropolets et al.].
- 1.2 Why current tools leave a gap
  - MEDS (define: a standard format for patient event data) and ACES (define: a YAML language that turns
    MEDS data into labelled samples) make a definition executable, but someone still writes the config.
  - A config can run without errors and still encode the wrong task. The demo data has no readmission at
    exactly day 30, so running the config on real records does not even exercise that boundary.
  - LLMs can draft configs, but they choose silently when a request is ambiguous.
- 1.3 Approach and research question
  - Three ideas: a shared spec whose fields have owners; questions only about decisions that change a label,
    each carrying a concrete patient; an auditor that commits to expected labels before it sees the config.
    Language models propose; code decides.
  - RQ (from the proposal) and the four claims of the analysis plan (P, the primary claim, and H1–H3), fixed
    before any held-out run.
- 1.4 Contributions (bullets; say which parts were measured)
  - The system, with the question rule and the audit enforced in code.
  - An evaluation kit: task folders with reference configs, hidden boundary patients, a mutation check, a
    deterministic simulated user, and a held-out set written in isolation and frozen before any system ran.
  - A comparison of three systems with the same model, tools, token cap and question cap on [N] held-out tasks.
  - Open code: MCP tools, a live demo, and scripts that score every run on full MIMIC-IV and run a downstream
    experiment there.

**Sources:** Ostropolets; Xu (ACES); Arnrich (MEDS); proposal text.
**Transition:** the gap claim needs support: what do existing tools do, and where do they stop?

### 2. Background and related work (about 750 words)

**Purpose:** define the tools the system builds on and place it against four lines of work.

- 2.1 Event data and task definitions
  - MEDS; ACES configs (predicates, trigger, windows with inclusive bounds, `has` constraints, label window);
    MEDS-DEV's task configs (our development tasks); MEDS-Tab baselines; MIMIC-IV and its demo.
  - Current practice: cohort definitions written by hand in tools such as OHDSI ATLAS.
- 2.2 From natural language to cohorts and queries
  - Criteria2Query and its LLM version; LLM-written phenotyping algorithms; ClinQueryAgent; EHRSQL and SCARE
    (answerability, ambiguity, correction).
  - What they leave out: they produce a query or definition, but they do not show which open decisions change
    labels, and they do not test the result against labels written independently.
- 2.3 Testing generated programs
  - Distilled test suites: semantic evaluation needs data that tells near-miss programs apart. This motivates
    our hidden boundary patients and the mutation check.
  - CodeT and AgentCoder generate tests, AgentCoder with a separate test-writing agent: the closest analogue of
    our independent auditor.
  - Self-repair and Self-Refine: limits of a model checking its own output. This motivates the single-agent
    baseline.
- 2.4 Asking clarifying questions
  - Clarifying questions in search; selective clarification (ask only when the ambiguity matters). Our rule
    makes "matters" concrete: a patient whose label differs.
- 2.5 Multiple agents in medicine
  - MedAgents and multidisciplinary co-reasoning (agents as specialties); MDAgents (team size adapted to case
    complexity, the closest analogue of our triage); debate or vote (much of the gain from debate comes from
    voting). We avoid free-form debate: agents exchange typed proposals and code decides.
- Closing paragraph: we know of no system that combines owned decision points, questions limited to
  label-changing decisions and an auditor that commits before seeing the config, evaluated on whole-task
  correctness with hidden boundary patients. Say "we know of none", not "there is none".

**Sources:** [1], [2], [3], [4], [5], [8], [9], MEDS, MEDS-DEV, OHDSI, Criteria2Query (both), Yan, EHRSQL, CodeT,
AgentCoder, Olausson, Self-Refine, Aliannejadi, CLAM, MedAgents, MDAgents.
**Transition:** to compare systems fairly, define precisely what a correct answer is.

### 3. Problem definition (about 350 words)

**Purpose:** fix the terms the method and the metrics use.

- A MEDS dataset is a set of events (subject, time, code, value). An ACES config `c` maps a dataset `D` to rows
  `R(c, D)` of (subject, prediction time, label).
- A request `r` has a hidden spec `h` that assigns a value to each decision point. Decision points are named by
  keys: 9 fixed keys (trigger, sampling, prediction time, input window, gap, outcome event, outcome window,
  boundary, censoring) and 4 families (`cohort.inclusion.<name>`, `cohort.exclusion.<name>`, `codes.<concept>`,
  `codes.<concept>.threshold`). Table A2 lists them.
- `must_ask(r)`: the decision points the request leaves open whose answer changes some label.
- Whole-task correctness: `R(c, D_full)` equals `R(c_ref, D_full)` as multisets on full MIMIC-IV, strictly (one
  differing row makes a run wrong), and on every hidden patient `p` the rows equal the expected rows. Both, not
  either. The systems see only `D_demo`; a config that does not run on `D_full` or on the hidden patients is not
  correct.
- A label-changing question is (key, two alternatives, a concrete patient, the patient's outcome under each). It
  is valid only if the two outcomes differ and every code in the patient exists in the data's vocabulary. Code
  checks the stated outcomes; it does not execute the patient under both alternatives (a limitation, §7).
- The budget shared by every system: one model, the same tools, 600,000 tokens, 4 questions, 3 repair rounds.

**Sources:** none needed beyond §2; this section is our own definition.
**Transition:** with these terms, the system can be described as rules over the spec.

### 4. ClinForma (about 1,050 words)

**Purpose:** describe the system precisely enough to reproduce, and the two baselines.

- 4.1 Overview (Fig. 1)
  - Pipeline: triage → planner and specialists propose spec fields → questions → implementer writes the
    config, which must run on the demo data → auditor's patients run → routed repair → accept or stop.
  - The principle: language models propose; code decides routing, budgets, ownership, which questions reach the
    user, pass/fail and retries. A `RunState` is checkpointed after each step, so a run resumes after a
    question or a crash.
- 4.2 The shared spec
  - Each field: value, status, source (request, user, default, agent), owner, who decided it and why.
  - Ownership in code: fixed keys belong to the planner; a family key to the specialist triage assigned its
    concept to, else its first proposer. The user's answers are never overwritten, and only they carry source
    `user`.
- 4.3 Agents
  - Triage; planner (cohort structure, timing, non-clinical criteria); five specialists, each a profile file
    (cardiology, critical care, lab, nephrology, pharmacy) using `lookup_codes` evidence in a tool loop of at
    most 6 steps; implementer (up to 3 attempts to produce a config that runs); auditor (6–10 patients from the
    request and spec only, written in a thread alongside the implementer).
  - All agents share one guide to ACES and the data, including the decisions requests usually leave open and
    their usual defaults, so the three systems start from the same domain knowledge.
- 4.4 Questions that carry a patient
  - The question desk: the validity rule of §3, no repeated key, a shared cap of 4. A rejected question does
    not count against the cap; the reason goes back to the agent.
  - Proposers rank their questions; code asks them round-robin by rank.
  - Coverage rule: every open key and every key settled by a usual definition needs a question or a written
    reason for not asking; "out of questions" is accepted only after the agent's own allowance is used. The
    same rule binds the single agent.
- 4.5 Audit and routed repair
  - The auditor's patients become a MEDS file; ACES runs the config on it; a patient passes only if its rows
    equal the expected rows.
  - Failure review labels each failing patient `config_bug`, `spec_ambiguity` or `expectation_error`. Code
    routes them: to the implementer, to the field's owner (who may ask the user), or to the auditor (one
    correction per patient). r4 (Dec 6, post hoc): after the audit the spec changes only on a user's answer;
    without one, code puts the spec back and the patient takes the config's rows.
  - All patients rerun after every repair, so regressions show. Stop when all pass, after 3 repair rounds or at
    the token cap; return the best config so far.
- 4.6 Tools and the model layer
  - Three tools (`lookup_codes`, `run_aces`, `build_timeline`) as plain functions, served by one MCP server
    over stdio; agents call them through a client with an in-process fallback. The formal runs use MCP.
  - The model layer: structured output validated with pydantic (two retries with the error); a
    provider-independent tool loop (each step one structured call: thought, action, arguments); per-role token
    metering, the token cap; a response cache keyed by model, prompt, schema, run index and system.
- 4.7 Baselines (Table 1)
  - Single agent with self-repair: one tool loop (at most 24 steps) with every tool; it must run its own test
    patients before it may finish; same question tool, coverage rule and caps.
  - Fixed workflow: planner and all five specialists in a fixed order, each seeing the spec so far; after a
    failed audit the implementer revises, every specialist reviews the config, and the implementer revises
    again if they found issues.

**Sources:** [1] (ACES semantics), MCP; code paths in the evidence map.
**Transition:** the design makes four claims (P and H1–H3); the evaluation must test them without leaking the
test tasks into development.

### 5. Evaluation setup (about 1,050 words)

**Purpose:** everything needed to judge the methodology: data, tasks, separation, user, metrics, protocol,
iterations, the downstream design.

- 5.1 Data
  - MIMIC-IV demo 2.2 converted to MEDS with MIMIC_IV_MEDS 0.5.0 (MEDS-transforms 0.7.4, meds 0.4.1): 100
    patients, 275 admissions, 140 ICU stays, 1,025,796 events with 10,286 distinct codes (11,292 in the code
    metadata).
  - Two properties of the data that shaped the tasks: diagnosis codes carry the discharge time, so a
    current-stay diagnosis is not known at admission; and no readmission falls on exactly day 30.
  - The systems see only the demo's 100 patients and codes. Every run is scored on full MIMIC-IV 3.1 in MEDS,
    built with the same ETL version (MIMIC_IV_MEDS 0.5.0), which the downstream experiment also uses; both run
    as jobs on a cluster that Claude Code submits, reading only their status files and aggregate outputs, so no
    patient-level data or row-level output reaches a language model; only aggregates leave the cluster.
  - Of the demo's 11,292 codes, 96 do not occur in the full data: the unit of fluid-output events and of infusion
    amounts is `ml` in the demo and `mL` in the full data; two language values and one transfer code differ.
- 5.2 Tasks and the task kit
  - A task folder: request, hidden spec, must-ask list, reference config, hidden patients with expected rows,
    notes.
  - Development tasks (4): heart-failure readmission, plain readmission, in-ICU mortality and hyponatremia (the
    last two from MEDS-DEV).
  - Held-out tasks ([N]): [types × variants]; [U] underspecified (2–3 decisions left out each) and [F] fully
    specified; eligibility wording from Chia; about half of the hidden answers differ from the usual default
    ([share]).
  - `check_task`: file and key validation, codes in the vocabulary, reference against expected rows, demo rows,
    and a mutation check (flip an inclusive flag, shift a window by one unit, drop a `has` constraint); every
    surviving mutant gets a new patient or a written waiver ([m] mutants, [w] waived).
- 5.3 Keeping the test set separate (required; a deviation from the proposal)
  - The proposal planned a second teammate to check every reference answer. One person did all the work, so
    the procedure below replaced that check.
  - A separate Claude Code session wrote the held-out tasks in a workspace outside the repository. A fresh
    subagent wrote each reference config from the hidden spec alone, before any patients existed; the session
    then wrote the patients and expected rows without opening the reference; `check_task` reconciled the two
    halves, and each disagreement was settled against the hidden spec and logged. The mutation check ran until
    no mutant survived without a reason. Howie reviewed one table of every task's decision points.
  - Order: the system was frozen first (tag `system-freeze`, Dec 3), then the tasks (tag `heldout-freeze`,
    [date], with a SHA-256 manifest), then the formal run. No system ran on a held-out task before both
    freezes. Development sessions were blocked from reading the tasks by permission rules, and the batch
    runner prints only aggregate scores.
  - What this does not remove: the same person built the system and reviewed the tasks, and the same model
    family that drafted the tasks runs the systems. Point to §7.
- 5.4 Simulated user
  - Deterministic: answers a question about key k with the hidden spec's plain-language note for k; anything
    else gets "No preference; use the usual definition." It never volunteers details. Every question, key and
    answer is logged; 20 answers were checked by hand ([result]).
- 5.5 Metrics
  - Primary: whole-task correctness on full MIMIC-IV and the hidden patients (§3). The cluster script runs the
    reference and every distinct final config on every shard and writes aggregates only (equal rows or not; rows,
    rows only one side has, label changes; two overlap indices; a count from 1 to 9 as "1-9"). The demo result
    is a development preview, set beside the full-data result in one table and never reported as a result.
  - Also runs-but-wrong rate, failure rate (no config, or one that does not run on the full data or the hidden
    patients, or a system failure), must-ask answers received (key-matched) with the questions under an
    unmatched key, precision (descriptive), audit agreement (share of the auditor's expected rows that the
    reference reproduces on the auditor's own patients), repaired and regressed configs, tokens (input including
    cache reads, plus output), calls, wall time and list-price dollars; for runs that run but are wrong, the
    overlap with the reference on the full data (Jaccard of rows and of keys, label agreement, banded counts).
- 5.6 Protocol and statistics
  - Model: `claude-sonnet-5-5` through the Claude Code CLI for all three systems, effort `low`; the CLI cannot
    set a temperature, so one fixed effort level stands in for one fixed temperature. Each run records the
    model, prompt hashes, caps and commit.
  - Runs: 1 per system and task (Dec 6, for the presentation) and 3 per system and task (by Dec 13, for this
    report), without reusing cached replies.
  - Statistics (analysis plan §5, §6): each claim by an exact two-sided sign-flip test over tasks, testable
    only with k of at least 6 non-zero tasks, Holm over the testable claims at .05; accuracy as the mean over
    tasks with a Wilson 95% interval whose n is the number of tasks; a difference in correctness with an
    interval centred on it from Newcombe's paired interval on the majority outcomes, and its split; recall
    differences with a t interval; the token ratio (geometric means) with a t interval; medians and IQR for
    cost. Not used: intervals or tests over runs, a bootstrap over tasks.
  - Ablations of the adaptive system: no answers (the simulated user answers every question "no preference";
    one run per task, paired with the formal adaptive run through the response cache; replaces the planned
    question cap of 0, which does not run, see PROGRESS Decisions); no auditor (the config as it stood before the
    audit, scored from the same runs).
  - Optional second model (Gemini 3.8 Flash): reported only if it was run; otherwise listed as not done.
- 5.7 Development process and iterations
  - Six development batches (`dev` to `dev-m8f`: 3 dev tasks in the first three, 4 once the hyponatremia task
    was added; 9–24 runs each) and a fresh-cache check (`dev-scope`); each change, its reason and its effect on
    dev correctness is in Table A1. The largest: a coverage rule for all three systems after the planner
    claimed "no questions left" with slots unused (dev: single 2/8 → 4/8, fixed 5/8 → 6/8, adaptive 6/8 →
    6/8).
  - Prompts are versioned files; their hashes are recorded per run. The system was frozen after the last
    batch; later changes touched only reporting, documentation, the demo UI and tests.
  - One dev task (hyponatremia) stayed unsolved in every batch that included it (`dev-m8d` to `dev-m8f`, 0/18):
    its runs spent questions on decisions whose usual default matched the task (window boundary, sampling), and
    no run asked about all three must-ask decisions (at most two of the three). It was not edited to fit the
    system.
- 5.8 Downstream experiment
  - For [1–2] held-out tasks, a person ran ACES on full MIMIC-IV (MEDS, same ETL version) with the reference and
    each system's final config; train and tuning labels from each definition, held-out labels always from the
    reference; MEDS-Tab XGBoost with a 10-trial sweep; cohort size, prevalence, overlap with the reference and
    test AUC reported. Only aggregate numbers left that machine; no count below 10 is reported.

**Sources:** [6], [7], [9], [10], MIMIC_IV_MEDS, MEDS-DEV, Wilson, Claude documentation; repo evidence below.
**Transition:** the results follow the hypotheses in order.

### 6. Results (about 1,000 words)

**Purpose:** answer P and H1–H3 with numbers, intervals and n; then cost, ablations, the downstream models and
the errors. Only held-out numbers count as results; dev numbers appear only in §5.7 and Table A1.

- 6.1 Whole-task correctness (Table 2, Fig. 3)
  - Accuracy per system with its interval and the number of tasks; runs-but-wrong and failure rates; P with
    its interval, split, sign-flip test and verdict after Holm; the other two differences in mean correctness
    with their intervals and splits (descriptive); agreement across the 3 runs (tasks solved in 3/3, 2/3, 1/3,
    0/3 runs).
  - H3, correctness part: adaptive minus fixed with its interval, and the non-inferiority check.
- 6.2 Clarification (H2; Fig. 4)
  - Must-ask answers received (key-matched) per system, with the questions under an unmatched key beside it;
    precision (descriptive); questions per run; rejected questions per system (how often the desk refused a
    question, and why). H2: fixed and adaptive each against the single agent, per task.
- 6.3 The auditor (H1)
  - Fixed and adaptive runs: correct before the audit [k/2N], after it [k/2N]; repaired [x/y]; regressed
    [x/y]; audit agreement [%]. Runs-but-wrong for the single agent (self-tests) next to fixed and adaptive.
    This doubles as the no-auditor ablation. H1 verdict.
- 6.4 Cost (Fig. 4)
  - Median tokens (IQR), calls, p50/p90 seconds and list-price dollars per task; H3, token part. Dollars are
    list-price equivalents reported by the CLI; the subscription was not billed per call.
- 6.5 Ablation: no answers
  - Adaptive with every answer replaced by "no preference" against the paired adaptive runs: correctness on
    underspecified vs fully specified tasks.
- 6.6 Downstream (Table 3)
  - Per definition: rows, positives, prevalence, Jaccard and label agreement with the reference, tuning and test
    AUC. If the full-data run did not happen, say so here in one sentence and keep the protocol in §5.8.
- 6.7 Error analysis and cases (Table 4)
  - Every wrong held-out run gets one category from `clinforma.eval.errors`: failed; an open decision not asked
    about; asked but not applied; a settled decision implemented wrong; wrong only beyond the hidden patients
    (the rows differ on the full data while every hidden patient passes). The failing
    hidden patients' `probes` tags name the decision points; counts per system and per decision point.
  - Two or three short cases from `clinforma.eval.case_study`: a success, a failure, and a runs-but-wrong config
    the auditor caught.

**Sources:** `results/eval/heldout*/`, `results/downstream/`; Wilson.
**Transition:** the numbers raise two questions: when does the adaptive graph help, and how far do these
results generalize?

### 7. Discussion and limitations (about 550 words)

**Purpose:** interpret the results, give the conditions under which the adaptive graph helps, and state the
limits plainly.

- 7.1 When the adaptive graph helps: by task type and by underspecified vs fully specified tasks; what triage
  chose; where cost and correctness traded off. (The proposal promised this analysis.)
- 7.2 The question budget: an agent cannot tell which open decisions the user would answer differently from
  the usual default, so with more open decisions than questions it must guess which to ask about (the
  hyponatremia dev task: questions spent on decisions whose default was right). A cap tied to the number of open
  decisions, or one question that settles several decisions with one patient, are untested remedies.
- 7.3 Use, cost and scale: dollars and minutes per task; adding a specialist means adding a profile file
  (built, not evaluated); another MEDS dataset needs its own vocabulary and data guide (not tested).
- 7.4 Limitations
  - [N] held-out tasks: wide intervals, so only large differences show.
  - The simulated user answers exactly what the spec says; real users may be inconsistent or unsure.
  - One model and one effort level; no temperature control through the CLI.
  - Prompts were tuned on 4 dev tasks; tuning effort was not measured per system.
  - One person built the system and reviewed the tasks; the same model family drafted the tasks.
  - The systems saw only the demo's 100 patients and codes; the demo is MIMIC-IV 2.2 and the full data 3.1, one
    ETL version; 96 of the demo's codes do not occur in the full data (mostly `ml` in the demo, `mL` in the full
    data), so a config that uses one as the demo writes it selects nothing there.
  - Equality on the full data is strict: one differing row makes a run wrong; the overlap table shows how far
    the wrong runs are. The hidden patients test only the boundaries the author thought of.
  - The question rule checks stated outcomes, not executed ones.
  - ACES merges same-minute events, which limited the patients we could write.

**Sources:** [8] (voting vs debate) for the cost discussion if relevant; MDAgents.
**Transition:** close with what was shown and what comes next.

### 8. Conclusion (about 150 words)

What was built, the answers to P and H1–H3 in one sentence each with their numbers, and two next steps (real users;
more tasks and a second model).

### Back matter

- **AI use (required).** Claude Code helped write the code, tests and documentation, and a person reviewed every
  change; commits made with its help keep their co-author lines. A separate Claude Code session drafted the
  held-out tasks (§5.3). The agents inside ClinForma call a pretrained model (Claude Sonnet 5.5); no model was
  fine-tuned. Claude Code also helped draft this report, which a person reviewed.
- **Data, code and ethics.** The MIMIC-IV demo is public; full MIMIC-IV was used under PhysioNet's credentialed
  access, on a cluster, to score every run and for the downstream experiment; Claude Code submitted those jobs
  and read only their status files and aggregate outputs, so no patient-level data or row-level output reached a
  language model; only aggregate numbers are reported (a count from 1 to 9 only as "1-9"). Howie confirms this
  statement before submission. Code, configs, prompts, task folders and aggregate results: the GitHub repository.
- **Author contributions.** [Howie decides the author line and this statement; see the questions below.]
- **Acknowledgments.** Course staff. No TA feedback on the proposal was received (`docs/ta_feedback.md`).

### Appendix (at most 2 pages)

- A1. Development iterations (Table A1).
- A2. Decision-point keys (Table A2).
- A3. Versions and settings: es-aces 0.8.2, mcp 2.3.0, meds 0.4.1, MIMIC_IV_MEDS 0.5.0, meds-tab 0.4.3, Python
  version, model ID, effort, caps; prompt files and their hashes.
- A4. One task folder in full (the heart-failure dev task), shortened.

## 5. Evidence map

Status: **ready** (exists now), **Dec 6** (formal 1-run results), **Dec 13** (3 runs, ablations, error
analysis), **Howie** (needs his full-data run or an answer), **verify** (reference being checked). Type:
measured (M), built but not evaluated (B), or cited (C).

| # | Claim | Section | Evidence | Type | Status |
|---|---|---|---|---|---|
| E1 | The heart-failure request leaves several label-changing decisions open | 1.1 | `eval/tasks/dev/hf_readmission_30d/` (`request.md`, `must_ask.yaml`, `hidden_spec.yaml`); slide `decisions` | M | ready |
| E2 | The day-30 boundary and early record end change labels | 1.1, Fig. 2 | `starter/aces_boundary_demo.py` (es-aces 0.8.2: label 1 with `end_inclusive: True`, 0 with `False`; a follow-up window cuts 7 rows to 4); `docs/figures/day30_patients.png` | M | ready |
| E3 | Teams implementing the same study get different cohorts | 1.1 | Ostropolets et al. | C | verify |
| E4 | The demo has no readmission on exactly day 30 (53 discharges alive are readmitted within 30 days, all before day 30) | 1.2, 5.1 | Gotchas in `docs/PROGRESS.md`; rerun the count with a short script on the demo before citing | M | ready (recheck) |
| E5 | Diagnosis codes carry the discharge time (4,506/4,506) | 5.1 | Gotchas in `docs/PROGRESS.md`; `docs/demo_vocab.md` | M | ready |
| E6 | Demo size: 100 patients, 275 admissions, 140 ICU stays, 1,025,796 events with 10,286 distinct codes, of the 11,292 in the code metadata; 96 of the 11,292 do not occur in the full data | 5.1 | `docs/demo_vocab.md` (10,286); analysis plan §17 (11,292 and 96) | M | ready |
| E7 | Prior tools produce queries but do not test them against intended labels | 2.2 | Criteria2Query, C2Q 3.0, Yan, ClinQueryAgent, EHRSQL, SCARE | C | verify |
| E8 | A separate test-writing agent and distinguishing test data improve program evaluation | 2.3 | Zhong [4], CodeT, AgentCoder | C | verify |
| E9 | Self-repair has limits | 2.3 | Olausson, Self-Refine | C | verify |
| E10 | Much of debate's gain comes from voting | 2.5 | Choi [8] | C | ready |
| E11 | Code rejects a question unless the stated outcomes differ, the codes exist and the key is new; a rejection is free | 3, 4.4 | `src/clinforma/agents/questions.py` (`question_problems`, `QuestionDesk.problems`); its tests | B (rule), M (rejection counts in 6.2) | ready; counts Dec 13 |
| E12 | Ownership and coverage rules are code | 4.2, 4.4 | `agents/workflow.py` (`may_write`, `apply_proposal`), `agents/questions.py` (`coverage_problems`, `user_source_problems`); tests | B | ready |
| E13 | The auditor never sees the config and runs alongside the implementer | 4.5 | `agents/workflow.py` (auditor inputs, thread); `src/clinforma/audit.py`; tests | B | ready |
| E14 | All patients rerun after every repair; at most 3 rounds; best config kept at the token cap | 4.5 | `orchestrator.py`, `state.Caps`, `llm.py` (`BudgetExceeded`) | B | ready |
| E15 | Tools are served over MCP; the formal runs used MCP | 4.6 | `src/clinforma/mcp_server.py`; `experiments/config.yaml` (`tools: mcp`); the run records | M | ready; confirm in the held-out run records Dec 6 |
| E16 | All systems share the model, tools and caps | 4.7, 5.6 | `experiments/config.yaml` (`caps`, `llm`), `config.resolved.yaml` of each batch | M | Dec 6 |
| E17 | Task kit with mutation check; dev tasks pass | 5.2 | `src/clinforma/eval/check_task.py`; `docs/task_authoring.md`; check output for the 4 dev tasks | M | ready |
| E18 | Held-out composition ([N], types, [U]/[F], share of non-default answers, mutants caught and waived) | 5.2 | the held-out folders after the freeze; read only after the formal run, counts only | M | Dec 6 (Howie lifts the read block or the authoring session reports the counts) |
| E19 | Separation procedure and its order (system frozen Dec 3, tasks frozen [date], then the run) | 5.3 | tags `system-freeze`, `heldout-freeze`; `eval/tasks/heldout/MANIFEST.sha256`; workspace `CLAUDE.md`; deny rules (Decisions in `docs/PROGRESS.md`) | M | partly ready; `heldout-freeze` pending |
| E20 | The simulated user answers by key; 20 answers checked by hand | 5.4 | `src/clinforma/eval/simulated_user.py`, its tests; `results/eval/dev-m8f/simulated_user_spotcheck.md` (20/20 settle the question; `scripts/sample_questions.py`) | M | dev done (Dec 3); held-out after Dec 6 |
| E21 | Model, effort and versions | 5.6, A3 | `results/eval/<batch>/config.resolved.yaml`; run records; `requirements*.txt` | M | ready |
| E22 | Dev iterations and their effects | 5.7, Table A1 | `results/eval/dev*/table.md`; Decisions in `docs/PROGRESS.md` | M | ready |
| E23 | Hyponatremia dev task unsolved (0/18 in `dev-m8d` to `dev-m8f`); questions spent on decisions whose default was right (boundary, sampling); at most two of the three must-ask decisions asked about | 5.7, 7.2 | `results/eval/dev-m8d`, `dev-m8e`, `dev-m8f` (`scores.jsonl`: `asked`, `recall`); `eval/tasks/dev/meds_dev_hyponatremia/must_ask.yaml` | M | ready (checked Dec 3) |
| E24 | Held-out correctness and the four claims: sign-flip tests, Holm | 6.1 | `results/eval/heldout-full/confirm.json` (`hypotheses`, `secondary.accuracy`, `secondary.differences`); 3-run batch | M | Dec 6 (1 run, `confirm_interim.json`), Dec 13 (3 runs) |
| E25 | Must-ask answers received (key-matched), questions under an unmatched key, precision; rejected questions | 6.2 | `confirm.json` (`hypotheses.H2`, `secondary.recall`); `describe.json` (`clarification`: precision, questions, rejected) | M | Dec 6 / Dec 13 |
| E26 | Auditor effect: before/after, repaired, regressed, audit agreement | 6.3 | `confirm.json` (`hypotheses.H1`: before and after); `describe.json` (`gate`: repaired, regressed, wrong final configs that passed); audit agreement, an other metric of the brief (plan §11): `summary.json` | M | Dec 6 / Dec 13 |
| E27 | Cost per task | 6.4 | `confirm.json` (`secondary.tokens`, `hypotheses.H3`); `describe.json` (`cost`: tokens, calls, `usd_list`); `summary.json` only for `seconds_p50` and `seconds_p90` over first attempts | M | Dec 6 / Dec 13 |
| E28 | No-answers ablation | 6.5 | `experiments/ablation.yaml` (`{label: adaptive-no-answers, system: adaptive, user: no-answers}`, after the formal batch) | M | Dec 13 |
| E29 | Downstream AUC and overlap | 6.6 | `results/downstream/<id>/downstream.md` | M | Howie (full MIMIC-IV MEDS; M1 question 3) |
| E30 | Error categories with counts; case studies | 6.7 | `python -m clinforma.eval.errors <batch>` (`errors.md`: one category per wrong run, from the decision points its failing hidden patients probe; checked on `dev-m8f`: all 8 wrong runs were open decisions not asked about); `python -m clinforma.eval.case_study <run_dir>` | M | tool ready; numbers Dec 6 / Dec 13 |
| E31 | Adding a specialist means adding a profile file | 7.3 | `src/clinforma/prompts/profiles/` | B | ready (say "not evaluated") |
| E32 | Commits made with Claude Code keep co-author lines | back matter | `git log` (count the co-authored commits before citing) | M | ready |
| E33 | No patient-level data or row-level output reached a model: Claude Code submitted the full-data jobs and read only their status files and aggregate outputs (hard rule 1 as amended on Dec 4); only aggregates left the cluster | back matter, 5.1, 5.8 | `docs/ROADMAP.md` §1 item 3; `guard.py` status files; `scripts/downstream/README.md`; `downstream.py` guards (work folder outside the repo) | B | ready; Howie confirms the statement |

## 6. Placeholders

| Placeholder | Where | Source |
|---|---|---|
| `[N]`, `[U]`, `[F]`, task types, `[share]` of non-default hidden answers | abstract, 5.2, 7.4 | the held-out set after the freeze (counts only) |
| `[m]` mutants, `[w]` waived | 5.2 | the held-out `check_task` output, as reported by the authoring session |
| `[date]` of `heldout-freeze` | 5.3 | `git show heldout-freeze` |
| `[result]` of the 20-answer spot-check | 5.4 | the spot-check table |
| accuracy with its interval and number of tasks, differences, splits, `p`, verdicts | abstract, 6.1, 8 | `results/eval/heldout-full*/confirm.json` (`hypotheses`, `secondary`) |
| must-ask answers received (key-matched), questions under an unmatched key, precision, questions, rejections | 6.2 | `confirm.json` (`secondary.recall`), `describe.json` (`clarification`) |
| before/after, repaired, regressed, agreement | 6.3 | `confirm.json` (`hypotheses.H1`), `describe.json` (`gate`); agreement: `summary.json` |
| tokens, seconds, dollars | 6.4 | `confirm.json` (`secondary.tokens`), `describe.json` (`cost`); seconds: `summary.json` (first attempts) |
| no-answers ablation | 6.5 | the ablation batch (`results/eval/heldout-ablation`) |
| downstream table | 6.6 | `results/downstream/<id>/` |
| error categories | 6.7 | the error analysis |

## 7. Work plan

| When | What |
|---|---|
| Dec 3–5 | LaTeX skeleton; references (verified); sections 1–5 and 7.3–7.4 in full; Fig. 1–2 and Tables 1, A1, A2; the simulated-user spot-check on dev runs |
| Dec 6 | Formal run; first results into the slides (the report waits for 3 runs) |
| Dec 8–12 | 3-run batch; no-answers ablation; error analysis and cases; downstream if Howie's data is ready; Fig. 3–4 and Tables 2–4; sections 6, 7.1–7.2, 8 and the abstract |
| Dec 13 | Full draft; a review pass (writing checklist, every number against its source, citations against `refs.bib`); build the PDF |
| Dec 14 | Submit the report and the repository |

## 8. Questions for Howie

1. **Author line and contributions.** The proposal lists Michelle Dai, Mingyang Li and Haoyu Gong; Howie did all
   the work. Which names go on the report (and on the deck cover), and what should the contributions statement
   say? The draft uses the proposal's line until he decides.
2. **Page limit.** The course text we have names only the template. If the deliverables document gives a page
   limit, the 8-page plan changes to fit it.
3. Answered Dec 4: the full build is MIMIC-IV 3.1 on C2B2 (PROGRESS, W3), and no TA feedback was received
   (`docs/ta_feedback.md`).
