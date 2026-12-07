# CLAUDE.md for ClinForma

ClinForma takes a natural-language request for an EHR prediction task, such as "predict 30-day readmission among patients with heart failure". It turns the request into a structured task spec and then into an executable ACES config over MEDS data:
- Specialty agents propose the parts of the spec they own.
- The user is asked only about details that change a patient's label.
- An auditing agent tests the config on synthetic patient timelines before the config is accepted.

This is a course project for COMS E6998-007 (Columbia, Fall 2026). The team on the proposal is Michelle Dai (md4667), Mingyang Li (ml5554) and Haoyu "Howie" Gong (hg2817). Howie does all of the work. Plan every task as his, and don't assign work to or wait on anyone else.

**Key files**
- Repo: https://github.com/daimm2000/ClinForma. Howie commits to main.
- `docs/PROJECT_BRIEF.md`: the full design, evaluation plan, schedule and verified technical facts. Read all of it in the first session. After that, read the section for the part you are working on.
- `docs/PROGRESS.md`: status. Read it at the start of every session and update it at the end.
- `docs/ROADMAP.md`: the plan for Dec 4 to Dec 15 (decisions in force, critical path, work packages, review gates, risks). Read it after PROGRESS.md.
- `docs/proposal.pdf`: the Oct 26 proposal, which sets the scope.

## Deadlines (late work gets zero)

- **Mon Dec 7, 2026, 3:00–3:15 pm (Chen Wang's session):** presentation (30%) and live demo (30%), 15 minutes in all: about 8–9 minutes of talk (8–10 slides), about 4 minutes of demo (only the heart-failure 30-day readmission example), 2 minutes for switching and questions.
- **Tue Dec 15, 2026:** report (15%) and GitHub repo (15%). Aim to submit on Mon Dec 14. The report uses the ACM template with its default layout, fonts and citation format; authors Dai, Li, Gong (as on the proposal); body at most 8 pages, then references, then at most 2 pages of appendix. If it runs over, cut content; never change the font size or margins.
- **Work order:** brief §7 lists milestones M1–M11. Work through them in one continuous run, without waiting for a new prompt between them. Howie checks in, asks questions or pauses you when he chooses.
- **If you fall behind,** cut scope in the order given in brief §6. Never drop a proposal commitment without telling Howie.

## Hard rules

1. **Credentialed data never reaches an LLM.**
   - Never open, print, sample or summarize full MIMIC-IV, or anything patient-level derived from it: cohorts, labels, features or logs. Never send any of it to an API.
   - For full-data work, write scripts that print aggregate numbers only. Since Dec 4 (Howie): full-data and compute-heavy jobs run on C2B2 (`ssh c2b2`, project folder `/groups/mm6677_gp/hg2817/clinforma`), and Claude Code submits them itself; small tests run locally. Read only the status files that `guard.py` writes and the scripts' aggregate outputs. Never read a full-data job's private log, its row files or the data shards.
   - You and the agents may use only the public MIMIC-IV demo and synthetic timelines.
2. **Held-out tasks stay unseen.**
   - A separate Claude Code session writes them in `../ClinForma-heldout/` (brief §5.8). Never open that folder from this repo.
   - Until Howie says the system is frozen (git tag `system-freeze`), do not read, list or summarize anything under `eval/tasks/heldout/`, and do not run commands that print it.
   - Develop on `eval/tasks/dev/`. Run 0 on the held-out set uses the code as tagged, so that its result is a clean first look. After run 0, revisions informed by held-out results are allowed (Howie, Dec 4: no rigid freeze). Record each one in PROGRESS (date, reason, which results had been seen) and label what it produces: a system revised on held-out results has no held-out result of its own.
   - The batch runner may read the held-out tasks; by default it prints only aggregate scores.
   - `.claude/settings.json` and `.claude/settings.local.json` enforce part of this rule (brief §9.3).
3. **No secrets in git.** API keys live only in `.env`, which is gitignored. Keep `.env.example` current, with placeholders. Never echo a key.
4. **Keep the proposal's commitments.**
   - Three compared systems: a single agent with self-repair, a fixed workflow, and the adaptive graph. All three get the same model, tools, token cap and question cap.
   - An independent auditor.
   - Hidden boundary patients.
   - A simulated user.
   - MCP tools.
   - No fine-tuning.

   Log any change under "Decisions" in PROGRESS.md, with the reason.
5. **Respect what is already in the repo.**
   - Check existing files before adding anything, and keep them unless Howie says otherwise.
   - Run `git pull --rebase` before you push.
   - Never force-push or rewrite history.
6. **Keep data and results clean.**
   - `data/` is gitignored, except `data/README.md`.
   - Commit synthetic timelines, configs, prompts and aggregate results.
   - Never commit full-data outputs.

## Design rules (brief §4)

- LLMs propose and code decides. Routing, budgets, pass/fail and retries are deterministic code.
- Agents exchange structured objects (pydantic) through the shared task spec. No free-form chat between agents.
- The auditor writes its patients and expected labels from the spec before it sees the config. After every repair, rerun all audit patients.
- `ask_user` must carry a concrete synthetic patient whose label differs between the two alternatives. Code rejects any other question.

## How to work

- Reply in the language the user writes in; Howie usually writes in Chinese. Write code, comments, docs, commit messages, and report and slide text in English.
- **Howie's time is the bottleneck.** Decide reversible details yourself and log them under "Decisions" in PROGRESS.md. Batch your questions into one message.
- **No rigid rules (Howie, Dec 4).** Do not set rules of the kind "frozen, never change". The first attempt is rarely the last: revisions and exploration after the results are expected, and good results and sound conclusions come first. A process rule logs and labels instead of forbidding: allow the change, record it (date, reason, what had been seen), rescore, and say in the report which version produced each number. Hard rule 1 (credentialed data) and the clean first look of run 0 stay.
- **Verify by running.**
  - Each tool and function gets a unit test.
  - Run `pytest -q` before every commit.
  - Don't report that something works until you have run it.
- **When a library behaves differently from the brief,** read the installed package source, fix the code, and add a note under "Gotchas" in PROGRESS.md.
- **Commit in small steps** with clear messages. Push when the tests pass.
- **Stop and wait for Howie only when:**
  - you need an answer from brief §12 and no remaining work can proceed without it;
  - you are about to go over `MAX_USD` in `.env`;
  - you are about to delete data or results, restructure the repo, or do anything else that is hard to undo;
  - you want to change the task-spec schema or the decision-point keys after they are frozen;
  - a milestone needs the frozen held-out set and it isn't frozen yet. Remind him, and work on something else meanwhile.

  Otherwise, decide, log the decision, and keep going.
- **If a step is stuck for about 30 minutes,** write down in PROGRESS.md what you tried. Move on to work that doesn't depend on it, and flag it in your next status line.
- **During development,** use the LLM response cache and log the API spend for each milestone in PROGRESS.md.
- **After each milestone:**
  - run the tests and commit;
  - update PROGRESS.md: done, next, blockers, decisions and gotchas;
  - post a one-line status, and continue.
- **After a context compaction,** re-read this file, PROGRESS.md and ROADMAP.md before you continue.

## Repository layout

This is the target layout. Adapt it to whatever is already in the repo.
```
README.md  requirements*.txt  .env.example  .gitignore  .claude/settings.json
src/clinforma/
  spec.py            # TaskSpec + decision-point keys
  llm.py             # provider wrapper: structured output, tool loop, metering, cache, token cap
  tools/             # lookup_codes.py, aces_runner.py, timelines.py (plain functions)
  mcp_server.py      # exposes the three tools (mcp 2.x MCPServer)
  agents/            # triage, planner, specialist + profiles, implementer, auditor, single_agent
  prompts/           # versioned prompt files
  orchestrator.py    # resumable RunState + routing policies: single, fixed, adaptive
  eval/              # check_task, scorer, simulated_user, mutation
  run.py             # CLI: one system on one task
demo/app.py  demo/sample_inputs.json        # Streamlit demo built on src/
experiments/evaluate.py  experiments/config.yaml
eval/tasks/dev/<id>/  eval/tasks/heldout/<id>/   # task folders (brief §5.1)
results/             # tables, figures, run traces
scripts/             # build_demo_data.sh, preflight.py, downstream/ (a credentialed human runs these)
docs/                # PROJECT_BRIEF, PROGRESS, demo_vocab, task_authoring, architecture, ta_feedback
tests/               # unit, integration, demo smoke test
starter/             # verified Nov 18 examples (reference only)
data/README.md       # how to get and build the data
third_party/         # gitignored clones (MEDS-DEV, ACES) for dev configs
```

## Commands

These are targets: create them, then keep this list accurate.
- Tests: `pytest -q`
- Build the demo data: `bash scripts/build_demo_data.sh`
- Look up a code: `python -m clinforma.tools.lookup_codes "creatinine"`
- Run an ACES config: `python -m clinforma.tools.aces_runner <config.yaml> [--data demo|<parquet>]`
- Regenerate the key list: `python -m clinforma.spec --markdown > docs/decision_point_keys.md`
- Check a task folder: `python -m clinforma.eval.check_task eval/tasks/dev/<id>` (a task set with its `tasks.yaml`: `python -m clinforma.eval.check_task eval/tasks/dev/*/ --tasks eval/tasks/dev/tasks.yaml`)
- Find samples selected by codes recorded at discharge, after the prediction time (check 8 of `check_task`, on any config): `python -m clinforma.eval.timing <config.yaml> [--data demo|<parquet>]`
- Second reference for a task (authoring kit; another model family writes it from `hidden_spec.yaml` alone, then the rows are compared): `python -m clinforma.eval.second_reference <task_folder>` and `python -m clinforma.eval.compare_refs <task_folder> --other reference_g.yaml`
- Run one task: `python -m clinforma.run --system {single,fixed,adaptive} --task eval/tasks/dev/<id>`
- Evaluate: `python experiments/evaluate.py --config experiments/config.yaml` (held-out: add `--name heldout --task-set heldout`; `--dry-run` checks the task manifest and plans the cells). The same command resumes: a cell that ended on an infrastructure failure is run again (at most 3 attempts in which the provider answered, 6 in all; a cell out of attempts runs once more only with `--retry-exhausted`), and every attempt is logged in `results/eval/<name>/attempts.jsonl`. A process rule warns and stamps instead of refusing (Howie, Dec 4): `--force` (stamped `forced`), `--retry-exhausted` (`retry_exhausted`), a held-out attempt after Dec 12, 23:59 New York time (`after_cutoff`) and a run, rerun or scoring in a locked folder (`after_lock`) go on with a WARNING and stamp their attempts and rows; what is stamped `after_cutoff` or `after_lock` stays outside the confirmatory data. A held-out batch whose systems' code differs from git tag `system-freeze`, or whose task-authoring kit differs from `heldout-freeze`, runs with a WARNING that names the files (a tag not created yet is "not found"), and the session entry records it. Exit codes: 0 done, 1 cells left, 2 provider unavailable (resume after `python scripts/preflight.py` gets a live reply), 3 refused (a held-out task folder that does not match its manifest or the batch's first session, a held-out config that differs from the first session, another task set for a held-out folder, another runner on the folder). A held-out session builds and prints no report. Before the lock, `--table` of a held-out folder with run index 1 or 2 builds an exploratory table stamped "Before the lock: exploratory." (no figure, with a WARNING); after the lock every table uses the run indices below R and leaves out what came after the lock, and `--table` refuses a folder that still holds either and names the copy without them (`rescore --runs R`). Rebuild a table: `--table results/eval/<name>` (a system_error row and a crash_system cell count as failed runs, plan §9; the time columns use first attempts only; `table.md` says how many planned cells have no score row). A run that ended but was not scored is never run again: `--score-unscored results/eval/<name>` scores its saved state. A folder not scored on the full data is a demo preview: its outputs start with a DEMO PREVIEW line, and a held-out one needs `--demo-preview` (here and in every command below)
- Ablation of the adaptive system (no answers; only after the formal held-out batch): `python experiments/evaluate.py --config experiments/ablation.yaml`
- Knowledge-matched single agent ("single + every specialist note"; Decisions 12-05): `python experiments/evaluate.py --config experiments/ablation_notes.yaml` (held-out; on dev add `--name dev-<x>-notes --task-set dev`); one run by hand: `python -m clinforma.run --system single --task <task> --notes specialist`
- Simulated-user spot-check sample (brief §5.5): `python scripts/sample_questions.py results/eval/<name> [--runs N]` (run index 0 by default, as the Dec 7 to 9 spot-check reads it; `--runs N` draws from the run indices below N. A draw beyond what the lock keeps, or above run 0 of a held-out batch not yet locked, is made with a warning and a stamp on its first line)
- Error analysis (one category per wrong run, from the decision points of its failing hidden patients; on a folder scored on the full data, a run that passes every hidden patient and is still wrong is `full_data_only`): `python -m clinforma.eval.errors results/eval/<name> [--per-run] [--allow-missing]` (writes `error_analysis.md` and `error_counts.json`, counts per run index, system and category, plus `error_analysis.jsonl` for a development batch; for a held-out batch the per-run records are written only with `--per-run`, into the gitignored `logs/`, for Howie; `errors.jsonl` is the batch runner's crash log and is never touched; held-out batches print counts only; before the lock a held-out folder with run index 1 or 2 is refused; it stops when a wrong run has no saved state, unless `--allow-missing` counts those runs as `no_saved_state`)
- Tasks that no arm got right, kept and left out (post hoc, Howie Dec 6; aggregates only, no task named): `python -m clinforma.eval.unsolved results/eval/<name> --versions <version folders> [--also <ablation folders>] [--out DIR] [--demo-preview]` (writes `unsolved.md` and `unsolved.json`: correct runs, paired splits and the four members of `confirm --interim` with every task and without the tasks that no row of the folders got right, and a profile of the runs on them; the primary results keep every task, analysis plan §13)
- Rescore a batch from its saved runs with the current scorer and task folders (no LLM calls; the source batch is never written to): `python -m clinforma.eval.rescore results/eval/<name> --out results/eval/<name>-r [--runs N] [--task-root DIR] [--same-minute-free] [--only-labels LABEL ...]` (`--runs N` keeps the run indices below N, and before the lock a held-out batch with run index 1 or 2 needs `--runs 1`; `--task-root DIR` takes the task folders from `DIR/<task_id>`; `--same-minute-free` leaves demo subjects with a discharge and an admission in the same minute out of the demo comparison; `attempts.jsonl` and the crash log `errors.jsonl` are copied along; held-out batches print counts only, and their `rescore.json` gives `verdict_changes_count` while the list goes to `<out>/logs/verdict_changes.json`, for Howie)
- Full-data scoring (`scripts/downstream/README.md`, "Full-data scoring"). On the Mac: `python -m clinforma.eval.fullscore export results/eval/<name>-r --out results/fullscore/<name>-r [--runs N]` (with each task's `alternatives/<K>.yaml`; before the lock a held-out batch with run index 1 or 2 needs `--runs 1`; references only, without a batch: `--tasks eval/tasks/<set>` with `--out` outside the repository). A development export is committed and travels with `bash scripts/downstream/c2b2/sync_code.sh`; a held-out export is never committed (gitignored) and goes to `$C/work/fullscore/<name>-r` with rsync. On C2B2: `fullscore_labels.sbatch` as an array over config slices, then `fullscore_compare.sbatch` with `--dependency=afterok:<array id>` (both carry `--kill-on-invalid-dep=yes`; they run `python -m clinforma.eval.fullscore labels|compare --meds-root <MEDS> --export <EXPORT> --work <WORK> [--attempt 1|2] [--error-file FILE]`; exit code 3: run `<scores>.repeat.sh` once, with four times the memory and time, plan §9; exit code 2: refused, the reason is in `$STATUS/<status name>.error.txt`). Only aggregates leave the cluster; a count from 1 to 9 is written "1-9"
- Full-data verdicts on the Mac: `python -m clinforma.eval.fullscore apply results/eval/<name>-r --scores <full_scores.json> --out results/eval/<name>-full [--s1]` (a new folder with `fullscore.json`; each row keeps its `demo_*` values and gets `full_*` ones; `coverage.jsonl` is not carried over, so run `coverage` on the new folder next; the folder counts as scored on the full data only when the scores come from the accepted build, MIMIC-IV 3.1 with ETL 0.5.0). The references on the full data: `python -m clinforma.eval.fullscore refs --scores <full_scores.json> --out <DIR>` (a held-out set prints counts only; its per-task table goes to `results/eval/heldout-refs/`, for Howie, gitignored)
- Coverage of the must-ask decisions (S2a, S2b): `python -m clinforma.eval.coverage results/eval/<name> [--task-root DIR] [--allow-missing]`
- Confirmatory analysis (analysis plan §5 to §8): `python -m clinforma.eval.confirm results/eval/<name> [--interim] [--runs R] [--s1] [--s3] [--list]` (`--interim` on run 0 before the lock; after the lock `--runs` may only repeat the lock's R; with `--list`, a held-out batch's files name tasks and say on their first line that they are for Howie: do not commit them). The saved state of a crashed cell below R is scored once, by the first read of the folder (confirm, describe, errors or slides), into the batch's `crash_scores.jsonl` (gitignored; a held-out batch's starts with the FOR_HOWIE line); later reads take that row, and stderr names, by count, the crashed cells whose state is neither stored nor here
- Descriptive tables (analysis plan §11; counts only, no test): `python -m clinforma.eval.describe results/eval/<name> [--coverage FILE] [--no-aces] [--per-task]` (a held-out batch gets aggregate tables only; `--per-task` writes `describe_tasks.md`, for Howie, gitignored)
- When the adaptive graph helps (the proposal's research question; counts only, no test): `python -m clinforma.eval.adaptivity results/eval/<name> [--runs N] [--demo-preview] [--per-task]` (writes `adaptivity.md`, `adaptivity.json`, and `fig_adaptivity.png` with its PDF copy `fig_adaptivity.pdf`, into the batch folder, replacing its own earlier ones: (a) the specialists each adaptive run called against those its task needs, by a fixed rule on the reference's codes and thresholds; (b) per role, the final-spec fields, questions, must-ask answers received (key-matched) and tokens; (c) audit rounds, verdicts by class and route, consultations and the questions they led to, repaired and regressed runs; (d) what the fixed workflow spent on and got from the specialists the adaptive graph skipped; (e) the paired runs and the tasks where they differ. Correctness is the folder's, as in every other table; a folder not scored on the full data is a stamped demo preview, and a held-out one is refused without `--demo-preview`; a held-out batch, scored on the full data or not, gets aggregate tables only and a figure over all tasks, as describe gives them, and `--per-task` writes its per-task tables into `adaptivity_tasks.md`, for Howie, gitignored; a held-out batch with run index 1 or 2 and no lock is analysed with a warning and a process stamp, unless `--runs 1`)
- Lock the confirmatory data (analysis plan §2): `python -m clinforma.eval.lock results/eval/<name> [--reference-check <folder written by scripts/reference_check.py>] [--now ISO-TIME] [--leave-unscored]` (it locks when every cell with a run index below 3 is settled and the reference check is closed, and on Dec 12, 23:59 New York time at the latest: a later lock is recorded at that time and leaves out the attempts that ended after it; after that time an unscored cell makes it wait for `--score-unscored` unless `--leave-unscored`). It writes `lock.json` and a note in `attempts.jsonl`; from then on a run, rerun or scoring in the folder warns and is stamped `after_lock` (outside the confirmatory data, like the attempts that ended after the time of the lock), and every table uses the run indices below R without them
- Slide values, charts and tables (after the formal run, on the folder `fullscore apply` wrote, once `confirm --interim`, `describe` and `errors` have run on it): `python -m clinforma.eval.slides results/eval/heldout-rev6a-full --seconds-from results/eval/heldout-rev3-full` (the fill sheet) and the same with `--into docs/slides/project/slides` (the Dec 7 deck shows the final systems only, Howie's decisions of Dec 5 and Dec 6, so it holds no prefixed key; since Dec 6 each result slide holds one sentence worded from the counts, a `find.*` key, and one chart, and the four claims with their intervals, splits and tests are in the fill sheet only, for the report and for questions; a folder whose adaptive runs replay another batch's model calls from the cache has no measured time, and `--seconds-from <that batch>` gives each such run the time of the run it replays, else the slides are refused; `--version KEY=FOLDER` still fills a key `KEY:<key>` from another folder of the same tasks; the plan is `docs/slides_outline.md`; `--into` takes a folder only when its name, the task set of every row and `fullscore.json` all say held-out; `--allow-dev` writes a development batch into a copy of the deck, and `--demo-preview` lets a held-out folder not scored on the full data through, both with a red line on every slide; inputs that the folder's rows do not give are refused with the command that remakes them)
- Case study of one run (the cases follow analysis plan §13): `python -m clinforma.eval.case_study results/runs/<run_id> --batch results/eval/heldout-full [--out docs/case_studies/<name>.md] [--details]` (status and audit line come from the run's row in the batch, on the data it was scored on; without `--batch`, or on a folder not scored on the full data, it is a demo preview and says so; before the lock a held-out folder with run index 1 or 2 is refused; for a held-out batch the first line says it is for Howie)
- Downstream (configs here; labels and MEDS-Tab on the credentialed machine): `python -m clinforma.downstream {export,labels,summarize}` and `bash scripts/downstream/run_meds_tab.sh <MEDS_ROOT> <WORK>` (see `scripts/downstream/README.md`)
- Full MEDS build on C2B2 (guarded, no download; needs the ontology cache, see PROGRESS Gotchas): `sbatch --export=ALL,NAME=mimiciv_full,RAW=$C/raw/mimiciv_3.1,KEY=dataset $C/code/current/scripts/downstream/c2b2/jobs/build_meds.sbatch`; aggregate summary of a MEDS folder: `python scripts/downstream/c2b2/meds_summary.py <root> [--compare <other root>]`
- MCP server: `python -m clinforma.mcp_server`
- Demo: `streamlit run demo/app.py` (offline replay of a saved run: `streamlit run demo/app.py -- --replay demo/replays/hf_adaptive_final`; save a run for replay: `python -m clinforma.live save results/runs/<run_id> demo/replays/<name>`)
- Before any demo: `python scripts/preflight.py` (`--no-llm` skips the live model call)

## Gotchas (verified)

- **mcp 2.3.0**
  - Server: `from mcp.server.mcpserver import MCPServer`. The module `mcp.server.fastmcp` no longer exists.
  - Client: `mcp.client.stdio.stdio_client` and `mcp.ClientSession`.
  - Most online tutorials still show 1.x code.
- **ACES**
  - `and()` and `or()` cannot be nested inside one `expr`. Define an intermediate derived predicate instead.
  - `TaskExtractorConfig.load(config_path, predicates_path=...)` fills the `???` placeholders in MEDS-DEV task configs.
  - The Python API returns `index_timestamp`; rename it to `prediction_time`.
- **ACES boundaries**
  - The target window's `end_inclusive` decides whether a readmission on day 30 is labelled 1 or 0.
  - A patient whose record ends early is silently labelled 0, unless a window requires events after the target window.
- **Version pins**
  - `es-aces==0.8.2` and `mcp==2.3.0`.
  - `meds-tab==0.4.3`; 0.6.0 is untested.
  - Use one `MIMIC_IV_MEDS` version for both the demo data and the full data.
  - Python must be below 3.14.
