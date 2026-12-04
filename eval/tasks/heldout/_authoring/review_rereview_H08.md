# Re-review of H08: the references

Scope: H08 only, through the references. For every key of `H08/hidden_spec.yaml` I compared `H08/reference.yaml`
against the intended answer (trigger, every window's bounds and inclusivity, predicates and codes, label), checked
`compare_refs.txt` and the `H08/alternatives/` files, and reran `check_task H08` and `compare_refs H08/ --other
reference_g.yaml` (PASS; 21 mutants, 0 surviving, 3 waived; SAME on the demo and on every hidden patient). The
reference implements every key as written. The trigger, the inclusive `early_exit` window, the inclusive
`glucose_first_24h` window (at least one glucose, none <= 140 or >= 400), the prediction time at admission + 24 h, the
`(+24 h, +48 h]` target with no censoring constraint and the `< 70` label all match. The three glucose spellings are
anchored exactly (`$`), so lab results without a unit are left out as `notes.md` records. Each alternative differs from
the reference only in its own decision, and its first line states the change. Two further checks on scratch copies
gave demo rows identical to the reference: requiring a numeric value for the "at least one glucose" predicate, and
adding the ICU-charted serum and whole-blood glucose (220621, 226537). So neither null-valued results nor review m7
changes a demo label.

Blockers: 0. Minor: 2.

## Minor findings

### 1. H08: a question about the 140/400 cut-offs filed under `codes.glucose.threshold` gets the hypoglycemia answer only (Minor)

- File: `H08/hidden_spec.yaml` (`codes.glucose.threshold` note); `H08/notes.md`.
- What is wrong: `decision_point_keys.md` defines `codes.<concept>.threshold` as "a lab threshold: value, unit, and
  whether the cut-off is inclusive". The 140 and 400 mg/dL cut-offs of the inclusion range are glucose thresholds, and
  the open question is whether they are inclusive. So a careful reader could file that question under
  `codes.glucose.threshold`. Under that key the simulated user replies only "Hypoglycemia means a glucose below 70
  mg/dL." The range sentence is carried only by `cohort.inclusion.glucose_range` and
  `cohort.exclusion.glucose_out_of_range`. Guide §2 ("One decision, several keys") asks for the shared sentence on
  every such key. `review.md` (open points, item 4) says this was left out on purpose: with the sentence appended,
  `check_task` no longer finds the threshold's own sentence under `outcome.event`. I confirmed this on a scratch copy.
  With the range sentence appended to `codes.glucose.threshold`, `glucose_range` gains that key, but
  `codes.glucose.threshold` drops from "also answered under outcome.event" to "(no other key)". `H08/notes.md` does not
  record this trade-off.
- Why it matters: a system that asks the right question under a natural key is told only about hypoglycemia. It will
  then most likely read "between" as inclusive, which changes 9108005, 9108006 and 1 demo patient. The reference and the
  expected labels are not affected.
- Fix: this is a limit of the kit (multi-sentence notes on a must-ask key are matched as a whole), so per CLAUDE.md
  report it to Howie rather than work around it. Until then, record the trade-off and the reason in `H08/notes.md`
  (review.md item 4 currently records it only for the set). If Howie prefers coverage of the range question over credit
  for `outcome.event`, append the range sentence to the `codes.glucose.threshold` note. The other option, appending it
  to `outcome.event` as well, would wrongly credit an outcome question as asking about the inclusion range.

### 2. H08: a question filed as `codes.hypoglycemia` reaches no key (Minor)

- File: `H08/hidden_spec.yaml` (`codes.glucose` aliases).
- What is wrong: hypoglycemia is the outcome concept, and the reference itself names its label predicate
  `hypoglycemia`. A system can therefore ask "which measurements define hypoglycemia" as `codes.hypoglycemia`, in the
  `codes.<concept>` family. Under the matching rule of guide §2, `hypoglycemia` does not equal or contain `glucose`,
  shares no word with it, and is not an alias of `codes.glucose`. The alias `hypoglycemia` belongs to
  `codes.glucose.threshold`, which is in the other family. So the question gets "No preference; use the usual
  definition", and the finger-stick decision (non-default) is not passed on.
- Why it matters: a system that asks about the finger-stick decision under this name gets the default and drops
  ICU_CHART//225664//UNK. That changes 9108001, 9108004, 9108008 and 6 demo patients. No reference or expected label is
  wrong.
- Fix: add `hypoglycemia` (and, for example, `hypoglycemia_codes`) to the aliases of `codes.glucose`. It is the only
  key of the `codes.<concept>` family, so `check_task` should accept it. Rerun `check_task H08`.
