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
   - Never tune prompts or code against held-out results. Develop only on `eval/tasks/dev/`.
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
- Evaluate: `python experiments/evaluate.py --config experiments/config.yaml` (held-out: add `--name heldout --task-set heldout`; rebuild the table and figures: `--table results/eval/<name>`). The same command resumes: a cell that ended on an infrastructure failure is run again (at most 3 attempts in which the provider answered, 6 in all), and every attempt is logged in `results/eval/<name>/attempts.jsonl`. Exit codes: 0 done, 1 cells left, 2 provider unavailable (resume after `python scripts/preflight.py` gets a live reply), 3 refused (a held-out provenance check failed, `--force` on held-out, another task set for a held-out folder, or another runner on the folder). Once a held-out batch is extended (`--runs 3`), its sessions build and print no report (`--no-report` does the same anywhere) and `--table` is refused; build the tables with `--table results/eval/<name> --after-lock` after the lock. Under the table, `table.md` says how many planned cells have no score row. A run that ended but was not scored is never run again: `--score-unscored results/eval/<name>` scores its saved state.
- Ablation of the adaptive system (no answers; only after the formal held-out batch): `python experiments/evaluate.py --config experiments/ablation.yaml`
- Simulated-user spot-check sample (brief §5.5): `python scripts/sample_questions.py results/eval/<name>`
- Error analysis (one category per wrong run, from the decision points of its failing hidden patients): `python -m clinforma.eval.errors results/eval/<name> [--per-run] [--allow-missing]` (writes `error_analysis.md` and `error_analysis.jsonl` into the batch folder; `errors.jsonl` there is the batch runner's crash log and is never touched; held-out batches print counts only; it stops when a wrong run has no saved state, unless `--allow-missing` counts those runs as `no_saved_state`)
- Rescore a batch from its saved runs with the current scorer and task folders (no LLM calls; the source batch is never written to): `python -m clinforma.eval.rescore results/eval/<name> --out results/eval/<name>-<tag>` (`--task-root DIR` takes the task folders from `DIR/<task_id>`; `--same-minute-free` leaves demo subjects with a discharge and an admission in the same minute out of the demo comparison; `--only-labels LABEL ...` keeps only those system labels; the batch runner's `attempts.jsonl` and crash log `errors.jsonl` are copied along, and `rescore.json` counts the runs they name that have no score row; held-out batches print counts only)
- Slide values, charts and tables (after the formal run): `python -m clinforma.eval.slides results/eval/heldout --into docs/slides/project/slides`
- Downstream (configs here; labels and MEDS-Tab on the credentialed machine): `python -m clinforma.downstream {export,labels,summarize}` and `bash scripts/downstream/run_meds_tab.sh <MEDS_ROOT> <WORK>` (see `scripts/downstream/README.md`)
- Full MEDS build on C2B2 (guarded, no download; needs the ontology cache, see PROGRESS Gotchas): `sbatch --export=ALL,NAME=mimiciv_full,RAW=$C/raw/mimiciv_3.1,KEY=dataset $C/code/current/scripts/downstream/c2b2/jobs/build_meds.sbatch`; aggregate summary of a MEDS folder: `python scripts/downstream/c2b2/meds_summary.py <root> [--compare <other root>]`
- MCP server: `python -m clinforma.mcp_server`
- Demo: `streamlit run demo/app.py` (offline replay of a saved run: `streamlit run demo/app.py -- --replay demo/replays/hf_adaptive`; save a run for replay: `python -m clinforma.live save results/runs/<run_id> demo/replays/<name>`)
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
