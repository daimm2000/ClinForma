# 0.7.4 release verification

Verified on 2026-12-06 with Python 3.11. Offline checks only; no paid model experiment was launched during packaging.

- 33 synthetic-model / SQLite unit tests passed: original 27 workflow checks plus 6 B0/B1 and unified-interface checks.
- B0: one direct response, no separate planner or review, and no automatic execution-feedback revision.
- B1: one logical role across plan/draft/self-review/optional revision; blocked questions stop before SQL; no-issue review keeps the draft.
- All four methods persist under distinct portable variant labels through the same run interface.
- B2/B3 matched the frozen original 0.7.4 engine in eight synthetic scenarios (two methods × clean draft, reviewed revision, ambiguous, unanswerable). Answers, plans, reviews, attempts, execution, outcomes and usage were compared. This is control-flow parity, not a clinical accuracy evaluation.
- The notebook has empty outputs; its code cells compile and its JSON structure was checked. A notebook kernel execution was not performed.
- A separate clean Git checkout with the pinned submodule also passed all 33 tests, without untracked local resources.
- Pinned upstream revision and all three local SQLite databases verified. The balanced eight-task preview loaded successfully with all four methods, without model calls.
- Archive setup verified with synthetic databases, including initial installation, preserving existing files, explicit replacement and ignoring unrelated archive paths.

The original `SCARE_pipeline/lite_v1` source and historical experiment results remain unchanged. No historical metric is claimed for the new unified B0/B1 implementations.

## Practical limits

All roles use the same configured model. Source/quote checks are mechanical and do not measure credibility or prove a suggested change. A final query can execute successfully while answering the wrong question. The diagnostic scorer retains upstream gold preprocessing; references can disagree with released conventions. For result sets larger than 1,000 rows, the inherited multiset comparator uses stringified row counts rather than approximate numeric pairing. Full-result scoring preserves original column order; truncation is reported rather than silently accepted.

The included task selections have already been inspected and/or selected by previous errors. They are development diagnostics, not held-out evidence. Fresh B0–B3 runs and independent evaluation are required before claiming multi-agent gains.
