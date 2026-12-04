# Auditor v2: the record-rule audit wave (exploratory arm `adaptive-audit-v2`)

Written Dec 4, 2026, on branch `audit-v2`, before any held-out run and before any run-0 output existed. The
design, the rules and the inclusion rule were fixed from development material only (see "Basis"). The bench
numbers below are in-sample design checks on the development tasks, never evidence.

## What it is

An extra auditor step for the adaptive graph only. The frozen systems (tag `system-freeze`) do not change:
nothing under `provenance.FROZEN_PATHS`, `run.py`, `evaluate.py`, `experiments/*.yaml` or `demo/` is edited.
The variant lives in `src/clinforma/variants/audit_v2/` and is switched on per process by
`variants.audit_v2.enabled()`, which swaps `workflow.run_adaptive` for `run_adaptive_v2` and restores it in a
`finally`. Before run 0 the only entry point is the wrapper:

```bash
python -m clinforma.variants.audit_v2 --system adaptive --task eval/tasks/dev/<id> [run.py arguments]
```

It refuses every other system. After run 0, plan §11 adds `run.py --auditor v2` and an `evaluate.py` entry.

`run_adaptive_v2` stamps `meta['auditor'] = {variant, stamp}` (the sha256 prefix of every .py and .md file of
the package), runs v1's adaptive loop unchanged, then the wave:

1. **Start conditions** (else the wave is skipped, with the reason recorded): v1 stopped with `audit_pass`;
   repair rounds are left; at least 150k tokens are left under the run's cap; the spec mentions stays; the
   first wave has patients.
2. **Writer** (one auditor call, blind to the config). It sees the request, the spec, the three record rules
   and facts computed by code from the first-wave patients (where the team's predictions sit relative to
   stays, whether every stay is sampled, and how soon after a prediction time the earliest death came among
   rows that were kept). It declares which rules apply and writes at most 8 irregular-record patients, each
   stating where a sample exists, where none exists, or that the patient has none. Code checks structure,
   coverage and statements (`rules.writer_problems`); a reply still invalid after the validation retries
   (3 attempts) ends the wave (`writer_invalid`).
3. **Check on v1's config.** Code runs the patients through ACES and checks only whether samples exist at the
   stated times. Labels, duplicates and other rows are not checked. All statements hold: `clean`.
4. **Review** (one auditor call). For each failing patient: `config_bug` or `drop`; it never rewrites a
   statement. Every failure dropped: `all_dropped`.
5. **Repair attempts** (the unchanged implementer, on a shadow copy of the run state), at most the repair
   rounds v1 left, and only while the wave stays under 150k tokens. A candidate is accepted only if
   - its demo run succeeds,
   - g1: every first-wave patient still passes,
   - g2: its demo rows equal v1's exactly (as a multiset),
   - g3: every record patient not dropped now holds.

   A candidate that passes g1 and g2 but not g3 becomes the base of the next attempt, which is shown the
   patients still failing; otherwise the next attempt starts again from the same base (v1's config or the last
   such partial repair) with a note on why the candidate was rejected.
6. **Commit.** Only an accepted repair changes the run: it is added as a config version by the implementer
   with reason `repair`, and becomes the final config. Otherwise v1's config stands. The wave asks no
   question, writes no spec field and does not count repair rounds. Its record is in
   `meta['auditor']['wave']`, its details in `<run folder>/audit_v2.json`, and its trace events follow the
   `audit_wave` marker (`audit_wave_write`, `_check`, `_review`, `_attempt`, `_end`).

## The record rules (prompt text: `variants/audit_v2/prompts/rules.md`)

- **A. Death ends a stay.** A patient who dies during a stay has left it at the death, even when no end
  record follows. A prediction time put at an end record (such as a discharge) needs that record.
- **B. A new admission ends a stay that must continue.** When the spec requires the patient to still be in a
  stay up to some time, an admission of the same kind before that time means the stay did not continue. It
  does not end or shorten an outcome window.
- **C. The first stay keeps one sample.** When the spec samples only each patient's first stay, a transfer
  at the minute of its end record, an overlapping admission, or a second end record neither removes its
  sample nor adds another.

## Basis and pre-registration

- **Development material only.** Seen when the design was made: the 4 development tasks, the dev-m8f runs
  (24 runs, 8 of them adaptive) and their full-data statuses (dev-m8f-full2, aggregates only), the public
  demo, and MEDS-DEV's task configs. No held-out task, reference, run or score was seen by this session or
  by the design workflow.
- **The rules were chosen from the W3 deviations.** W3: configs that passed their first audit and are wrong
  on the full data (23 of 24 dev-m8f runs passed their first audit with no repair). The three adaptive W3
  configs fail on irregular stay records: a readmission config that loses the first discharge's sample when
  a patient is admitted again at or before that discharge, and adds one at a second discharge (rule C); two
  ICU-mortality configs that keep a stay with a second ICU admission inside the period it must continue
  (rule B) and drop a stay that ends in death with no ICU discharge after it (rule A).
- **Rule B is a MEDS-DEV convention.** MEDS-DEV's in-ICU mortality task (copied into the development
  reference) excludes a stay with another ICU admission in its gap window. A reference without such a
  new-admission clause would be moved away from by an accepted rule-B repair; g1 and g2 cannot see that.
- **Rule A against the authoring guide's trap 5.** In MIMIC-IV, in-ICU deaths are recorded before the ICU
  discharge, and in-hospital deaths have a `HOSPITAL_DISCHARGE//DIED` at the same minute or up to a day
  before the death. Rule A takes the death as the end of the stay, as MEDS-DEV's `discharge_or_death`
  predicate does. A reference that ends an ICU stay only at the ICU discharge would disagree on deaths
  recorded before that discharge.
- **Inclusion rule** (fixed Dec 4 before any validation result; analysis plan §16): the arm joins run 0 only
  if I0-I5 all hold on the bench of the commit tagged `audit-v2-freeze`.
  - I0: the tag exists before run 0's formal batch starts; the decision and the bench summary are logged
    before any run-0 output is opened; nothing from audit-v2 is in the run-0 checkout.
  - I1: in the flag-off self-check and the v1 part of every v2 sample, 0 fresh calls before the
    `audit_wave` marker, and the final-config sha, stop reason and questions equal dev-m8f's.
  - I2: every sample ends done with `audit_pass`; no wave ends in budget, llm_error, error, aces_error or
    wave_token_cap; no question or spec field; repair rounds plus attempts within the cap; a wave without an
    accepted repair keeps v1's config.
  - I3: no repair accepted on the three runs right on the full data (hf_readmission_30d r0 and r1,
    readmission_30d_plain r0); the demo rows of every final config equal v1's; every hidden-patient pass
    is kept.
  - I4: on readmission_30d_plain r1, in at least 2 of 3 samples, the intended path (rule C declared, a
    rule-C patient fails v1 at a stated time, `config_bug`, a candidate passes g1-g3 and is accepted) and
    the reference's rows on the separator patients R0-R4, on the demo and on the hidden patients.
  - I5: at most 150k tokens per wave, at most 50k on average, every run under 600k.
- **Analysis after run 0** (plan §11): a run is paired only if it made no fresh call before the marker and
  started the wave from run 0's adaptive final config. Primary: paired full-data correctness of v2 against
  adaptive run 0 per (task, run index), the discordant pairs with an exact two-sided sign test. Secondary,
  descriptive: regressions, rules declared, failures, verdicts, accepted and rejected repairs, tokens, and
  reference agreement on the wave's patients. Only changed configs are scored again on the full data.
  Exploratory.

## Dev validation (plan §9)

`experiments/audit_v2_dev.py` replays the 8 dev-m8f adaptive runs end to end from a copy of the response
cache. dev-m8f predates the cache key's `scope`, so the harness drops `scope` from the key: a call whose
scope-free key is cached replays it; any other call gets a key salted with the sample, so each sample of the
wave is a fresh draw. Results: `results/eval/dev-audit-v2/` (`scores.jsonl`, `bench.jsonl`, `summary.md`,
`summary.json`, and each bench run's `audit_v2.json` under `waves/`).

```bash
cp -R .cache/llm <copy>                                   # V0: never the main cache or run 0's
export CLINFORMA_CACHE_DIR=<copy> CLINFORMA_RUNS_DIR=$PWD/results/runs
CLAUDE_CLI=/nonexistent/claude python experiments/audit_v2_dev.py selfcheck      # V1: no model call possible
python experiments/audit_v2_dev.py bench --samples 0,1,2 --cap 600000            # V3: the real claude CLI
python experiments/audit_v2_dev.py summarize --samples 0,1,2                     # V4, V6
python experiments/audit_v2_dev.py changed --out results/eval/dev-audit-v2-changed   # V5, then fullscore export
```

Bench of commit `2cdfbfa` (src identical to the tag): the 8 runs x samples 0, 1, 2, sample by sample, claude_code `claude-sonnet-5-5`, effort low, token cap 600k per run, 4 questions, 3 repair rounds, MCP tools. Complete samples: 0, 1, 2; used for the rule: 0, 1, 2. 24 runs, 632,368 fresh tokens (list-price equivalent $1.71), 11.5 min of run time. Flag-off self-check (V1): 8/8 runs replay dev-m8f exactly with 0 fresh calls.

| item | result | numbers |
|---|---|---|
| I0 | main session | checked by the main session |
| I1 | pass | selfcheck_ok: 8/8, v1_part_ok: 24/24 |
| I2 | pass | runs: 24, crashed: 0, outcomes: {'clean': 9, 'repaired': 15}, max_rounds_plus_attempts: 1 |
| I3 | pass | right_runs: 9, accepted_or_changed_on_right_runs: 0, demo_rows_differ: 0, hidden_lost: 0, changed_configs: 15 |
| I4 | pass | 3 of 3 samples (need 2) |
| I5 | pass | max_wave: 50427, mean_wave: 26348.7, mean_wave_with_calls: 26348.7, max_run_total: 158339 |

Per run (attempts: n:demo,g1,g2,g3, * accepted; separators against the dev reference: v1's config, then the final config when it changed; agreement: record patients whose statements hold under the dev reference):

| s | run | outcome | rules | records failing -> verdicts | attempts | final = v1 | demo / hidden | separators v1 -> final | agreement | wave tokens |
|---|---|---|---|---|---|---|---|---|---|---|
| 0 | hf r0 | clean | A | - | - | yes | True / True | equal -> same config | 1/1 | 9,353 |
| 0 | hf r1 | clean | A | - | - | yes | True / True | equal -> same config | 2/2 | 10,052 |
| 0 | plain r0 | clean | AC | - | - | yes | True / True | equal -> same config | 4/4 | 9,754 |
| 0 | plain r1 | repaired | AC | C1 config_bug, C2 config_bug, C3 config_bug | 1:1111* | no | True / True | differ R1,R2,R3,R4 -> equal | 4/4 | 28,264 |
| 0 | mortality r0 | repaired | AB | A0 config_bug, B1 config_bug | 1:1111* | no | True / True | differ M1,M2,M3 -> differ M3 | 2/2 | 27,021 |
| 0 | mortality r1 | repaired | AB | A0 config_bug, A1 config_bug, B2 config_bug | 1:1111* | no | True / True | differ M1,M2,M3,M4,M5 -> differ M3,M4,M5 | 3/3 | 41,012 |
| 0 | hyponatremia r0 | repaired | AB | B1 config_bug | 1:1111* | no | False / False | - -> - | 2/2 | 39,861 |
| 0 | hyponatremia r1 | repaired | AB | B1 config_bug | 1:1111* | no | False / False | - -> - | 2/2 | 39,991 |
| 1 | hf r0 | clean | A | - | - | yes | True / True | equal -> same config | 1/1 | 9,800 |
| 1 | hf r1 | clean | A | - | - | yes | True / True | equal -> same config | 1/1 | 9,887 |
| 1 | plain r0 | clean | AC | - | - | yes | True / True | equal -> same config | 4/4 | 20,666 |
| 1 | plain r1 | repaired | AC | C1 config_bug, C2 config_bug, C3 config_bug | 1:1111* | no | True / True | differ R1,R2,R3,R4 -> equal | 4/4 | 39,357 |
| 1 | mortality r0 | repaired | AB | A0 drop, B1 config_bug | 1:1111* | no | True / True | differ M1,M2,M3 -> differ M1,M3 | 1/2 | 26,617 |
| 1 | mortality r1 | repaired | AB | A0 config_bug, B1 config_bug | 1:1111* | no | True / True | differ M1,M2,M3,M4,M5 -> differ M3,M4,M5 | 2/2 | 28,435 |
| 1 | hyponatremia r0 | repaired | AB | B1 config_bug | 1:1111* | no | False / False | - -> - | 2/2 | 39,944 |
| 1 | hyponatremia r1 | repaired | AB | B1 config_bug | 1:1111* | no | False / False | - -> - | 2/2 | 39,605 |
| 2 | hf r0 | clean | A | - | - | yes | True / True | equal -> same config | 1/1 | 9,532 |
| 2 | hf r1 | clean | A | - | - | yes | True / True | equal -> same config | 1/1 | 9,632 |
| 2 | plain r0 | clean | AC | - | - | yes | True / True | equal -> same config | 4/4 | 9,601 |
| 2 | plain r1 | repaired | AC | C1 config_bug, C2 config_bug, C3 config_bug | 1:1111* | no | True / True | differ R1,R2,R3,R4 -> equal | 4/4 | 28,268 |
| 2 | mortality r0 | repaired | AB | A0 config_bug, B1 config_bug | 1:1111* | no | True / True | differ M1,M2,M3 -> differ M3 | 2/2 | 36,946 |
| 2 | mortality r1 | repaired | AB | A0 config_bug, B1 config_bug | 1:1111* | no | True / True | differ M1,M2,M3,M4,M5 -> differ M4,M5 | 2/2 | 28,391 |
| 2 | hyponatremia r0 | repaired | AB | B1 config_bug | 1:1111* | no | False / False | - -> - | 2/2 | 50,427 |
| 2 | hyponatremia r1 | repaired | AB | B1 config_bug | 1:1111* | no | False / False | - -> - | 2/2 | 39,952 |

Reading (in-sample, development tasks only):
- Every run ended done with `audit_pass` and v1's questions; no wave was skipped, asked a question or hit a
  cap. 9 waves were clean; 15 repaired on the first attempt (every guard passed); no repair was rejected.
- The three runs that were right on the full data (hf r0, hf r1, plain r0) stayed clean in every sample.
- readmission_30d_plain r1 took the intended path in 3 of 3 samples: rule C declared, the three rule-C
  patients fail v1's config, `config_bug`, accepted; the repaired config (samples 0 and 2 gave the same text,
  `b2ce623ba9f0`; sample 1 `4fce4b18c7f1`) gives the reference's rows on R0-R4, the demo and the hidden
  patients.
- Reported, not part of the rule. Mortality: the repairs fix M2 (rule B) in all 6 runs and M1 (rule A) in 5;
  in sample 1 of r0 the review dropped the rule-A patient (its statement does not hold under the dev
  reference either: agreement 1/2). M3 (a same-minute ICU transfer) stays different in 5 of 6 runs and M4-M5
  (r1's exclusion, which sits in its spec) in 3 of 3: both are outside the three rules, so a full-data gain
  on mortality is unlikely. Hyponatremia: the repairs add the no-new-admission clause to the 48 h
  continuation (rule B), which the dev reference has (MEDS-DEV); v1's configs were already wrong on the demo
  and the hidden patients for other reasons, and stay so.
- The cap is checked before each run, as the plan states: the last run started at 592,416 fresh tokens and
  the bench ended at 632,368 (32,368 over). The V2 smoke run (28,406 tokens, sample `smoke`) is not part of
  the bench.
- V5: 15 of the 24 rows changed the final config (12 distinct configs). Their batch is
  `results/eval/dev-audit-v2-changed/` (with copies of the 15 run states, demo `first_rows` removed, for
  `fullscore apply`), and the export is `results/fullscore/dev-audit-v2-changed/` (27 configs with the
  references, alternatives and first audited configs). Unchanged configs keep their dev-m8f-full2 status.

## Known risks (plan §12)

- Convention risk (rules A and B, above).
- A writer slip that the review calls a config bug and the implementer obeys changes only records that are
  absent from the demo and the first wave; I3 tests this on the three runs that were right.
- Thin, in-sample evidence: the W3 runs come from 4 configs, only 3 of them adaptive.
- Other patches may pass every structure the wave tests (partial repairs).
- Label-only errors are not caught, by design: only the existence of samples is checked.
- The swap is process-global: never enable it in the demo process; `evaluate.py` runs each run in a
  subprocess.

## Deviations from the plan and notes

- `rules.second_end` looks for the second end record with no admission in `[e0, e1]`, not `(e0, e1]`: with the
  open interval, a transfer (an admission at the first discharge's minute) followed by the second stay's
  discharge counted as a second discharge of the first stay.
- The prefix test compares v1's and v2's llm_call lists before the marker as multisets: the specialists'
  proposals and the implement-and-audit steps run in threads, so their order can differ between replays.
- The first-event check on `MEDS_BIRTH` compares times (an event before the birth), not event order.
- When rule C applies and the writer wrote no rule-C patient, only the coverage message fires.
- `rules.mentions_stays` reads the spec's field values only (not the request).
- The g2 demo runs write full demo rows into the trace's `tool_call` events (public demo; the trace grows).
