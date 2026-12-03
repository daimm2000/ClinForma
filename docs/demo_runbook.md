# Demo runbook (Dec 7)

The demo is a live, end-to-end run of the core use case (brief §8). A live run scores higher than a recording;
the replay and the recording are fallbacks, and each is labelled as such on screen.

## Before the day

- Record the backup video of one full live run (QuickTime: File > New Screen Recording). Start it with a title
  card or say aloud: "This is a recording of a live run made on <date>."
- Rehearse twice, including the switch to the replay.
- For quick rehearsals, tick **Reuse cached LLM replies (rehearsal)** in the sidebar: a run you have already
  made then plays back from the cache in a few seconds. Untick it for the real demo.

## 30 minutes before the slot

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
streamlit run demo/app.py --server.port 8502 -- --replay demo/replays/hf_adaptive
```

Keep the live app in the front browser tab and the replay in a second tab. Close other apps; turn off
notifications.

## The script (about 5 minutes)

The request is preloaded: "Predict 30-day readmission among adults with heart failure." The system is
`adaptive` (sidebar). Press **Run**. A live run takes about 1–2 minutes; talk through each section as it fills.

1. **Triage** (section 1). "Triage reads the request and lists which decisions it leaves open. It calls the
   cardiology specialist for heart failure and skips the others, with a reason for each."
2. **Questions** (section 2). "These are the only questions the user sees, at most four. Each comes with a
   concrete patient whose label differs between the two answers. Here: readmitted exactly on day 30, positive
   or not?" Answer as the clinician would (for the scripted story: day 30 counts; every stay is a sample;
   death at home before day 30 is a negative; include the combination heart-failure codes).
3. **Spec** (section 3). "Every field shows who decided it: the request, the user, the planner or a
   specialist. Code enforces who may write which field."
4. **Config** (section 4). "The implementer turns the spec into an ACES config. It must run on the demo
   data before anyone tests it."
5. **Audit** (section 5). "The auditor wrote these patients from the spec, without seeing the config. If a
   patient fails, a review step decides whether the config, the spec or the expectation is wrong, and code
   sends it to the right agent. Then every patient runs again." Point at the round that failed and the round
   that passed.
6. **Result** (section 6). "The final cohort on the demo data: rows, positives, and the cost of the run."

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
