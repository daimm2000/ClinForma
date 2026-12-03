# Slides outline: ClinForma (Dec 7)

One block per slide: title, content, figure and talk notes. The presentation has three graded parts
(problem, contributions, evaluation; brief §3), followed by the live demo in the same slot.

Planned length: about 10 minutes of slides plus a 5-minute demo. The talk length is not confirmed yet
(brief §12 item 2). For a shorter slot, drop the slides marked *(optional)* first.

Placeholders in `[[double brackets]]` are filled from `results/eval/heldout/` after the formal run, with
`python experiments/evaluate.py --table results/eval/heldout`. Never show dev numbers as the result: the
dev tasks were used to tune the system.

---

## Part 1 · Problem (about 3 minutes)

### Slide 1. ClinForma: turning a clinical request into a checked EHR prediction task

- Subtitle: specialty agents propose, the user settles what changes labels, an independent auditor tests the
  result on synthetic patients.
- Team: Michelle Dai, Mingyang Li, Haoyu (Howie) Gong. COMS E6998-007, Fall 2026.
- Figure: none.
- Talk notes: "A researcher can describe a prediction task in one sentence. Turning that sentence into a
  dataset takes many decisions the sentence never makes. ClinForma makes those decisions visible, asks about
  the ones that matter, and tests the result."

### Slide 2. One sentence hides many label-changing decisions

- The request: "Predict 30-day readmission among adults with heart failure."
- Decisions it leaves open:
  - which heart-failure codes count (ICD-9 and ICD-10; combination codes?);
  - every admission or only the first per patient;
  - is a readmission on exactly day 30 positive?
  - a patient who dies at home on day 10: negative, or left out?
  - stays that end in death in the hospital: in the cohort or not?
- Each choice changes some patient's label. On the MIMIC-IV demo, small changes move whole rows in or out.
- Definitions, said once:
  - **MEDS**: a standard format for EHR data as a stream of timestamped events per patient.
  - **ACES**: a configuration language that extracts a cohort and labels from MEDS data.
  - **Cohort**: the patients and time points the task uses.
  - **Prediction time**: the moment the model makes its prediction; only data before it may be used.
- Figure: `docs/figures/day30_patients.png` (from `scripts/make_concept_figure.py`): two patients, each
  labelled under two reasonable definitions.
- Talk notes: "Here is one patient. Discharged, back in the hospital exactly 30 days later. Is that a
  readmission within 30 days? Both answers are reasonable. A system that guesses gets this patient wrong half
  the time, and a model trained on the result learns from wrong labels."

### Slide 3. Current tools run tasks; they do not check intent *(optional)*

- ACES makes a task executable, but someone must still write the config by hand.
- Text-to-query agents (for example ClinQueryAgent) translate questions, but do not test whether the query
  means what the user meant.
- SCARE shows that detecting ambiguous or unanswerable EHR questions is hard for current models.
- The core risk: **a config can run without errors and still encode the wrong task.**
- Why generative AI fits: language models read clinical language, know coding systems and can write configs.
  They also guess silently. So we pair them with code that checks, and with questions to the user.
- Figure: none, or a two-column "runs" vs "right" contrast.
- Talk notes: "The missing piece is not execution. It is checking that what runs is what the user meant."

### Slide 4. Users, research question and hypotheses

- Users: researchers who build datasets for clinical prediction studies.
- Research question: does selectively involving relevant specialty agents improve the correctness and
  efficiency of turning clinical research requests into executable EHR tasks?
- Hypotheses (same model, tools, token cap and question cap for all systems):
  - H1: ClinForma is correct on more held-out tasks than a single agent with self-repair.
  - H2: the adaptive graph matches the fixed workflow (all specialists) at lower cost.
  - H3: the independent auditor repairs runs-but-wrong configs and rarely breaks correct ones.
- Scope: MIMIC-IV demo (100 patients) in MEDS format; ACES configs; one pretrained model, no fine-tuning;
  `[[N]]` held-out task requests written and frozen before any system ran on them.
- Figure: none.
- Talk notes: "We compare three systems under the same budget. Our question is whether the multi-agent
  structure helps, not whether a bigger budget helps."

---

## Part 2 · Contributions (about 3 minutes)

### Slide 5. ClinForma at a glance

- Figure: `docs/figures/architecture.png`.
- Flow: triage decides which decisions are open and which specialists to call; the planner and the chosen
  specialists propose spec fields; questions go to the user; the implementer writes the ACES config while the
  auditor writes test patients from the spec; the audit run compares rows; failures are routed for repair.
- Principle: LLM agents propose; code decides routing, budgets, pass/fail and retries.
- Talk notes: "Blue boxes are language-model agents. Grey boxes are plain code. Every arrow that decides
  something, such as who may write a field, which question is asked, or whether the audit passed, is code."

### Slide 6. Three design choices

1. **A shared task spec with frozen decision-point keys** (9 fixed keys plus 4 key families). Each field
   records who decided it and why. Code enforces ownership: the planner owns cohort structure and timing,
   each specialist owns its concepts, and the user's answers are never overwritten.
2. **Questions must carry a patient.** Every question names a key, gives two alternatives and a concrete
   synthetic patient whose label differs between them. Code rejects any other question. The cap is 4 per
   task. An agent that leaves a usual definition unasked must give a reason; "question budget" counts only
   once its questions are used.
3. **An independent auditor.** It writes boundary patients and expected labels from the spec, never sees
   the config, and runs in parallel with the implementer. A review step labels each failure as a config bug
   (back to the implementer), a spec ambiguity (back to the field's owner, who may ask the user) or an
   expectation error (the auditor fixes it). After every repair all audit patients run again.
- Figure: one example question card from the demo (screenshot of section 2 of the app).
- Talk notes: "The question rule is what keeps the user's time small: they only see a question when we can
  show them a patient whose label depends on the answer."

### Slide 7. Live demo

- Request: "Predict 30-day readmission among adults with heart failure."
- What to point at, in order (brief §8):
  1. triage: which specialists are called and which are skipped, with a reason for each;
  2. the questions, each with a concrete patient (for example, readmitted on exactly day 30);
  3. the spec, with who decided each field;
  4. the generated ACES config;
  5. the audit table: a patient fails, the failure is routed and fixed, every patient passes;
  6. cohort size and prevalence on the demo data.
- Fallback: `streamlit run demo/app.py -- --replay demo/replays/hf_adaptive`, labelled REPLAY on screen.
- Talk notes: keep talking while the agents work; each step shows progress. If the network fails, say so,
  switch to the replay, and say it is a replay.

### Slide 8. Use, scale and cost *(optional)*

- Cost per task: about `[[median tokens]]` tokens and `[[$ list]]` at API list price; about `[[p50]]` s.
- The config ACES runs on the demo data also runs unchanged on full MIMIC-IV in MEDS format.
- Adding a specialty is one prompt file; the tools (code lookup, ACES runner, timeline builder) are exposed
  over MCP, so any MCP client can use them.
- User experience: at most 4 questions, each with a concrete patient; every field shows who decided it.
- Talk notes: "The expensive part is the model calls, and the adaptive graph only calls the specialists a
  request needs."

---

## Part 3 · Evaluation (about 4 minutes)

### Slide 9. How we evaluate

- Tasks: 4 dev tasks for development; `[[N]]` held-out tasks, drafted in an isolated authoring session,
  reviewed and frozen (git tag `heldout-freeze`) before any system ran on them; the system was frozen
  (`system-freeze`) before the formal run.
- Each task: a request, a reference spec and ACES config, hidden boundary patients (for example a
  readmission at exactly day 30), and a mutation check showing the patients detect small config changes.
- Simulated user: answers a question from the reference spec only, one plain sentence per key.
- Primary metric: **whole-task correctness**: the same rows (patient, prediction time, label) as the
  reference on the MIMIC-IV demo **and** on every hidden patient.
- Secondary: clarification recall and precision, repaired and regressed configs, tokens, calls, time.
- Systems: single agent with self-repair; fixed workflow (all specialists); adaptive graph. Same model
  (`claude-sonnet-5-5`, effort low), tools (MCP), token cap (600k per run), question cap (4) and repair cap
  (3 rounds).
- Figure: none, or a small table of the three systems and their shared caps.
- Talk notes: "Correct means every row matches, on real demo data and on hidden boundary patients. A task
  that is right on the demo but wrong on day 30 counts as wrong."

### Slide 10. Main result: correctness on held-out tasks

- Figure: `results/eval/heldout/fig_correctness.png` (share correct with Wilson 95% intervals) and
  `fig_outcomes.png` (correct / runs but wrong / failed).
- Table (from `results/eval/heldout/table.md`): correct, 95% CI, runs but wrong, failed, per system.
- Paired comparison: exact sign test on tasks where exactly one system is correct.
- Numbers: `[[single k/N]]`, `[[fixed k/N]]`, `[[adaptive k/N]]`.
- Talk notes: say what the numbers mean, for example "the adaptive graph got `[[k]]` of `[[N]]` tasks
  exactly right; the single agent `[[k]]`." Point out that the intervals are wide with `[[N]]` tasks and
  one run each, and say whether the paired test supports H1.

### Slide 11. Where the difference comes from: questions and cost

- Figure: `results/eval/heldout/fig_questions_cost.png` (clarification recall, precision, tokens).
- Message: the systems differ mostly in whether they ask about the decisions that matter (recall), and in
  how many tokens they spend.
- H2: adaptive vs fixed, correctness and median tokens: `[[...]]`.
- Talk notes: "A correct task needs the right questions. The single agent asks fewer and guesses more."
  (Check this against the held-out numbers before saying it.)

### Slide 12. The auditor at work (case study: runs but wrong, caught)

- Counts: repaired `[[x/y]]` (wrong before the audit, right after); regressed `[[x/y]]`.
- Case (dev, plain 30-day readmission, adaptive): the first config ran on the demo data but used every
  discharge, counted day 30 and kept in-hospital deaths. The auditor's in-hospital-death patient failed; the
  review called it a spec ambiguity and sent it to the planner, who asked the user three questions. The
  revised config was correct; four expectations written from the old spec were then corrected, and all
  8 patients passed. Replace it with a held-out case if one shows the same path.
- Figure: the audit table before and after the repair (screenshot from the app, or a small table).
- Talk notes: "This config ran without errors. Without the audit it would have been accepted, and it was
  wrong for three reasons."

### Slide 13. Case studies: a success and a failure *(optional if time is short)*

- Success: `[[held-out task]]`: what the request left open, which questions were asked, why the result
  matched. Dev example: heart-failure readmission (4 questions; one audit patient was an expectation error
  about age on the 18th birthday, fixed by the auditor).
- Failure: `[[held-out task]]`. Dev example: abnormal-lab task (hyponatremia), where five label-changing
  decisions were open and the question cap is 4; the unasked decision was guessed.
- Error analysis (from the held-out runs): count failures by category (a decision not asked; a code set
  differs; a window or boundary mis-implemented; a run failed).
- Talk notes: "Failures cluster in `[[category]]`."

### Slide 14. Limitations

- Small n: `[[N]]` held-out tasks, 1 run each for Dec 7 (3 runs in the report); intervals are wide.
- One model (`claude-sonnet-5-5`); the CLI cannot set temperature, so we fix the effort level instead.
- A simulated user answers from the reference spec; real users answer less consistently.
- One person built the system and reviewed the held-out tasks that a separate, isolated session drafted;
  the tasks were frozen and read-blocked during development. This deviates from the proposal's
  second-teammate check.
- The multi-agent prompts received more development iterations than the single-agent prompt; shared domain
  notes and the same question rule are given to all three systems to limit this.
- The demo has 100 patients, so some tasks have few positives; the hidden patients test the boundaries.
- Talk notes: name the two that matter most (n, and the simulated user).

### Slide 15. Takeaways and next steps

- Takeaways: `[[one sentence per hypothesis, each with its number]]`.
- Next (report, Dec 15): 3 runs per task, ablations (no auditor; no questions), error analysis, and the
  downstream experiment (MEDS-Tab models trained on each system's cohort on full MIMIC-IV, tested against
  the reference labels).
- Talk notes: end on the main number and one sentence on what it means for a researcher.

---

## Before the slot

- Backup recording of the demo, labelled as a recording.
- Rehearse twice, including the switch to the replay.
- `python scripts/preflight.py` 30 minutes before the slot.
