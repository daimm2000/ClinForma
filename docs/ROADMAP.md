# ClinForma roadmap, Dec 4 to Dec 15

Written on Fri Dec 4, 2026 (02:20 EST) by the planning session, at Howie's request, for the sessions that
carry the work out. It says what is decided, where things stand, what to do in which order, how to tell
that a step is done, and when to stop and ask.

- `docs/PROGRESS.md` stays the log: status, decisions, gotchas. This file is the plan. Update the state
  table (§2) and tick the packages (§4) as they close; record decisions in PROGRESS as before.
- The analysis plan (`docs/analysis_plan.md` on branch `analysis-plan`) is the authority on outcomes,
  tests, dates and wording. Where this file and the plan differ, the plan wins.
- This file holds process only: no development result, no prompt text, nothing about how the systems
  behave. Keep it that way while the task-authoring session can read the main tree.

Paths used below: `MAIN=/Users/gin/Desktop/COMSE6998/ClinForma/ClinForma`,
`WT=/private/tmp/claude-501/s/524972695661/scratchpad/wt` (git worktrees; if the scratchpad was cleared,
recreate one with `git -C $MAIN worktree prune && git -C $MAIN worktree add <dir> <branch>`),
`C=/groups/mm6677_gp/hg2817/clinforma` on `ssh c2b2`, `OUT=/Users/gin/Desktop/COMSE6998/ClinForma` (files
for Howie that are not part of the repo).

## 1. Decisions in force

1. **Results are reported on full MIMIC-IV, never on the demo** (Howie, Dec 4). A run is correct when its
   final config gives the reference's rows on full MIMIC-IV 3.1 and the expected rows on every hidden
   patient (plan §3). The systems still see only the public demo. A demo-based status may appear in one
   table only, the one that sets it beside the full-data status (plan §11).
2. **The full data are built on C2B2 with `MIMIC_IV_MEDS` 0.5.0**, the demo's version (Howie, Dec 4). The
   older builds (0.0.6 on the group share; 0.2.0 in Howie's other project and on T7) write codes
   differently and are not used.
3. **Hard rule 1 as Howie amended it on Dec 4:** Claude Code connects to C2B2 and submits the full-data
   and compute-heavy jobs itself; small tests run locally. It reads only the status files that `guard.py`
   writes and aggregate outputs. Every other part of rule 1 stands (§6).
4. **No floor on demo rows for the held-out tasks.** Instead each reference's size on the full data is
   reported before run 0 (W5).
5. **The analysis plan's choices are the defaults** (Howie was asked on Dec 4 and did not object). A
   change is allowed at any time (item 9); it gets an entry in plan §16 with its date, its reason and the
   results that had been seen, and a line to Howie. A change made after the data it concerns exist is
   labelled exploratory.
6. **Run 0 uses the three systems as tagged `system-freeze`** (`claude-sonnet-5-5`, effort low). After
   run 0 they may be revised (item 9).
7. **Who does what** (Howie, Dec 4): the strongest model plans, reviews and decides; Opus implements.
   Details in §9.
8. **When Howie has decided something, carry it out.** Do not ask him to choose again, and do not
   announce a different course. If a decision has a cost he may not have seen, state the cost once, in one
   line, and go on with what he decided.
9. **No rigid freeze** (Howie, Dec 4). The first attempt is rarely the last; revisions and exploration
   after the results are expected, and good results and sound conclusions come first. `eval-freeze` only
   records the code that scores run 0 first. The evaluation code may change at any time, and the systems
   after run 0. Each change is logged (date, reason, which results had been seen), saved runs are
   rescored, and the report labels each number by the version that produced it. Kept: hard rule 1, and
   run 0 as a clean first look (this session reads no held-out task or reference output before run 0 is
   scored), because a system revised on held-out results has no held-out result of its own.
10. **Auditor v2 is an exploratory extra arm, never a change to run 0** (Howie approved, Dec 4). Its
   inclusion rule was fixed before any validation result (PROGRESS, Decisions, "Auditor v2"); run 0
   never waits for it (W7a).
11. **No knowledge graph before run 0** (Dec 4). Michelle's graph is evaluated after the talk, behind a
   flag, on fresh tasks (PROGRESS, Decisions).

## 2. State (update this table)

| Thing | State on Dec 4, 19:47 | Where |
|---|---|---|
| Systems | as run 0 will use them (revisions after run 0 allowed, §1 item 9) | tag `system-freeze` |
| Authoring kit | final at `d546941`; no kit file changes before `heldout-freeze` | main |
| Held-out set | **frozen again** Dec 4, 19:34, after W5's correction: commit `8f19e09`, tag `heldout-freeze-2`, `MANIFEST.sha256` sha256 `f2241e5054fb85d52cabcb4b19eacdc2954829bae4f64a5bc2971d317afae4c9` (177 lines), 15 task folders, kit `d546941`. First frozen Dec 4, about 17:20, after an independent review inside the authoring session (W4 as changed): commit `0b0854a`, tag `heldout-freeze` (kept), sha256 `0aa9326406df…` (175 lines) | main, `eval/tasks/heldout/` (not read by this session before run 0 is scored) |
| Analysis plan | amended on Dec 4 for full-data scoring, two clarifications of §9, no rigid freeze, the check against the proposal (the research question in two halves; when the adaptive graph helps), and at the freeze the independent review of the held-out set and the auditor v2 arm with its inclusion rule (§12, §16), then the v2 verdict (§16, Dec 4, 18:25), the held-out correction and Howie's choice A (§16, Dec 4, 19:35 and 19:45); sha256 `b1d347d2db8f25a0472f9298adfca55eb7dd3f14de93f5209555557d75832c1f` | main (merged at `108a166`) |
| Evaluation code | **`eval-int`** (pushed): `eval-d` + `eval-b` (`fd8f49c`, with its review's fixes) + `full-score` + main, and `eval/fulldata.py` (the guard of W2c.1). W2c ran as one workflow (Dec 4, 02:45 to 06:10: packages A, B, C each implemented, reviewed and fixed) and is merged into `eval-int` with its 13 cross-package follow-ups: **`0981408`**, pushed, 997 tests pass. W2 done. W3 passed on it (Dec 4, 08:10). W6's merges tried on a copy of main: no conflict **Dec 4, afternoon:** item 14 (A-1 closed) merged: **`22f96f5`**, pushed, 1008 tests pass. G1 run with Opus (Fable has no quota today): 6 reviewers by area, 68 findings, 19 checked by 6 verifiers (none refuted; 3 still important, none of which changes what run 0 records; 2 runner items, rare but cheap, are to be fixed before run 0, and the small-count identity before W5). Fixes on branches `g1-runner`, `g1-analysis`, `g1-refcheck`, `g1-fullscore` and `adaptivity` (when the adaptive graph helps), each reviewed before it is merged. Dec 4, 16:40: `g1-fullscore` done (`65fbe50`, 1060 passed from a neutral path); round 2 of the other four running. |
| Auditor v2 | design "go" (Dec 4, 16:50); inclusion rule fixed before validation; benched Dec 4, 18:03-18:15: **I1-I5 hold**; tag `audit-v2-freeze` (`e59aa69`) pushed 18:24, before run 0; joins; runs when its held-out runner exists, planned Dec 5 (Howie's choice A; W7a step 4); V5 done (PROGRESS) | branch `audit-v2` (pushed), `$WT/audit-v2` |
| Full data | **built and accepted** (W1): MIMIC-IV 3.1 with ETL 0.5.0, 366 shards (292 train, 37 tuning, 37 held-out), 364,627 subjects, 884,254,435 events, 150,331 codes, 4.5 GB. The raw upload was deleted after W3 (Dec 4, 05:38; the source is on T7) | `$C/data/mimiciv_full`, `$C/status/summary-mimiciv_full.json` |
| Demo app, deck, report skeleton, downstream scripts | as in PROGRESS (M9 to M11) | main |

## 3. Critical path

The chain that decides whether the talk has results: **held-out freeze (Howie and the authoring session)
→ `eval-freeze` → run 0 → full-data scoring on the cluster → slides.** Everything else yields to it.
W1 to W3 must be finished before the held-out freeze arrives, so that `eval-freeze` then takes minutes.

| Latest time (EST) | What | Who |
|---|---|---|
| done Dec 4, 02:11 | W1: full build accepted | session |
| done Dec 4 | the held-out messages pasted into the authoring session | Howie |
| Fri Dec 4, night | W2: integration branch green. W3: rehearsal on a dev batch passed (done: W2 at 08:00, `eval-int` `0981408`; W3 at 05:35 and again at 08:10 on that code) | session |
| done Dec 4, about 17:20 | independent review of the held-out set; `heldout-freeze` | authoring session |
| Fri Dec 4, night (latest Sat Dec 5, 16:00) | G1's fixes merged; W5: the references on the full data (counts here, the table to Howie); `eval-freeze` | session |
| Sat Dec 5, 12:00 | auditor v2 tagged and its inclusion rule decided, or out of run 0 (W7a): done Dec 4, 18:25 (joins) | session |
| Fri Dec 4, night, if `/usage` allows (latest Sun Dec 6, 10:00) | W7: run 0 started | session |
| Sun Dec 6, 15:00 | run 0 scored on the full data; interim analysis | session |
| Sun Dec 6, 20:00 | slides filled and republished (G2); two rehearsals; backup video | session, Howie |
| Mon Dec 7, 09:00 | lock of the talk data (plan §2) | fixed |
| Mon Dec 7, 15:00 | talk and live demo; preflight at 14:30 | Howie |
| ~~Mon Dec 7, evening~~ | W9 dropped (Howie, Dec 5): no runs 1 and 2 of the frozen systems; run 0 is their only run (PROGRESS Decisions 12-05) | — |
| Wed Dec 9, 23:59 | reference check closed (plan §13) | Howie |
| every cell settled and the check closed (latest Sat Dec 12, 23:59) | lock of the confirmatory data; W11 | session |
| Fri Dec 11 | W12: downstream models done, or reported as not done | session |
| Sun Dec 13 | report complete (G3) | session |
| Mon Dec 14 | submit the report and the repo (due Dec 15) | Howie |

## 4. Work packages

Each package has an owner (the working session unless Howie is named), steps, a done-when line and, where
it matters, a stop-if line. Flags marked *(to build)* do not exist yet; pick the name, record it in
`CLAUDE.md` under Commands.

### W1. Full build and its acceptance (done Dec 4, 02:11)

- Job 1962400 (`scripts/downstream/c2b2/jobs/build_meds.sbatch`, `NAME=mimiciv_full`, `KEY=dataset`,
  48 CPUs, 256 GB, 8 workers) built on the node's local scratch and copied the result to
  `$C/data/mimiciv_full`. The three status files show exit code 0; the summary is in the state table;
  `metadata/dataset.json` records the enrichment as done. A build of the public demo with the same script
  (job 1962433, 37 s) gives the local demo's numbers exactly: 1,025,796 events, 11,292 codes.
- The heavy stages took about 12 minutes. The last stage (`sumeds_enrich`, which only adds ontology
  columns to `metadata/codes.parquet`) fetches files from GitHub; compute nodes have no internet, so it
  stalled until the files were put into the cache it reads: `~/.cache/sumeds/ontologies` on the cluster,
  397 files, filled on a machine with internet by `suMEDS-enrich --prefetch`, copied over, and checked
  there with `suMEDS-enrich --prefetch --offline`. A rebuild needs that cache and about 15 minutes.
- **What the two code tables show** (code strings only): 11,196 of the demo's 11,292 codes occur in the
  full data. The other 96 are spellings that only the demo has: the unit of all 39 fluid-output items and
  of 54 infusion-amount items (`ml` in the demo, `mL` in the full data), two `LANGUAGE//` values and
  `TRANSFER_TO//discharge//UNK`. The full data also hold results without a unit (`UNK`, `N/A`) for about
  one lab item in nine. The message for the authoring session carries these facts (its step 3e), and the
  plan lists them as a limit (§17). A config that copies such a spelling from the demo selects nothing on
  the full data: W3 and W5 are where this would show.
- To rebuild after a failure: read the status file only (exception type and frames). Memory:
  `--mem=512G`, `WORKERS=4`. Time: a longer `--time`. Anything else: reproduce with the public demo,
  whose log may be read.
- Done Dec 4, 05:38, after W3: `$C/raw/mimiciv_3.1` and `$C/data/mimiciv_demo_buildtest` deleted (the source is on
  T7). A rebuild would need the raw files uploaded again.

### W2. One integration branch, `eval-int`

a. Done Dec 4: the review fixes on `eval-b` are committed (`fd8f49c`).
b. Done Dec 4, 02:25 (`5b4d813`, then `34c6c6e`): `git -C $MAIN worktree add $WT/int -b eval-int eval-d`, then merge `eval-b`, then `full-score`.
   Resolve conflicts in favour of the plan's text. Full suite green. Push `eval-int` (the other topic
   branches stay local and are deleted at W14).
c. What the plan needs and the code does not have yet. All of it lands before `eval-freeze`, each with
   tests:
   1. **No demo-based result can reach a table by accident.** `confirm`, `coverage`, `describe`,
      `errors`, `slides`, `report`, `figures` and `case_study` refuse a held-out batch folder that has no
      `fullscore.json`, and name the command that makes one. A flag *(to build, e.g. `--demo-preview`)*
      lets them run and stamps every output "demo preview, not a result".
   2. `fullscore export` also takes each task's `alternatives/<K>.yaml`; `compare` says which
      alternatives a config's rows equal; `apply` writes it to the row; `coverage` uses it for the
      full-data condition of S2a (plan §8).
   3. `fullscore` in a references-only mode *(to build)*: reference, second reference and alternatives of
      every task in a task root, no batch needed. Per reference: rows, subjects, positives, the same per
      split, the number of S1 spans, and whether the two references' rows are equal (W5; plan §11).
   4. `describe`: the table "demo preview against the full data" and the table "overlap on the full
      data" (plan §11). Indices leave the cluster rounded down to three decimals.
   5. `errors`: a category for a run that passes every hidden patient and differs on the full data.
   6. **The lock** (plan §2 as amended): one command *(to build)* checks that every cell with a run index
      below 3 is settled and the reference check is closed, or that Dec 12, 23:59 has passed; it writes
      the time to the batch folder and to the attempt log. The non-interim `confirm` and the table of an
      extended batch (`evaluate.py --table … --after-lock` on `eval-b`) require that record.
   7. A scoring job that stops for memory or time is repeated once with four times both; a config that
      stops again counts as not running (plan §9).
   8. One definition of the clarification measure everywhere: `confirm` and `describe` must give the same
      number on one fixture (today one averages per task, the other per run). Follow plan §3 and §6.
   9. Wording (plan §14): docstrings in `describe.py` and `report.py` that still say "demo"; "clarification
      recall" in `docs/slides/project/slides/*.html`, `docs/report/sections/*.tex` and
      `docs/report/outline.md`.
   10. `CLAUDE.md`, Commands: every new command.
   Suggested split into three parallel Opus agents with disjoint files, each in its own worktree branched
   from `eval-int`: (A) `fullscore.py` and the job scripts: items 2, 3, 7; (B) `confirm.py`,
   `coverage.py`, `describe.py`: items 1, 4, 6, 8; (C) `errors.py`, `slides.py`, `report.py`, deck and
   report text: items 5, 9. Read each diff before merging it.
   Done Dec 4, 08:00: merged into `eval-int` `0981408` with the 13 cross-package items the packages' reviews
   left, and item 10 (PROGRESS, Decisions). Howie said yes to the two items that waited for him (Dec 4): the deny
   rules for `results/eval/heldout-refs/` are in `.claude/settings.json`; the leftover small-count channels of the
   scores are being closed on `w2c-int` (item 14), with a plan §16 entry.
d. After `eval-freeze`, needed by Dec 8: the reference check on the full data (plan §13 and §16): the
   trigger from the digests in `fullscore.json`, the item that shows two configs side by side, and S3
   scoring by digest.
- **Done when** the suite is green on `eval-int`, the saved development rows are reproduced by
  `rescore` apart from new fields, and W3 has passed on this branch.

### W3. Rehearsal on the cluster with a development batch (passed Dec 4, 05:35; again on `0981408`, 08:10)

Purpose: prove the whole scoring path before any held-out run, time it, and see how a demo-based status
relates to the full-data status. Needs W1 and W2b (not W2c).

1. Local, in `$WT/int`: `python -m clinforma.eval.rescore results/eval/<dev batch>`; then
   `python -m clinforma.eval.fullscore export results/eval/<dev batch> --out <dir> --runs <n>`.
2. `bash scripts/downstream/c2b2/sync_code.sh` from `$WT/int` (it ships `git archive HEAD` of the
   checkout it runs in); `rsync` the export folder (configs and a manifest, no data) to
   `$C/work/fullscore/<name>/`.
3. Cluster: `fullscore_labels.sbatch` as an array over config slices with
   `--export=ALL,NAME=…,EXPORT_DIR=…,MEDS_ROOT=$C/data/mimiciv_full`, then `fullscore_compare.sbatch`
   with `--dependency=afterok:<array id>`. Wait with one background command that ends when the job
   leaves the queue; never a polling loop.
4. Local: copy back the one aggregate file that `compare` wrote, then
   `python -m clinforma.eval.fullscore apply results/eval/<dev batch> --scores <file> --out results/eval/<dev batch>-full`,
   then `coverage`, `confirm --interim` and `describe` on the new folder.
5. Record in PROGRESS: wall time per step, the number of configs, and the development cross-table.
   Development numbers go to PROGRESS and to Howie, never to the real slides.
- **Done when** all five steps ran from a clean checkout of `eval-int` and the timing says run 0 can be
  scored in under two hours.
- **Stop and tell Howie** (with the cross-table and the overlap table) if a development reference does
  not run on the full data, or if more than half of the development runs that the demo calls correct are
  not correct on the full data. Change no system file. He decides whether to go on as planned.
- Dec 4, 05:35: passed on `eval-int` `1d48512` with dev-m8f (22 configs, 366 shards); each cluster job took
  about a minute, each local step seconds; the stop rule was not met (PROGRESS, Decisions). After the W2c
  merge, repeat steps 1 to 4 on `eval-int` (G1 asks for W3 on the code that will score run 0), and submit
  `compare` with `--kill-on-invalid-dep=yes`: under `afterok` a failed array leaves it pending for ever.
- Dec 4, 08:10: passed again on `eval-int` `0981408`, with W5's references-only mode on the dev tasks; about
  3.5 minutes on the cluster from submission to both scores files.

### W4. Held-out round and freeze (Howie and the authoring session; this session prepares)

**Done Dec 4, about 17:20, as changed.** Howie did not read the tasks (step 2) (Dec 7: Howie says there was a human
review; PROGRESS, Decisions, Dec 7). An independent review inside
the authoring session replaced his reading (three fresh-context reviewer subagents, each blocker verified by a
fresh subagent, the checks run again), then the freeze (`$OUT/heldout_review_and_freeze_message.md`). Howie
relayed five lines: commit `0b0854a`, manifest sha256 and 175 lines, 15 task folders, kit `d546941`,
check_frozen = check_after: yes. Checked with git (PROGRESS, M6). The steps below are the original plan.

1. Howie pastes `$OUT/heldout_message_2026-12-04_full_data.md` into the authoring session
   (`pbcopy < …`). He does not say "freeze".
2. The session works and stops. Howie reads `review.md` and `AUTHORING_LOG.md` in
   `../ClinForma-heldout/` and tells this session "审完了", or what must change.
3. Done Dec 4, 03:00: `$OUT/heldout_freeze_message.md`. Its copy and manifest commands were run on a
   copy of the development tasks and the manifest passed `provenance.verify_manifest` (41 files; a changed
   file is caught). Two things learned: `rsync -a H*/ dest/` (slash at the end) would pour every task's
   files into one folder, so the message copies `./H[0-9][0-9]`; and main has no `provenance.py` before
   `eval-freeze`, so the authoring session checks with `shasum -c`, and the runner's own check is the
   dry run of W6. **From Howie's "审完了" until he relays the four facts, push nothing to main**: a push
   in between would make the authoring session's push fail after it has tagged.
4. The authoring session copies the tasks into `eval/tasks/heldout/`, writes `MANIFEST.sha256`, commits
   only that path, tags `heldout-freeze` and pushes. Howie relays four facts: commit, manifest sha256,
   number of files, kit commit.
- This session never reads, lists or prints anything under `eval/tasks/heldout/` or
  `../ClinForma-heldout/`, and never contacts the authoring session. From the freeze on, no git command
  that prints those files.
- **Done when** the tag `heldout-freeze` is on origin and the four facts are in PROGRESS.

### W5. The references on the full data, before run 0

1. Export references, second references and alternatives of the frozen set with the references-only
   mode (W2c.3); run `labels` and `compare` on the cluster.
2. The terminal shows counts only: how many references ran, how many have no rows, how many have one
   label only, on how many tasks the two references differ. The per-task table goes to a file for Howie
   (`results/eval/heldout-refs/`); this session reads it only after run 0 is scored. Deny rules in
   `.claude/settings.json` enforce this; they are removed after run 0 is scored.
3. Run the other task checks of plan §11 (they print counts only).
- **Stop and tell Howie** if a reference does not run, has no rows or one label only, or if two
  references differ on the full data. Before the batch such a defect is corrected by the authoring session
  from aggregate numbers that Howie relays; the set is frozen again under a new tag; plan §16 records it
  (plan §13).
- Dec 4: the first check (17:47-18:05) found one task whose two references differ, also under S1. The
  authoring session corrected it (one hidden patient added, the reference kept) and froze the set again
  under `heldout-freeze-2` (19:34). W5 again: the 15 references, 15 second references and 24 alternatives all ran, no reference has no rows or one label only, and only that task's two references still differ (also under S1), as expected: neither reference changed, and the difference is now settled for the reference and recorded.
- **Done when** the counts show no defect; then go on (gates never block, §1 item 9). Howie reads the table
  when he can.

### W6. `eval-freeze`

1. After `heldout-freeze`: in `$MAIN`, `git pull --rebase -q`, merge `analysis-plan`, merge `eval-int`.
   Check `shasum -a 256 docs/analysis_plan.md` against §2 of this file.
2. Full suite; `python experiments/evaluate.py --dry-run --name heldout --task-set heldout` (expect the
   line that the task manifest is verified); `python scripts/preflight.py`; the demo smoke test; one small
   live development batch end to end.
3. Gate G1 (§5).
4. `git tag eval-freeze && git push origin main eval-freeze`. Record the commit in PROGRESS. The tag
   records the code that scores run 0 first; it is not a lock (§1 item 9).
- Tried Dec 4, 08:15 on a throwaway copy of main (`cba9bb7`): both merges without conflict, the plan's hash as
  recorded, 997 passed, system and kit paths unchanged.
- From here the evaluation code changes only through plan §13 ("Defects in the evaluation code") and an
  entry in §16.

### W7. Run 0 and its scoring

1. Before: tags `system-freeze`, `heldout-freeze`, `eval-freeze` present; `git status` clean;
   `claude --version` recorded in PROGRESS; automatic CLI updates off until the confirmatory lock (tell
   Howie not to update either); `python scripts/preflight.py` gets a live reply.
2. `python experiments/evaluate.py --config experiments/config.yaml --name heldout --task-set heldout`,
   in the background. It prints only how many cells are settled. While it runs, start no subagent and
   keep this session quiet: the batch and the session draw on the same Claude plan.
3. If it stops (two infrastructure failures in a row): preflight until a live reply, then the same
   command. Nobody stops a run by hand, and no run is repeated for its outcome (plan §9).
4. Scoring, as rehearsed in W3: `fullscore export … --runs 1`, cluster, `apply` to
   `results/eval/heldout-full`. Then `coverage`, `confirm --interim`, `describe`, `errors` on that folder.
5. Commit the attempt log, the aggregate files and the tables. Never a file with patient rows.
- **Done when** `results/eval/heldout-full/` holds the interim tables and the commit is pushed.
- If the full-data scoring is not finished on Mon Dec 7 at 09:00, the talk shows no correctness result
  (plan §3): method, live demo, and what was measured without the full data (tokens, questions, time).

### W7a. Auditor v2, an exploratory extra arm (§1 item 10)

1. One Opus agent builds it on branch `audit-v2` (from `eval-int` `22f96f5`), off by default, and benches it
   on the 8 dev-m8f adaptive runs with a copy of the cache (never main's or run 0's), within its token cap.
2. It tags `audit-v2-freeze` and evaluates the inclusion rule on the tagged commit; the decision and the
   bench summary go into PROGRESS and plan §16 before this session opens any run-0 output.
3. The bench and run 0 never run at once. When run 0 is otherwise ready, it starts; the agent gets
   "STOP: run 0" and v2 stays out of run 0, unless the bench is already running and needs at most about one
   more hour (then run 0 starts after it). Hard stop Dec 5, 12:00.
4. If the rule holds (it does): as soon as its held-out runner exists, planned Dec 5 (Howie's choice A, plan §16),
   merge `audit-v2`, add the runner (`run.py --auditor v2`, an `evaluate.py` entry), run the arm paired with
   run 0's adaptive runs through run 0's cache, before the Dec 12 lock; score changed configs on the full data.
- **Done when** the rule's verdict is logged, or v2 is out of run 0 and W3 is reported as a limitation. Steps 1-3 done Dec 4,
  18:25: I1-I5 hold, tag pushed, verdict in PROGRESS and plan §16. Step 4 after the talk.

### W8. Talk and demo (Dec 7, 15:00 to 15:15)

1. Deck source `docs/slides/project/`: the evaluation slide now says that the systems see 100 public
   patients and are scored on full MIMIC-IV plus the hidden patients; the limits slide names strict
   equality and the overlap table.
2. `python -m clinforma.eval.slides results/eval/heldout-full --version rev1=results/eval/heldout-rev1-full
   --version rev2=results/eval/heldout-rev2-full --version rev3=results/eval/heldout-rev3-full --into
   docs/slides/project/slides` (Dec 5: run 0 and the three revisions, labelled post-hoc; one run per task; no
   held-out case on the slides, the cases of plan §13 go to the report); republish the deck (slug
   `f030a051-e215-4c4a-9167-1c21ccd45995`: list its files first, then publish in patch mode).
3. Gate G2 (§5).
4. `docs/demo_runbook.md`: only the heart-failure 30-day readmission example; replay as the fallback.
   Remind Howie: backup video, two rehearsals, preflight 30 minutes before. Tag `demo-dec7`.

### W9. Extension and ablation (from Dec 7, evening)

- **Extension dropped** (Howie, Dec 5: "与其浪费 token 跑，不如花 token 和时间在修订和项目精进与优化上"; PROGRESS
  Decisions 12-05). Run 0 is the only run of the systems as tagged `system-freeze`, and its interim analysis
  (`confirm --interim`, run 1 of 3) is their final analysis, reported as one run. The quota goes to the
  revisions after run 0 (rev1, r2, r3), each run on the held-out set and scored on the full data, and labelled
  post-hoc: a system revised on held-out results has no held-out result of its own.
- `python experiments/evaluate.py --config experiments/ablation.yaml` after run 0. Its runs are scored on
  the full data in the same pass as W11.

### W10. Work on run 0 that the plan schedules for Dec 7 to 9 (plan §13)

Failure classes and reruns; S1; the reference check (W2d: items for Howie as A and B, his answers by
Dec 9, 23:59; without them S3 is not run and the report says so); the simulated-user spot-check (20
questions, default seed); error categories; cases.

### W11. Lock and confirmatory analysis

1. The lock command (W2c.6). Then full-data scoring for run indices 1 and 2 and for the ablation.
2. `confirm` (with `--s1`, `--s3` when it exists), `describe`, tables and figures, built once.
3. Gate G3 (§5) covers the numbers and the wording of the report.

### W12. Downstream experiment (plan §13; brief §5.7)

One task per type, chosen by the plan's rule from the references' label counts alone. XGBoost and RETAIN
(PROGRESS, Decisions of Dec 3) on the cluster. Florent's private code stays in the scratchpad or on C2B2
and is never committed; Howie asks Florent about citing by Dec 8. If time runs short this drops to one
task (brief §6); if nothing is done by Dec 11 the report says "not done".

### W13. Report (ACM `sigconf`, body at most 8 pages; `docs/report/`)

- Dec 8 to 10: everything that does not need the confirmatory numbers. New since the outline: scoring on
  the full data; the deviations from the proposal (correctness on full MIMIC-IV instead of the demo;
  test-set separation by an isolated session instead of a second teammate's check); the limits of plan
  §17; the AI-use statement.
- After the lock: results and discussion from `confirm` and `describe` only; every entry of plan §16 in a
  "deviations from the plan" paragraph.
- Open with Howie: does the course want a contributions statement?

### W14. Repo and submission (by Mon Dec 14)

README tutorial on a clean clone again; `docs/` (architecture, task authoring, TA feedback response,
AI-use statement); `CLAUDE.md` commands accurate; stale branches deleted locally and on origin; `pytest -q`
green; remind Howie about the outputs stored in `ClinSQL_benchmarking/data_test.ipynb` (never open it);
after his go, delete `$C/work/fullscore/*/` row files and `$C/tmp` on the cluster.

## 5. Review gates

A gate is a short, bounded review by the strongest model available. Ask Howie before spending it. If he
says no, or the quota is gone, run the checklist yourself and send him what you found. Since Dec 4 a
gate blocks nothing (§1 item 9): it finds problems early, and what it finds is fixed when found and
logged. Only a finding that rescoring cannot repair (what the batch runner records) must be fixed before
run 0.

**G1, before `eval-freeze`** (Opus on Dec 4; Fable on Dec 5 if the quota allows). Input: the diff of `src/clinforma/eval/`, `experiments/` and `scripts/`
between `main` and `eval-int`, and the plan.
- The plan in the tree is byte-identical to the recorded hash.
- Every plan section that names code has code and a test: §3 outcomes on the full data, §5 and §6 with
  the plan's vectors, §8 S1 to S4 (S3 tooling is the one item allowed later), §9 classes, reruns and the
  scoring-job rule, §10 provenance, §11 tables and task checks, §12, §13 rules, §14 names.
- No path from a demo-based status to a results table (W2c.1 has a test).
- A held-out batch prints counts only until it is scored; nothing prints run index 1 or 2 before the lock.
- `git diff --stat system-freeze -- src/clinforma/agents src/clinforma/prompts src/clinforma/llm.py
  src/clinforma/orchestrator.py src/clinforma/state.py src/clinforma/audit.py src/clinforma/tools
  src/clinforma/spec.py` prints nothing. No kit file changed since `d546941`.
- Saved development rows reproduced; one live development batch and W3 passed on this code.

**G2, before the talk.** Input: `confirm --interim` output and the slide text.
- Every number on a slide was written by `clinforma.eval.slides` from `results/eval/heldout-rev4-full` (no
  `--version`; Howie's decisions of Dec 5 and Dec 6: the talk shows the final systems only, with the adaptive
  graph's last change), the time of a run from the runs it replays (`--seconds-from results/eval/heldout-rev3-full`).
- The slides say: one run per task; the closing slide's limits keep the clause that the tasks also guided the
  final fixes, so fresh tasks are needed. Verdict words are those of plan §14 as amended (§16, Dec 5, 21:00 and
  22:00). The number of tasks is shown.
- No development number, no demo-based correctness.

**G3, before submission.** Input: the outputs of `confirm` and `describe` on the locked batch, and the
report's results, discussion and limits.
- Numbers and verdict words come from those outputs; S1 to S4 and the statement on robustness are there;
  the demo-against-full table and the overlap table are there; every §16 entry and every §17 limit is in
  the report; the deviations from the proposal are stated as deviations.

## 6. Rules that bind every step

`CLAUDE.md` holds the hard rules. What this stretch adds or sharpens:

- **Full data.** Read only `$C/status/*.json` and the aggregate files the scoring writes. Never read
  `$C/logs/private` of a full-data job, row files under `$C/work`, or the data shards. Of a data folder
  only `metadata/dataset.json` is read directly. The code table (`metadata/codes.parquet`) may be
  compared with the demo's by a script that prints code strings and numbers of codes, never a number of
  patients or events per code. Treat NWICU and eICU the same way.
- **C2B2.** Light commands on the login node; work through `sbatch --account=mm6677_gp`. Write only under
  `$C`. Never write to, or read data from, `/groups/mm6677_gp/hg2817/meds-code-text` or
  `/groups/mm6677_gp/data`. The group share is 98% full: intermediates go to the node's local scratch.
- **Never run `srun --jobid=<id> --overlap` against a running job:** when that step ends, the cluster
  deletes the job's `/localscratch/$USER/<id>`. `ssh` from the login node to a compute node is refused.
  To see whether a job is alive, use `sstat -j <id>.batch --format=AveCPU,MaxRSS,MaxDiskWrite`.
- **Compute nodes have no internet.** Anything a job downloads must be in a cache on the share first.
- **Held-out separation** as in W4. Never tune anything against a held-out result.
- **Main tree.** While the authoring session may still work, change no `src/` file and no kit file in
  `$MAIN`; work in worktrees. Never `git add -A` (worktrees hold symlinks to data).
- **Git.** `git pull --rebase -q` before a push; no force-push; no history rewriting.
- **Slides** never carry a development number.
- **Do not contact Florent or the authoring session.** Howie relays.

## 7. Risks and what is already decided about them

| Risk | Response |
|---|---|
| The full build fails or stalls | W1. Fallback if C2B2 is unusable: Howie runs the same build and the scoring on his Mac from T7 with the scripts as they are (rule 1 as originally written) |
| C2B2 is down on Dec 6 | No copy of the built data on T7 (Howie, Dec 4). The scoring waits for the cluster; the last resort is a rebuild on Howie's Mac from the raw files on T7. If run 0 is not scored in time, the talk reports no correctness result (plan §3) |
| The held-out freeze is late | `eval-freeze` is prepared in advance, so run 0 can start within the hour. After Sun Dec 6, 12:00 the talk follows plan §2 (it gives the number of tasks that count) or shows no correctness result. Cutting tasks (brief §6) is Howie's decision and needs the authoring session |
| A usage limit stops the batch | W7 step 3. Start run 0 on Saturday evening so that Sunday is the reserve |
| A reference fails or is degenerate on the full data; two references differ | W5 |
| A config depends on a spelling that only the demo has (W1) | References: step 3e of the authoring message, then W5. Systems: as tagged for run 0; the effect is reported with the two tables of plan §11 and the limit of §17 |
| The full-data result is much lower than the demo preview | Report it as it is, with the two tables of plan §11. No system change, no rerun, no change to a reference outside S3 |
| The scoring is slow or the queue is long | `labels` resumes; fewer and larger array tasks; the `cpu` partition has nodes with 64 cores |
| The scratchpad is cleared | Branches live in `$MAIN/.git`; recreate the worktree. Commit often; `eval-int` is pushed |
| The live demo fails | Replay mode, then the backup video |
| The strongest model's quota runs out | The gates' checklists are in §5 and can be run by any session |

## 8. What only Howie can do

1. Done Dec 4: the held-out rounds, the independent review and the freeze (W4). Keep the authoring session:
   if W5 finds a defect, Howie relays a message that this session writes.
2. Before run 0 tonight: look at `/usage`; keep the laptop on and plugged in, lid open, while run 0 runs.
3. Answered Dec 4: no T7 copy of the built data (§7).
4. After W5: read the per-task table when convenient (W5 goes on unless the counts show a defect).
5. From run 0 to the lock: do not update the `claude` CLI.
6. Sun Dec 6: backup video, two rehearsals. Mon Dec 7: preflight at 14:30, the talk.
7. By Dec 8: ask Florent about citing. By Dec 9: the reference-check items, if any.
8. Before Dec 14: the contributions statement question; the stored outputs in
   `ClinSQL_benchmarking/data_test.ipynb`; read the report; submit.

## 9. Models and tokens

- Main loop and subagents: Opus. Mechanical subagents may use a smaller model.
- The strongest model only at the gates of §5, for a change to the analysis plan, or when a result
  contradicts an assumption of this file; one bounded agent each time, and Howie is asked first.
- No multi-agent workflows unless Howie asks. No polling loops: one background command that ends when the
  thing waited for ends.
- While a formal batch runs, no subagents (§4, W7).
