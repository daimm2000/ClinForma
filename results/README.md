# Results

Each folder under `results/eval/` is one batch: the three systems run on a task set, then scored. Start with
`table.md` in a folder; `summary.json`, the figures and the analysis files sit next to it.

**The reported numbers are in `eval/heldout-rev6a-full/`** (the final system, r6, on the 15 held-out tasks,
scored on full MIMIC-IV and the hidden boundary patients): single agent 8/15, fixed workflow 10/15, adaptive
graph 10/15. Every other folder is kept so that each number can be traced to the version that produced it.

## Suffixes

| Suffix | Meaning |
|---|---|
| (none) | the batch as it ran, scored on the MIMIC-IV demo and the hidden patients |
| `-r` | rescored from the saved runs with the final scorer and task folders (no LLM calls) |
| `-full` | scored on full MIMIC-IV on a credentialed cluster; only aggregate outputs left the cluster |
| `-s1` | sensitivity analysis S1: rows that hinge on a discharge and an admission in the same minute left out |

## Batches

| Folders | What they are |
|---|---|
| `eval/heldout*` (no `rev`) | Run 0: the first look at the held-out tasks, with the code at git tag `system-freeze` (5, 3 and 2 of 15) |
| `eval/heldout-rev1*` to `eval/heldout-rev3*` | All three systems revised after run 0 had been seen (r1 to r3); post hoc |
| `eval/heldout-rev4*`, `eval/heldout-rev5*` | The adaptive graph revised again (r4: after the audit the spec changes only on a user's answer; r5: tried and not kept) |
| `eval/heldout-rev6a*` | The final system, r6 (r4 plus: a question that the usual definitions already settle is asked last) |
| `eval/heldout-rev6b*` | r6 with an added config review round; same correctness, more tokens, so not kept |
| `eval/heldout-rev1-notes*`, `eval/heldout-single-aligned*` | Exploratory single-agent variants (every specialist note in its prompt; the multi-agent fixes applied to one agent) |
| `eval/dev`, `eval/dev-m8*`, `eval/dev-scope`, `eval/dev-w6` | Development on the four dev tasks, up to the system freeze |
| `eval/dev-r*`, `eval/dev-ablation` | Dev checks of each revision, and a smoke run of the no-answers ablation |

Only the first held-out run is a clean held-out estimate. The revisions were made with the held-out results in
view, so the final numbers are optimistic; the report says which version produced each number.
