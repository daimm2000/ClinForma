# Downstream experiment (brief §5.7)

This experiment asks what a wrong label definition costs a model trained on full MIMIC-IV. Every
definition gets its own model: the reference config and each system's final config for a held-out task.
The train and tuning labels come from the definition. The held_out labels always come from the reference,
so every model is tested against the same correct labels.

Full MIMIC-IV is credentialed data. Howie runs steps 2–4 on a machine with access, outside Claude Code,
and no LLM is involved. The label files and models stay in a work folder on that machine, outside the
repository. Only the aggregate table from step 4 comes back.

## Before you start (credentialed machine)

1. Clone the repo and set up the main environment (`README.md`, Setup).
2. Set up the MEDS-Tab environment:
   `uv venv --python 3.13 .venv-tab && uv pip install --python .venv-tab/bin/python -r requirements-tab.txt`.
3. Build full MIMIC-IV in MEDS with the same ETL version as the demo, `MIMIC_IV_MEDS==0.5.0`
   (`data/README.md`). The dataset root holds `data/<split>/*.parquet` and `metadata/`.
4. Check free disk space. Each definition gets its own tabularized features.

## Steps

```bash
# 1. On the development Mac, after the formal run: export the configs for one held-out task (no data needed).
#    Pick 1–2 tasks with enough positives on full MIMIC-IV whose final configs differ between systems.
python -m clinforma.downstream export --batch results/eval/heldout --task <id> --out results/downstream/<id>
#    Commit results/downstream/<id>/ (configs and manifest only), then pull it on the credentialed machine.

# 2. Labels: ACES runs shard by shard for every definition (the main environment); --workers shards at a time.
python -m clinforma.downstream labels --meds-root <FULL_MEDS_ROOT> \
    --task-dir results/downstream/<id> --work <WORK>/<id> --workers 4

# 3. MEDS-Tab: code frequencies, tabularization and an XGBoost sweep (10 trials) per definition.
bash scripts/downstream/run_meds_tab.sh <FULL_MEDS_ROOT> <WORK>/<id> 10

# 4. The published table: keys, positives, prevalence, overlap with the reference, tuning and test AUC.
python -m clinforma.downstream summarize --work <WORK>/<id> --out results/downstream/<id>
```

`labels` and `summarize` print and write only the published table, withheld where a count is from 1 to 9
(below); the exact counts stay in `<WORK>/labels_summary.csv`. Never paste logs, label files or anything else
from `<WORK>` into Claude Code or any LLM. `labels` refuses a work folder inside the repository.

What the published table withholds (analysis plan §3: no count from 1 to 9 leaves the machine, nor anything that
gives one back or narrows it; the rule of the scores file below, review G1). Its counts are of unique (subject,
prediction time) keys, a key positive when any of its rows is: "Rows" is a definition's keys, and its rows with
duplicates are not written (beside its keys they would tell how many rows ACES emitted twice). Per definition the
table gives back, with the reference's row, the definition's positive and negative keys in the train split and
outside it, its subjects and its keys beyond one per subject, and the keys only it has, only the reference has, and
both have with the same label or another. A definition with any of these from 1 to 9 shows "withheld" in every
count and index (rows, subjects, positives, prevalence, train rows and prevalence, shared keys, Jaccard, label
agreement); when the reference has one, every definition does. The indices and AUCs are rounded down to three
decimals; a tuning AUC is withheld when the definition's tuning labels have 1 to 9 positive or negative rows, and
every test AUC when the reference's held_out labels do. `tests/test_downstream.py` checks the rule as an attacker
who knows it would, over grids of worlds, and shows that each part of it is needed. Open: that a definition is
withheld says that one of its counts, or one of the reference's, is from 1 to 9, but not which.

## What each step writes

| Path | Contents | Leaves the machine? |
|---|---|---|
| `results/downstream/<id>/configs/`, `manifest.json` | the ACES configs, and the run each came from | yes (step 1, no data) |
| `<WORK>/raw/<definition>/<split>/<shard>.parquet` | each definition's labels on every shard | no |
| `<WORK>/tasks/<definition>/<split>/<shard>.parquet` | MEDS-Tab label folders: train and tuning from the definition, held_out from the reference | no |
| `<WORK>/labels_summary.csv` | per definition, exact: its rows; its keys, subjects and positive keys, also in the train split; the keys the reference has too and those with the reference's label; the rows and positive rows of its tuning and held_out labels | never (step 4 publishes the table above) |
| `<WORK>/tab_<definition>/` | features, models, sweep results | no |
| `results/downstream/<id>/downstream.md`, `.csv` | the published table, withheld where a count is from 1 to 9 | yes |

Every count of the published table, and the overlap, is computed on unique (subject, prediction time) keys,
because ACES can emit duplicate rows. A key counts as positive if any of its rows is.

## Memory and time

- MIMIC_IV_MEDS 0.5.0 writes shards of 1,000 subjects (`n_subjects_per_shard: 1000` in its installed
  `event_configs.yaml`), so a full build has a few hundred shards.
- The ACES paper (Table 2) reports 3–6 minutes and 30–109 GB of RAM per task on a MIMIC-IV shard of about
  48k patients. A 1,000-subject shard needs a small fraction of that.
- Each worker loads one shard at a time, so start with `--workers 4` and watch the memory. The MEDS-Tab
  runtime on full MIMIC-IV is unknown (brief §10).

## Notes (meds-tab 0.4.3, checked against the installed source)

- Labels mirror the data shards: `<split>/<shard>.parquet`, with columns `subject_id`, `prediction_time`
  and `boolean_value`. Features are computed only at the label times, so each definition is tabularized
  separately.
- `meds-tab-tabularize-static` writes the filtered code list to the path it reads by default. With
  `do_overwrite=True` it deletes that input first. The script passes the shared code list as
  `input_code_metadata_fp` and never sets `do_overwrite`; it rebuilds `<WORK>/tab_<definition>/` on every
  run instead.
- The sweep also samples `min_code_inclusion_count` (10 to 1,000,000). A trial that keeps no codes scores
  AUC 0 and simply loses the sweep.
- Checked on Dec 3 on the public MIMIC-IV demo with a dev task: all four steps ran end to end (labels in
  2 s; MEDS-Tab in 46 s for five definitions with 2 trials each). With only 10 held-out patients, the demo's
  AUCs mean nothing.

# Full-data scoring

Decided Dec 4: the reported result comes from full MIMIC-IV; the demo stays a development preview. A run is
correct when its final config gives the same rows as the task's `reference.yaml` on full MIMIC-IV and the
expected rows on every hidden patient. `python -m clinforma.eval.fullscore` does it in four steps: two on the
development Mac without data, two on C2B2 through `guard.py` (`src/clinforma/eval/fullscore.py` documents every
field). No LLM is involved on the cluster. Claude Code submits the jobs and reads only the `guard.py` status
files and the aggregate outputs (the scores file and the repeat file below): never a private log, a row file or a
shard.

## Steps

```bash
# 1. Mac. The rows must record the hidden patients' result apart from the demo's (Score fields hidden_runs,
#    hidden_pass, pre_audit_hidden_runs, pre_audit_hidden_pass, added Dec 4): rescore a batch scored before that.
python -m clinforma.eval.rescore results/eval/<batch> --out results/eval/<batch>-r
#    Export every distinct config of the batch once (final and first audited configs, each task's reference and
#    its alternatives/<K>.yaml for each must-ask key K; other files there are listed, not taken), with a manifest.
#    A held-out batch prints counts only.
python -m clinforma.eval.fullscore export results/eval/<batch>-r --out results/fullscore/<batch>-r
#    A development batch: commit results/fullscore/<batch>-r/ (configs and manifest only); sync_code.sh copies it
#    to the cluster with the code, and EXPORT_DIR below is $C/code/current/results/fullscore/<batch>-r.
#    A held-out batch: never commit the export. It holds the held-out tasks' references and the systems' final
#    configs, so it stays out of git (results/fullscore/heldout*/ is to be gitignored; until then, never `git add`
#    it, and give it a name that starts with heldout). Copy it to the cluster with rsync, and use
#    EXPORT_DIR=$C/work/fullscore/<batch>-r in steps 2 and 3 instead:
#    rsync -a results/fullscore/<batch>-r/ c2b2:/groups/mm6677_gp/hg2817/clinforma/work/fullscore/<batch>-r/
#    Then copy the code to the cluster.
bash scripts/downstream/c2b2/sync_code.sh

# 2. C2B2: the rows of every config on every shard, one slice of the configs per array task (8 by default).
#    Resumable: submit the same command again after a failure; shards already written are skipped.
JOB=$(sbatch --parsable \
    --export=ALL,NAME=<batch>-r,EXPORT_DIR=$C/code/current/results/fullscore/<batch>-r,MEDS_ROOT=$C/data/mimiciv_full \
    $C/code/current/scripts/downstream/c2b2/jobs/fullscore_labels.sbatch)

# 3. C2B2: the scores file, once every array task of step 2 has ended well (afterok). If a task of the array
#    fails, Slurm cancels this job instead of leaving it pending (the job script sets --kill-on-invalid-dep=yes):
#    see "When the labels job stops". Submitted without --dependency, wait first until `squeue -j <array job id>`
#    lists no task of the array.
sbatch --dependency=afterok:${JOB%%;*} \
    --export=ALL,NAME=<batch>-r,EXPORT_DIR=$C/code/current/results/fullscore/<batch>-r,MEDS_ROOT=$C/data/mimiciv_full \
    $C/code/current/scripts/downstream/c2b2/jobs/fullscore_compare.sbatch
#    Exit code 0 (the status file's exit_code): copy the scores file (aggregates only) to the Mac.
#    Exit code 3: the labels job stopped for some configs: the scores file is partial (they are pending), and the
#    repeat is written next to it; see "When the labels job stops".
#    Exit code 2: compare refused, e.g. configs that no labels call has started on (step 2 has not run for them).
#    The reason of exit code 2 or 3 is in $STATUS/<status file name>.error.txt (counts, folders and config shas).
#    An older scores file is moved aside when compare starts: a file at full_scores.json is the last compare's.
#    The scores file of a held-out batch holds the export's manifest, which names the held-out tasks: it stays in
#    the same folder, out of git, like the export.
scp c2b2:/groups/mm6677_gp/hg2817/clinforma/results/fullscore/<batch>-r/full_scores.json results/fullscore/<batch>-r/

# 4. Mac: a copy of the batch whose verdicts come from the full data, then the analysis as usual, coverage first
#    (apply leaves the batch's coverage.jsonl behind: its S2 flags read the demo-based statuses).
python -m clinforma.eval.fullscore apply results/eval/<batch>-r \
    --scores results/fullscore/<batch>-r/full_scores.json --out results/eval/<batch>-full
python -m clinforma.eval.coverage results/eval/<batch>-full
python -m clinforma.eval.confirm results/eval/<batch>-full
```

- **S1** (same-minute spans left out): under S1 the scores file writes only whether each config's rows equal the
  reference's (`equal_s1`) and which alternatives' rows it gives (`equal_alternatives_s1`): no count and no index
  (below). Rescore the batch with `--same-minute-free` and apply the same scores file to it with `--s1`: its
  verdicts come from `equal_s1`, and its overlap on the full data (plan §11) is not recorded.
- **S2a** reads, per row, `full_equal_alternatives` (and `_s1`): the keys of the task's alternatives whose rows
  equal the final config's rows on the full data.
- **Run indices** (plan §2, ROADMAP W9): once the batch's `lock.json` gives R, `export` and `apply` take the run
  indices below R. Before the lock, a held-out batch that holds run index 1 or 2 gives run index 0 alone, the
  default of both (export says so; `export --runs 2` is refused with a hint). Beyond the plan, at your request
  (decided Dec 4: a process rule warns and stamps instead of refusing): `export --later-runs` exports run index 1
  and 2 too, with a warning, and the manifest and the scores file list it under `beyond_plan`; `apply
  --later-runs` reads their score rows too, with a warning, `fullscore.json` lists it under `beyond_plan`, every
  tool stamps the folder, and the folder gets no report (`summary.json`, `table.md`) and no table until the lock:
  apply again once the batch is locked. Once the lock gives R, the flag changes nothing.
- **S3** (corrected references): rescore with `--task-root`, export that batch, and run steps 2 and 3 again.
  Only the corrected references are new: the work folder keeps every config's rows by sha, so the other configs
  are not run again, and a config that the first round's repeat labelled stays as the repeat left it (a config
  that stopped twice stays not running).
- **Label versions** (review G1, finding 1). The work folder keeps the rows per label version,
  `labels/<label version>/`: a fingerprint of what labels them (the labelling code, `tools/aces_runner.py`, the
  versions of ACES, of the packages it computes with and of Python, and the dataset build: `metadata/dataset.json`
  and every shard's name and size). Rows are reused only within one version. When any part changes, step 2 labels
  every config again in a new folder and step 3 reads only that one; its log names the folders it does not read,
  and the scores file records the version it read (`labels`), which `apply` copies into `fullscore.json`. A
  change of the scoring code alone (compare, the withholding rules) keeps the version: run step 3 again. The rows
  of a work folder from before label versions (`rows/`, `errors/`, `attempts/` at its top) are not read: the first
  labels call labels every config once more. Remove old folders when no scores file needs them any more.
- To test the jobs, use `MEDS_ROOT=$C/data/mimiciv_demo`. Each dataset gets its own work folder
  (`$WORK/fullscore-<dataset folder>`), and a work folder refuses rows from another dataset. `apply` takes the
  scores of such a test, but the folder it writes is then a preview, not a result, and apply says so: only scores of
  the accepted full build (`fulldata.FULL_BUILD`: MIMIC-IV 3.1:0.5.0, 366 shards, 364,627 subjects) count as full
  data, and `fullscore.json` records which build they came from (`scores.dataset`, `scores.full_data`). Every tool
  stamps such a folder, and refuses a held-out one without `--demo-preview`.
- `apply` refuses rows that lack the hidden-patient fields, configs, references or alternatives that changed
  since the export, and a config without a score. A task whose reference did not run on the full data (plan §13: a
  defect of the task) no longer stops the batch (decided Dec 4): `apply` leaves that task's runs out of the new
  folder (its score rows and its records in the runner's logs), so every analysis leaves the task out, and applies
  the other tasks. It prints the count (and, for a development batch, the tasks), `fullscore.json` records them
  (`reference_did_not_run`: tasks, rows, and the task ids of a development batch only) and lists the step under
  `beyond_plan`. It refuses only when no task is left. It copies
  `lock.json` when the batch has one, and nothing computed from the demo-based statuses: `coverage.jsonl` stays
  behind (`not_copied` in `fullscore.json`), and `python -m clinforma.eval.coverage` computes it on the new
  folder. `fullscore.json` in the new batch records the scores file's metadata, per
  system the demo-based status against the full-data status, the alternatives that did not run (per task
  for a development batch, in total for a held-out one) and the runs whose status changed (listed for a
  development batch, counted only for a held-out one: the file names no held-out task).
- From a partial scores file, `apply` carries every pending config through: a run whose final config or first
  audited config is pending, or whose task's reference is, is pending (`full_pending`, `full_pre_audit_pending`),
  counted as failed and never as correct, and neither repaired nor regressed. `fullscore.json` says `partial` and
  counts the pending rows and alternatives (`pending`; the runs are listed for a development batch only). Every
  tool stamps such a folder "PARTIAL, not a result" and refuses a held-out one without `--demo-preview`: run the
  repeat, then `compare --attempt 2`, and apply again.
- Steps taken beyond the analysis plan (at an explicit request: the scores file's `beyond_plan`, below; by
  `apply`: tasks left out) are listed in `fullscore.json` (`beyond_plan`), and every tool stamps the folder with
  them ("BEYOND THE ANALYSIS PLAN"); its results stay results, labelled so.

## When the labels job stops (analysis plan §9, "Scoring on the full data")

A config that stops on the full data for memory, time or the file system is a failure of the job, not of the
run: the job is repeated once with four times the memory and time, and the run's outcome is what the finished job
gives. A config that stops again does not run. Code decides each case:

- `labels` records per config the kinds of its errors (never a message) and whether every shard that failed
  failed for memory, time or the file system (`MemoryError`, `OSError` or a subclass of either, `TimeoutError`
  included, also inside ACES's error). A config with any other error on any shard does not run, without a repeat.
- A shard with neither rows nor an error record means that its array task was killed for memory or time: also a
  failure of the job. Such a task ends as OUT_OF_MEMORY or TIMEOUT, so the compare job of step 3 never starts:
  its `afterok` dependency can no longer be met, and Slurm cancels it (`fullscore_compare.sbatch` sets
  `--kill-on-invalid-dep=yes`; without it the job would stay pending for ever, with the reason
  DependencyNeverSatisfied). Wait until `squeue -j <array job id>` lists no task of the array, and submit step 3
  again without `--dependency`. A compare job submitted with an older copy of the script, without the option, may
  still be pending: cancel it first (`scancel <job id>`).
- `compare` refuses (exit code 2), at any attempt, a config that no labels call has started on (no rows, no
  error record, no recorded attempt): step 2 has not run for it, or still runs. A repeat would be its first try.
- `compare`, at any `--attempt`, with any such config that the repeat has not labelled writes a partial scores
  file and exits with code 3 (decided Dec 4: an order of steps warns and stamps instead of refusing). The file
  holds the scores of every other config and says `partial` and `n_pending`; such a config is pending (`runs`
  null, `pending`, `pending_reason` "repeat") and never equal, and a task whose reference is pending has
  `reference_runs` null and `reference_pending` (its other configs have no comparison yet). compare writes the
  repeat next to the scores file, as `full_scores.repeat.sh` (the status file lists it under `outputs`): the
  labels job again for those configs only (`ONLY`: their sha prefixes; one array task each; `--mem` and `--time`
  four times those of `fullscore_labels.sbatch`; `ATTEMPT=2`), then the compare job with `ATTEMPT=2` once that
  array has ended, finished or stopped again (`afterany`). Run it once:
  `bash $C/results/fullscore/<batch>-r/full_scores.repeat.sh`. `apply` takes a partial scores file, but the folder
  it writes is not a result (below).
- Once the repeat has labelled it, a config that stopped again does not run, with the error kind
  `JobStoppedTwice`, and `compare` names these configs in its log (sha prefixes) with the reason. Beyond the plan,
  `STOPPED_TWICE_PENDING=1` (`compare --stopped-twice-pending`) leaves them pending instead (`pending_reason`
  "stopped_twice"), with a warning, and the scores file lists it under `beyond_plan`. A reference that stopped
  twice leaves its task unscored: `apply` leaves the task's runs out (plan §9 and §13: a defect of the task).
- The job is repeated once, whatever is submitted again. Once the repeat has started on a config that stops
  again, `compare` counts it as not running at any `--attempt` (no second repeat; pending with
  `--stopped-twice-pending`), and `labels`, from the first
  job's command or the repeat's, does not label it again: its log says how many configs it left (`not labelled
  again: ...`). The first job's command (another round that shares the work folder, say) leaves every config the
  repeat labelled as the repeat left it; the repeat's command submitted again labels again only a config whose
  error on the repeat was its own (a broken environment mended).
- Beyond the plan, only when asked for (decided Dec 4: a process rule warns and stamps instead of refusing):
  `ATTEMPT=3` (`--attempt 3`) or more is a further try, which labels any such config again, and `RELABEL=1`
  (`labels --relabel`) labels again the configs that the rule above leaves. Each warns in the log, is recorded per
  config (`attempts/<sha>.json`: the attempt, `relabelled`), and the scores file lists it under `beyond_plan`. An
  `--attempt` below 1 is refused (exit code 2).
- Nothing else is repeated, and no config is labelled again because of its outcome.

## References only (ROADMAP W5; plan §11 "Task checks", §13 "Downstream experiment")

Before run 0, the references, second references (`reference_g.yaml`) and alternatives of every task of a task
root on the full data, without a batch. The export of a held-out root holds its references: it is refused inside
the repository, and so is kept, with its scores file, in a folder outside it (`$OUTSIDE` below).

```bash
# 1. Mac: export every task folder of the root (one with request.md); a held-out root prints counts only.
OUTSIDE=~/clinforma-fullscore      # any folder outside the repository
python -m clinforma.eval.fullscore export --tasks eval/tasks/heldout --out $OUTSIDE/heldout-refs
rsync -a $OUTSIDE/heldout-refs/ c2b2:/groups/mm6677_gp/hg2817/clinforma/work/fullscore/heldout-refs/
bash scripts/downstream/c2b2/sync_code.sh

# 2. and 3. C2B2: labels, then compare once labels has ended well (exit code 3: run the repeat, as above).
JOB=$(sbatch --parsable --export=ALL,NAME=heldout-refs,EXPORT_DIR=$C/work/fullscore/heldout-refs,MEDS_ROOT=$C/data/mimiciv_full \
    $C/code/current/scripts/downstream/c2b2/jobs/fullscore_labels.sbatch)
sbatch --dependency=afterok:${JOB%%;*} \
    --export=ALL,NAME=heldout-refs,EXPORT_DIR=$C/work/fullscore/heldout-refs,MEDS_ROOT=$C/data/mimiciv_full \
    $C/code/current/scripts/downstream/c2b2/jobs/fullscore_compare.sbatch

# 4. Mac: copy the scores file back next to the export, then the references on the full data.
scp c2b2:/groups/mm6677_gp/hg2817/clinforma/results/fullscore/heldout-refs/full_scores.json $OUTSIDE/heldout-refs/
python -m clinforma.eval.fullscore refs --scores $OUTSIDE/heldout-refs/full_scores.json --out results/eval/heldout-refs
```

`refs` reads the scores file only. It writes `references.json` and `references.md`, whose first line says who may
read them: for a held-out root, Howie only (ROADMAP W5: no model session reads them before run 0 is scored).
Per task: the reference's rows, subjects and positives (also in the train split), its share of positives, and
whether it gives one label only; whether `reference_g.yaml` exists, runs and gives the reference's rows (if not,
the rows only one side has and the label changes, unless they are withheld: below); and per alternative whether it
runs and whether it gives the reference's rows (then its other answer changes no row on the full data). For a
held-out root the terminal shows counts only: references that ran and did not, with no rows, with one label only;
second references that differ; alternatives that did not run or give the reference's rows; and what is pending.
For development tasks (`--tasks eval/tasks/dev`, whose export may stay in the repository) it shows the tables too.
From a partial scores file it says so first, and a pending entry shows "pending"; steps beyond the plan come first
too.

## What leaves the cluster

| Path (on C2B2) | Contents | Leaves the cluster? |
|---|---|---|
| `$WORK/fullscore-<dataset>/labels/<label version>/rows/<sha>/<split>/<shard>.parquet` | each config's rows (subject, prediction time, label), per label version (below) | never |
| `$WORK/fullscore-<dataset>/labels/<label version>/errors.json`, `errors/`, `attempts/`, `version.json` | per config that failed, the exceptions' classes only and whether they were the job's; per config, the highest attempt that labelled it; the version's fingerprint | never |
| `$WORK/fullscore-<dataset>/dataset.json` | the dataset's path, name and version | never |
| `$WORK/fullscore-<dataset>/.salt` | the digest key (owner-only); written nowhere else | never |
| `$PRIVATE_LOGS/fullscore-*.log` | raw job output | never |
| `$STATUS/fullscore-*.json` | `guard.py` status: exit code, times, output sizes, exception type and frames | yes |
| `$STATUS/fullscore-*.error.txt` | why `labels` or `compare` refused (exit code 2) or asks for the repeat (3): counts, folders and config shas; written for no other error | yes |
| `$C/results/fullscore/<NAME>/full_scores.json` | aggregates per task: the reference's sizes, and per config whether its rows equal the reference's and how they differ, withheld where a count is from 1 to 9 (below); no subject id, no timestamp of the data | yes |
| `$C/results/fullscore/<NAME>/full_scores.repeat.sh` | the repeat, written with partial scores: the number of configs, their sha prefixes, memory, time and paths | read on the cluster |
| `$C/results/fullscore/<NAME>/full_scores.before-<time>.json`, `full_scores.repeat.before-<time>.sh` | an older scores file, moved aside when compare starts; a repeat file, moved aside once compare has written scores | as the file it was |

`full_scores.json` holds the attempt of compare, whether it is partial (`partial`, `n_pending`), the steps taken
beyond the analysis plan at an explicit request (`beyond_plan`: sentences with counts only) and, per task and
config: whether it ran on every shard (else the kind of its error, `JobStoppedTwice` for a config that stopped
twice), or that it is pending; for the task's reference, its rows, subjects
and positives (overall and per split) and whether its rows have one label only; for every config, a salted digest
of its rows keyed with the task (equal digests mean equal rows within one task and tell nothing across tasks),
whether its rows equal the reference's, the rows only the reference has, only the config has and the label
changes, Jaccard indices and label agreement (rounded down to three decimals), and the keys of the task's
alternatives whose rows it gives; under S1 only whether its rows equal the reference's and the alternatives'
(`equal_s1`, `equal_alternatives_s1`) and the number of same-minute spans. Per task it holds its alternatives
(whether each ran and gives the reference's rows) and, for a references-only export, its second reference; and the
dataset's name and version fields, shard and subject counts, the export's batch, commit and manifest.

Small counts (analysis plan §3: no count from 1 to 9 leaves the cluster, nor anything that gives one back or
narrows it; review G1, finding 0). Only a task's reference writes its sizes (plan §11), a size from 1 to 9 as
"1-9". Any other config (a system's config, an alternative, a second reference) writes none: next to its
comparison with the reference, its rows minus the reference's equal the rows only it has minus those only the
reference has, so a size from 1 to 9 came back, and with the S1 counts so did the rows S1 leaves out of it. Its
comparison is written unless a count of it is from 1 to 9 (the rows both have with the same label, with another
label, or only one has; the keys the same way), or one of the config's own counts (rows, subjects, positives,
negatives, in all or in a split), which the comparison and the reference's sizes give back or narrow: then every
count and index of the comparison is null and `comparison_withheld` is true. A comparison is withheld with every
comparison linked to it, the same config in another task or the same rows within one task, because the rows that
one gives narrow the counts of the other; a config whose rows equal the reference's writes its comparison all the
same (0, 0, 0 and 1.0), which tells nothing its equal flag does not. Under S1 nothing is counted for any entry: no
rows S1 leaves out, no count, no index, no digest; of the spans their number, and the hospital and ICU kinds only
when neither has 1 to 9. A reference's per-split counts add up to its totals: when one is from 1 to 9, its tuning
and held_out counts are null (train stays: plan §13 reads it), and a total whose train count is 10 or more and
whose part outside train is from 1 to 9 is written as the range of its values (`"2001-2009"`). The scores file
states these rules under `withheld`. `tests/eval/test_fullscore_withheld.py` solves every identity between the
written counts as an attacker who knows the rules, over a grid of comparisons and on real compare runs, and finds
no count from 1 to 9 given back or narrowed beyond what the references' sizes and the equal flags tell. Open: what
a reference's written sizes tell by themselves (plan §11 reports them), such as its negatives (rows minus
positives) or its rows beyond one per subject (rows minus subjects), in all or in a split, which can be from 1 to
9; whether two configs of one task give the same rows (the equal flags and the digests); that a comparison was
withheld, which says that a count of it or of a linked one is from 1 to 9 but not which; and what inequalities
between a reference's sizes tell in contrived cases.

## Time (checked Dec 4 on the public demo)

- The dev batch `dev-m8f` (24 runs, 22 distinct configs, 3 shards): labels 1.9 s wall with 2 workers, compare
  0.6 s. One config on the 80-subject train shard (0.9 M events) takes 0.04 s (median) in a warm process.
- A full shard of MIMIC_IV_MEDS holds 1,000 subjects, so expect a few hundred shards and roughly 10 to 20 times
  the demo shard's time per config and shard. With 8 array tasks of 8 workers, step 2 should take well under the
  4-hour limit; start with the demo to check the memory per worker.
- The repeat asks for four times the labels job's memory and time (192G and 16:00:00 per array task). Check once
  that the partition allows them: `sinfo -p cpu -o "%P %l %m"` (time limit, memory per node).
