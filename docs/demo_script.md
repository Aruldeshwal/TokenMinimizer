# Five-Minute Demo Script

A shot-by-shot plan for the recording. It is written to be performed, not read: each beat has a screen action, a line to say, and the number that must appear.

**Target length:** 4:50–5:00. **Resolution:** 1280×720 minimum. **Audio:** speak at ~140 words per minute; the narration below is timed for that.

## 1. Pre-Recording Checklist

Run these 15 minutes before recording.

- [ ] `make demo` completed; both servers running.
- [ ] `python backend/scripts/seed_decisions.py` applied the two accepted and one rejected decisions.
- [ ] Browser zoom 100%, window 1440×900, bookmarks bar hidden.
- [ ] Dark theme active (better contrast on video).
- [ ] Only two tabs open: dashboard, and `localhost:8000/docs` (never shown unless something fails).
- [ ] Notification suppression on (Windows Focus Assist / Do Not Disturb).
- [ ] `/summary` returns the reference numbers (verify once).
- [ ] A second browser profile with a clean state is available as a fallback.
- [ ] Recording software captures system audio and the browser tab only.

## 2. The Script

### 0:00 – 0:35 — Problem

**Screen:** dashboard, top of page, no interaction.

**Say:**

> "Company XYZ has a visibility gap. Finance sees the AWS bill, engineering sees Datadog and OTEL, and AI usage lives in gateway logs. Nobody can answer: which specific change saves money without breaking performance or quality? That gap gets worse as Bedrock usage grows, because a token bill tells you nothing about whether the tokens were needed."

**On screen:** hover the KPI strip left to right as you speak, without clicking.

### 0:35 – 1:15 — Architecture in one breath

**Screen:** open `docs/system_architecture.md` in a viewer, or show a single prepared slide of the four-layer diagram. Return to the dashboard by 1:15.

**Say:**

> "Three inputs — CUR for billed cost, hourly telemetry for utilization and latency, and gateway logs for tokens, model, retries, and cache hits. DuckDB joins them and reconciles the two AI cost views: the gateway prices every request, CUR proves what was actually billed, and the difference is published as drift instead of hidden. Eleven detectors then run over the marts. Eight are required; three complete the assignment's action list. Each produces a saving, an impact rating, a calibrated confidence score, and a rationale. Everything is advisory — acceptance creates an approved change record, never an AWS mutation."

### 1:15 – 1:45 — Data and a fresh run

**Screen:** click `Re-run analysis`.

**Say:**

> "This is a deterministic thirty-day dataset with four services and one untagged caller, and the inefficiencies are planted in the raw rows — an oversized instance, an always-on staging box, an uncached prefix, a retry storm, async traffic on on-demand pricing."

**On screen:** spinner, then the toast `12 recommendations · $18,449.59 identified`. KPIs refresh.

**Say:**

> "Twelve recommendations, eighteen thousand four hundred and fifty dollars a month — twenty-eight point seven percent of spend. Re-running is idempotent: same IDs, decisions preserved."

### 1:45 – 2:45 — The flagship AI recommendation

**Screen:** click the first row (`Enable prompt caching for 96,199-token prefix on rag-support-bot`). Drawer opens.

**Say:**

> "The top item is prompt caching. Eighty-nine point one percent of this bot's nine hundred thirty-three daily requests share the same ninety-six-thousand-token policy and corpus prefix, and the gateway shows zero cache reads. Bedrock bills cached reads at ten percent of input price."

**On screen:** point to `Saves $4,820.49/mo`, `Low risk`, `92%`, then the before/after table (`$11,200.00 → $6,379.51`), then the rationale and the evidence list.

**Say:**

> "The confidence is high because the math is deterministic — it is token arithmetic, not a statistical guess. The impact is low and the summary says why: time-to-first-token improves, output quality is unchanged. Every number in the rationale is in the evidence payload, so an engineer can check it without trusting me."

### 2:45 – 3:25 — An infrastructure trade-off

**Screen:** close the drawer, filter `Infrastructure`, open `Rightsize m5.24xlarge to m5.12xlarge on checkout-api`.

**Say:**

> "On the infrastructure side, this node runs at fourteen percent p95 CPU and thirty percent memory over thirty days. The engine picks the smallest smaller size that still keeps projected p95 within its sixty-percent CPU and seventy-percent memory ceilings — here that is m5.12xlarge, where projected CPU rises to twenty-eight percent and memory to sixty percent. Impact is medium because it is production and a two-step downsize, and confidence is eighty-four, not ninety, because utilization has some spread: p95 over p50 is one point four."

**On screen:** show the target instance (`m5.12xlarge`), p95 values, projected p95 CPU (`28%`), and note the sibling worker Graviton migration (`m6g.24xlarge`, `standalone` here because its 58% CPU isn't rightsized; `incremental_to` applies whenever both fire on one instance).

**Say:**

> "Graviton is computed on top of the rightsized baseline, so the two savings never double count. That is an invariant the tests enforce, not a convention."

### 3:25 – 4:05 — Accept, reject, audit

**Screen:** open the top caching recommendation again. Type `Approved for Q1; Bedrock caching enabled.` Click `Accept recommendation`.

**Say:**

> "Accepting is a governance action."

**On screen:** toast `Accepted · $4,820.49/mo added to accepted savings`; the accepted KPI moves from `$4,200.00` to `$9,020.49`; the status pill changes.

**Screen:** scroll the drawer to audit history.

**Say:**

> "The audit row captures the actor, the note, the timestamp, and a snapshot of the recommendation as it was — so a later recalculation cannot rewrite history."

**Screen:** close the drawer, filter `Status = Rejected`, open the `doc-summarizer` routing item.

**Say:**

> "And rejection is a first-class outcome. This routing recommendation is worth twenty-four hundred a month, but the owner rejected it because of a quality regression on legal summaries. The item stays visible, the reason stays attached, and the savings stay out of the accepted total. That is the difference between a cost report and a decision system."

### 4:05 – 4:30 — Reconciliation and shadow spend

**Screen:** click the reconciliation chip in the header (`OK · 4.96% drift`). Modal opens.

**Say:**

> "The gateway prices requests; CUR is the bill. Overall they differ by four point nine six percent — under the warning threshold — while one Haiku model row is flagged at nine point three percent. There is also twelve hundred dollars of Bedrock spend with no gateway traffic at all: shadow AI from a notebook calling the SDK directly. We surface it rather than silently attributing it to a service."

**On screen:** point to the per-model rows and the shadow-spend row.

### 4:30 – 5:00 — Production path and close

**Screen:** close the modal, return to the full table.

**Say:**

> "In production the shape does not change: S3 and Athena replace local Parquet, scheduled jobs replace in-process runs, and acceptance opens a Terraform pull request instead of writing a record. The known gaps are honest — heuristic confidence, exact-prefix caching only, synthetic data, and advisory-only execution. What exists today is the join, the math, the explainability, and the governance loop. Thank you."

## 3. Numbers You Must Say Correctly

| Number | Value |
|---|---|
| Total spend | $64,200 |
| Infra / AI split | $41,000 / $23,200 |
| Identified savings | $18,449.59 (28.7%) |
| Accepted before / after | $4,200.00 → $9,020.49 |
| Top saving | $4,820.49 |
| Top confidence | 92% |
| Rightsizing saving | $1,620.00 |
| AI waste | 31.4% ($7,284.79) |
| Drift | 4.96% |
| Shadow spend | $1,220 |
| Recommendations | 12 (9 pending, 2 accepted, 1 rejected) |

## 4. Timing Discipline

| Segment | Budget | If you run over |
|---|---|---|
| Problem | 35 s | Cut the "gap gets worse" sentence |
| Architecture | 40 s | Skip the layer-by-layer detail; keep the three inputs and reconciliation |
| Data + run | 30 s | Skip the dataset description, keep the toast number |
| Caching deep dive | 60 s | Cut the TTFT explanation |
| Rightsizing | 40 s | Keep only the headroom and no-double-count point |
| Accept/reject | 40 s | Cut the audit narration, show the row |
| Reconciliation | 25 s | Keep drift and shadow only |
| Close | 30 s | Never cut the limitations sentence |

## 5. What Not to Do

- Do not read the rationale aloud verbatim; paraphrase and point.
- Do not open DevTools, a terminal, or `/docs` on camera.
- Do not apologise for the synthetic dataset; state it once as a deliberate choice.
- Do not claim automation that does not exist. "Advisory only" is a feature, not a gap.
- Do not scroll fast. The viewer needs a beat to read each number.

## 6. Screen Hygiene

- Cursor parked away from numbers you are quoting.
- No hover tooltips left open across a cut.
- If you use a slide for the architecture, it must match `system_architecture.md` exactly.
- Keep the table scrolled to the top when returning from the drawer so the ranking is visible.

## 7. Fallback Path

If ingestion fails on camera:

1. Do **not** debug live. Say: "The dataset is already loaded; I'll use the completed run."
2. Refresh the dashboard. The last successful run's data remains in SQLite.
3. Continue at 1:45 (caching deep dive) and skip the `Re-run analysis` beat.
4. If the API is down entirely, switch to the second browser profile with a pre-recorded successful session, or restart `make demo` off-camera and resume from 1:45.

If a decision fails:

1. Show the inline error briefly and say: "The API rejected the transition — that's the guard working."
2. Use the already-accepted retry recommendation to make the audit and KPI point instead.

## 8. Post-Recording Check

- [ ] Duration under 5:10.
- [ ] Audio intelligible at normal volume; no keyboard noise.
- [ ] Every number in the table above was stated correctly.
- [ ] The one-page document is attached or linked alongside the video.
- [ ] The video filename follows `TokenMinimizer-Demo-<date>.mp4`.
