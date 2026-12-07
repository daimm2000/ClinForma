# Demo runbook (Dec 7)

The demo is a live, end-to-end run of the core use case (brief §8). A live run scores higher than a recording;
the replay and the recording are fallbacks, and each is labelled as such on screen.

## Before the day

- Record the backup video of one full live run (QuickTime: File > New Screen Recording). Start it with a title
  card or say aloud: "This is a recording of a live run made on <date>."
- Rehearse twice, including the switch to the replay.
- For quick rehearsals, tick **Reuse cached LLM replies (rehearsal)** in the sidebar: a run you have already
  made then plays back from the cache in a few seconds. Untick it for the real demo.

## 30 minutes before the slot (2:30 pm)

```bash
cd ClinForma
source .venv/bin/activate
python scripts/preflight.py          # all checks must pass, including the live model call
```

Then open two terminals:

```bash
# terminal 1: the live app (http://localhost:8501)
streamlit run demo/app.py

# terminal 2: the replay, ready as a fallback (http://localhost:8502)
streamlit run demo/app.py --server.port 8502 -- --replay demo/replays/hf_adaptive_final
```

The replay is a run of the r3 code made on Dec 5 (correct, 4 questions, all 10 audit patients passed in round 1).
Its answers come from the development task's simulated user, not from the live script below: only the core
heart-failure codes count, and a death before day 30 leaves the discharge out. If you switch to it, read the
answers on screen rather than the script. `demo/replays/hf_adaptive` (Dec 3, the frozen system) is the older
replay; it has a failed audit round and its repair.

Keep the live app in the front browser tab and the replay in a second tab. Close other apps; turn off
notifications.

## The script (3:30 live, after slide 8 of 13 in Present mode, System Overview (its footer says 9): 0:15 to switch, 3:30 live, 0:15 back)

The request is preloaded: "Predict 30-day readmission among adults with heart failure." The system is
`adaptive` (sidebar) and **Reuse cached LLM replies** is unticked. Press **Run** at about 3:05:45. Model time
is about 75 s on the r3 code (the Dec 5 check run: 8 calls, 75 s); the run waits at each question until you
click, so the human answers add about a minute. Phase times below come from that run (`hf_adaptive_final`).

- **0:00–0:05, triage call.** Name the request from slide 2. Point at the sidebar: claude-sonnet-5-5 at effort
  low, tools over MCP, caps of 4 questions, 600,000 tokens and 3 repair rounds. The step tracker's "Now:" line
  shows each model call.
- **About 0:05, section 1, Triage.** "Triage lists the decisions the request leaves open and calls the
  specialists it needs, with a reason for each one it calls or skips." (In the saved run: cardiology called;
  critical care, lab, nephrology and pharmacy skipped.)
- **0:05–0:50, proposals (about 45 s of waiting).** The planner and the specialists draft their fields and
  questions; code checks the drafts against the decision catalogue for this kind of task. Design choice 1: "Each field of the spec has one owner;
  code enforces who may write it and never overwrites the user's answers. The agents propose; code decides."
- **About 0:50–1:55, section 2, Questions.** Design choice 2 on the first card (about 25 s): "Two options, a
  concrete patient, and the label that patient gets under each. Code rejects any question without such a
  patient, and there are at most four." Then about 13 s per card; tie the censoring card to patient B and
  the day-30 card to patient A. Answer with the scripted story: every stay is a sample; include the
  combination heart-failure codes; death at home before day 30 is a negative; day 30 counts; a transfer to
  another hospital at discharge stays in (in the check run the catalogue asked this as the fourth card). Read
  the options in the card itself: the buttons cut them at 60 characters.
- **1:55–2:25, sections 3 and 4.** "Every field shows who decided it." The step tracker shows "Codes for your
  answers": the specialist that owns the codes question turns your answer into demo codes, and code checks
  each one. The config appears about 13 s after the last answer, with the rows and positives it gives on the
  demo data. While the auditor finishes, design
  choice 3: "The auditor wrote its patients from the spec, in parallel, and never saw this config." One
  reliability sentence: "Preflight runs before every demo, Retry resumes from the completed calls, and a
  replay is labelled as one."
- **About 2:25–2:40, sections 5 and 6, Audit and Result.** If a round failed, open it, read the FAIL row
  (expected against produced) and the failure-review table (the verdict and where code sent it); then the
  round that passed. Result: samples, positives, prevalence, calls, tokens and time.
- **2:40–3:30, walkthrough.** Scroll back to one question card and to the spec's "decided by" column. Close
  with "one request, four questions, a little over a minute of model time, and a config tested on synthetic
  boundary patients". If round 1 passed, say: "All the audit patients passed the first time." (Slide 12 says
  plainly that on the evaluation tasks the audit caught none of the wrong multi-agent runs; do not claim more.) Never quote the replay's
  numbers during a live run.

**Time box.** If no audit round is on screen by 3:08:35, switch to the replay, press **Show all**, narrate
sections 5 and 6 in 30 s, and be back on the slides by 3:09:25.

**Only if the 2:35 pm check run took over 2 minutes of model time:** press **Run** at about 2:59 during
setup and let it wait at the first question, then start the demo at section 1 and say that the run was
started at the top of the slot. (Starting earlier saves nothing more: the run waits for the answers.)

## When something goes wrong

| What you see | What to do |
|---|---|
| Red box "The run stopped: …" | Press **Retry**. Completed model calls are reused, so it resumes quickly. |
| Nothing moves for more than about 30 s | Wait once more; then press **Stop** and **Run**, or switch to the replay. |
| No network, or the model is unavailable | Switch to the replay tab and say: "This is a replay of a run recorded earlier; nothing on this screen is computed live." Press **▶ Play**. |
| The browser or the app crashes | Play the backup recording and say that it is a recording. |

The replay shows a yellow **REPLAY** banner; leave it visible.

## Afterwards

To keep a good live run for later, save it as a replay (demo-data rows are stripped):

```bash
python -m clinforma.live save results/runs/<run_id> demo/replays/<name>
```
