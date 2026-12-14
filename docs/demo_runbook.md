# Demo runbook (Dec 7)

The demo is a live, end-to-end run of the core use case (brief §8). A live run scores higher than a recording;
the replay and the recording are fallbacks, and each is labelled as such on screen.

**Model (Dec 7, Howie's request).** The demo runs on Gemini 3.8 Flash on Vertex AI (thinking low), billed to the
Google Cloud education credit, so that the live run does not draw on the Claude subscription. The evaluation on the
slides used Claude Sonnet 5.5; say so in one sentence (below). The model chip at the top of the page names the
model. To switch back to Claude, open the sidebar (the arrow at the top left) and set **Model** to Claude Sonnet
5.5 (Claude CLI), or start the app with `-- --provider claude_code`.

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
python scripts/preflight.py          # all checks must pass, including the live Gemini call
# only if you will switch to Claude: python scripts/preflight.py --provider claude_code
```

Then open two terminals:

```bash
# terminal 1: the live app (http://localhost:8501)
streamlit run demo/app.py

# terminal 2: the replay, ready as a fallback (http://localhost:8502)
streamlit run demo/app.py --server.port 8502 -- --replay demo/replays/hf_adaptive_gemini
```

The replay is a Gemini run of the r4 code made through the demo page on Dec 7 at 12:58 (main now holds r6, which only moves a question about ICU code sets to the end, so this run is unaffected) (4 questions, all 9
audit patients passed in round 1, 55 samples and 16 positive on the demo data). Its answers: any admission counts
as a readmission, the combination heart-failure codes count, the diagnosis must be on the index stay, and every
stay is a sample. It was not scored against a reference. Its clock, activity feed and final banner show agent time (the recorded
waits for the answers are taken out), so it ends at 1:43. Its answers are its own: read them on screen rather than
the script. `demo/replays/hf_adaptive_final` (Dec 5, Claude Sonnet 5.5, correct, 4 questions, all 10 audit
patients passed in round 1) is the Claude replay; `demo/replays/hf_adaptive` (Dec 3) has a failed audit round and
its repair.

Keep the live app in the front browser tab and the replay in a second tab. Close other apps; turn off
notifications.

## Presenting from the replay

Say first: "This is a replay of a run recorded today at 12:58; nothing on this screen is computed live." The
yellow REPLAY banner says the same. Playback runs at 1x (about one event every 0.7 s) and stops at each question.

- Press **▶ Play**. Triage and the proposals play for about 20 to 25 s; narrate from the map as in the live
  script (0:00 to 1:00). **Pause** holds the playback; **Step** jumps to the next milestone.
- At each question the card says "Waiting for your answer" and shows both options with the label the example
  patient gets under each. Make the point for that card, then click **Show the recorded answer**: the card moves
  to section 2 with "Your answer" on the recorded option, and the next question follows within a second or two.
- After the fourth answer the rest plays in about 15 to 20 s: the codes, the config (55 samples, 16 positive),
  the audit (9/9 in round 1) and the green banner "Done in 1:43 of agent time."
- **Show all** jumps to the end at any time.

## The script (3:30 live, after slide 8 of 13 in Present mode, System Overview (its footer says 9): 0:15 to switch, 3:30 live, 0:15 back)

The request is preloaded: "Predict 30-day readmission among adults with heart failure." The system is
`adaptive` (the first cell of the bar at the top; the sidebar, collapsed, holds the switches) and **Reuse cached LLM replies** is unticked. Press **Run** at about 3:05:45. On Gemini the
agent time was 43 to 104 s in four check runs on Dec 7: about 45 to 60 s before the first question and about
40 s after the last answer. The run waits at each question until you click, so your answers add about a minute.
The phase times below are estimates from the Dec 7 run (`hf_adaptive_gemini`), with about 15 s per answer.

**What the page shows while you wait.** The map marks the agent that is working (a blue bar, a turning ring and
"working"), ticks the ones that are done, strikes out the specialists that triage skipped and turns amber when it
is your turn. Below it, **Activity** lists each model call and tool call as it happens (for example "Cardiology
calls lookup_codes"), and **Now** explains the current step in one line. The counters show elapsed time, model calls, tokens,
questions answered and test patients passed. Narrate from the map; there is no dead screen.

- **0:00–0:05, triage call.** Name the request from slide 2. Point at the bar at the top: Gemini 3.8 Flash,
  tools over an MCP server, limits of 4 questions, 600,000 tokens and 3 repair rounds. Say once: "The live demo runs on
  Gemini 3.8 Flash; the evaluation you saw used Claude Sonnet 5.5." The map lights Triage.
- **About 0:05, section 1, Triage.** "Triage lists the decisions the request leaves open and calls the
  specialists it needs, with a reason for each one it calls or skips." (In the saved run: cardiology called;
  critical care, lab, nephrology and pharmacy skipped.)
- **0:05–1:00, proposals (45 to 60 s of waiting, on the map).** The specialists that triage called draft their
  fields and questions one after another (the feed shows their `lookup_codes` calls), then the planner; code checks the drafts against the decision catalogue for this kind of task. Design choice 1: "Each field of the spec has one owner;
  code enforces who may write it and never overwrites the user's answers. The agents propose; code decides."
- **About 1:00–2:00, Your turn.** The question appears right under the map, with the agent that asks it, the
  example patient drawn on a timeline (the exact gap between events is written on the axis; a gap of a whole
  number of days, such as +30 d, is filled in amber) and the label that patient gets under each option. Design choice 2 on the first card (about
  25 s): "Two options, a concrete patient, and the label that patient gets under each. Code rejects any
  question without such a patient, and there are at most four." Then about 13 s per card. The questions vary
  from run to run; answer with the scripted story: any admission counts as a readmission; include the
  combination heart-failure codes; the heart-failure diagnosis must be on the index stay; every stay is a
  sample; death at home before day 30 is a negative; day 30 counts; a transfer to another hospital at
  discharge stays in. Read the options in the cards: the buttons cut them at 60 characters. Answered cards
  move to section 2.
- **2:00–2:40, sections 3 and 4.** "Every field shows who decided it." After the last answer the map lights
  the specialist that asked the codes question: it turns your answer into demo codes, and code checks each
  one. The config appears about 15 to 25 s after the last answer, with the rows and positives it gives on the
  demo data. While the auditor finishes, design
  choice 3: "The auditor wrote its patients from the spec, in parallel, and never saw this config." One
  reliability sentence: "Preflight runs before every demo, Retry resumes from the completed calls, and a
  replay is labelled as one."
- **About 2:40–2:55, the green banner, sections 5 and 6.** The banner gives the time split: agent time and the
  time spent waiting for your answers. If a round failed, open it, read the FAIL row (expected against
  produced) and the failure-review table (the verdict and where code sent it); then the round that passed.
  Result: samples, positives, prevalence, calls, tokens and agent time.
- **2:55–3:30, walkthrough.** Scroll back to one question card and to the spec's "decided by" column. Close
  with "one request, four questions, under two minutes of agent time, and a config tested on synthetic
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
| Gemini fails twice (red box after Retry) | Open the sidebar, set **Model** to Claude Sonnet 5.5 (Claude CLI) and press **Run**; or switch to the replay. |
| No network, or the model is unavailable | Switch to the replay tab and say: "This is a replay of a run recorded earlier; nothing on this screen is computed live." Press **▶ Play**; at each question click **Show the recorded answer**. |
| The browser or the app crashes | Play the backup recording and say that it is a recording. |

The replay shows a yellow **REPLAY** banner; leave it visible.

## Afterwards

To keep a good live run for later, save it as a replay (demo-data rows are stripped):

```bash
python -m clinforma.live save results/runs/<run_id> demo/replays/<name>
```
