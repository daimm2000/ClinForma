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

# 4. The aggregate table: rows, positives, prevalence, overlap with the reference, tuning and test AUC.
python -m clinforma.downstream summarize --work <WORK>/<id> --out results/downstream/<id>
```

Before committing `results/downstream/<id>/downstream.md` and `downstream.csv`, check that no count in
them is below 10. Never paste logs, label files or anything else from `<WORK>` into Claude Code or any LLM.
`labels` refuses a work folder inside the repository.

## What each step writes

| Path | Contents | Leaves the machine? |
|---|---|---|
| `results/downstream/<id>/configs/`, `manifest.json` | the ACES configs, and the run each came from | yes (step 1, no data) |
| `<WORK>/raw/<definition>/<split>/<shard>.parquet` | each definition's labels on every shard | no |
| `<WORK>/tasks/<definition>/<split>/<shard>.parquet` | MEDS-Tab label folders: train and tuning from the definition, held_out from the reference | no |
| `<WORK>/labels_summary.csv` | per definition: rows, subjects, positives, prevalence, shared keys, Jaccard and label agreement with the reference | via step 4 only |
| `<WORK>/tab_<definition>/` | features, models, sweep results | no |
| `results/downstream/<id>/downstream.md`, `.csv` | the aggregate table | yes |

Overlap is computed on unique (subject, prediction time) keys, because ACES can emit duplicate rows. A
key counts as positive if any of its rows is.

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
