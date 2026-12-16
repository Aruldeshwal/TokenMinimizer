# Assignment Defence & Interview Prep

## 1. Two-Minute Pitch

> "Company XYZ can see what it spends and what its systems do, but not which spend is unnecessary. CUR shows cost per resource and model, telemetry shows utilization and latency, and AI gateway logs show tokens, model choice, retries, and cache hits per application. Nobody joins them.
>
> I built TokenMinimizer. It ingests all three into DuckDB, joins infrastructure cost to hourly telemetry on resource ID, and for AI it prices every gateway attempt from a versioned price book, then reconciles that against CUR Bedrock actuals. The gap is published as drift, and Bedrock spend with no gateway traffic is surfaced as shadow AI rather than silently assigned.
>
> Eleven detectors run over the marts — five infrastructure, six AI — covering rightsizing, Graviton migration, scheduling, commitment coverage, consolidation, model routing, prompt caching, context trimming, retry and loop waste, batch offload, and provisioned throughput. Each emits a monthly saving, an impact rating, a calibrated confidence score, and evidence. Ranking is savings times confidence times an impact multiplier, so a certain small win outranks a speculative large one. Overlapping recommendations declare an incremental basis so savings are never double counted.
>
> Owners accept or reject with a note, and every decision appends an immutable audit row with a snapshot. The engine never mutates AWS — it is advisory by design.
>
> On a deterministic thirty-day dataset with planted inefficiencies it recovers exactly twelve recommendations totalling eighteen thousand four hundred and fifty dollars a month — twenty-eight point seven percent of spend — with the reconciliation identity holding to the cent, and negative controls proving spiky workloads and multi-step agents are not flagged."

## 2. Anticipated Questions

### Q1. How do you attribute Bedrock costs to applications when CUR has no application dimension?

**Answer.** "CUR tells me what was billed per model and day; the gateway tells me which app made each request. I don't allocate by token share, because that ignores token type — input, output, cache reads, and cache writes have different prices. Instead the gateway prices each attempt from a versioned price book. That per-app cost is authoritative for unit economics because it reflects what a caching or routing change would actually save. Then I reconcile it against CUR per model-day: the difference is drift, allocated proportionally across apps, and Bedrock with no gateway traffic is reported separately as shadow AI spend. The identity `attributed + shadow = CUR` holds to the cent, and when drift exceeds five or fifteen percent the recommendation confidence is capped so a data-quality problem doesn't masquerade as a confident saving."

### Q2. How do you prevent a model-routing recommendation from degrading quality?

**Answer.** "Three layers. First, eligibility: only requests with short, low-variance outputs — under 150 completion tokens and a coefficient of variation under 0.5 — where the routing matrix covers that task class. Agent and reasoning steps are never routed. Second, framing: these carry a medium impact rating, so the priority multiplier pushes them down, and the drawer tells the owner a shadow evaluation on sampled prompts is required before rollout; the evidence carries up to ten salted prompt hashes so that evaluation can be run without storing prompt text. Third, governance: in the demo, the doc-summarizer routing recommendation worth twenty-four hundred a month is rejected by its owner for a quality regression on legal summaries, and that rejection stays visible. The tool's job is to make that trade-off explicit, not to overrule it."

### Q3. Why gateway-authoritative pricing rather than proportional allocation from CUR?

**Answer.** "Proportional allocation cannot support the product's flagship recommendation. Prompt caching saves money on prefix tokens specifically; if all input tokens are treated as equally priced, you can't tell what caching would save. Pricing the attempt lets the engine separate input, output, cache-read, and cache-write tokens, charge cache writes at 1.25× and reads at 0.1× for Claude on Bedrock, and compute the saving honestly. CUR still governs the total — that's what reconciliation is for."

### Q4. Why rank by savings × confidence × impact instead of raw dollars?

**Answer.** "Raw savings surfaces high-risk, low-certainty changes at the top — downsizing a spiky database on two weeks of data, or routing a premium model without an evaluation. One bad recommendation and engineers stop opening the tool. Weighting by confidence and impact puts quick wins like scheduling, caching, and retry fixes at the top, while a finance user who only wants the biggest number can sort by savings in one click. The formula is simple and shown in the UI; it's a judgement made explicit."

### Q5. How is confidence computed? Isn't 92% just a made-up number?

**Answer.** "Every rule has a base confidence reflecting how deterministic its evidence is — prompt caching is 92 because it's token arithmetic on observed prefixes; context trimming is 68 because the thirty-percent recovery factor is a prior, not a measurement. That base is multiplied by an observation-window factor and a stability factor derived from the p95-to-p50 spread, then capped at 85 if CUR-to-gateway drift exceeds five percent and 70 above fifteen percent. It's a calibrated judgement about whether the saving is real and achievable, not a promise that the change succeeds operationally. I'd backtest it against realized savings in the next phase."

### Q6. How do you avoid double counting when several rules touch the same resource?

**Answer.** "Initially by design: context trimming excludes prefix tokens, which belong to caching; retry waste counts duplicate attempts only; routing applies to a request subset. And explicitly where rules overlap: Graviton savings are computed on the post-rightsizing cost and carry `basis = incremental_to:<rightsizing id>`. A validation invariant asserts that no two active recommendations on the same resource count the same dollars, and if the parent is rejected the incremental one is recalculated against current state on the next run."

### Q7. How do you distinguish a legitimate multi-step agent from a runaway retry loop?

**Answer.** "Two disjoint patterns only. Explicit retries where `retry_attempt >= 2` — the initial attempt is 1. And identical-prompt loops: within one trace, the same full-prompt hash repeated with increasing step index and gaps under ten seconds. A five-step agent calling five different prompts is not flagged; a trace repeating one prompt five times in eight seconds is flagged four times. Rows already counted as retries are excluded from the loop count."

### Q8. What stops the rightsizing detector from recommending a dangerous downsize?

**Answer.** "p95 not average, a fourteen-day minimum window, both CPU and memory headroom, and a target size chosen from p95 with sixty-percent CPU and seventy-percent memory headroom ceilings - the smallest smaller size that still keeps projected p95 within both ceilings, so we do not leave savings on the table. Here m5.24xlarge at fourteen percent CPU and thirty percent memory goes to m5.12xlarge, not m5.8xlarge which would breach the memory ceiling. If p95 over p50 exceeds two, the rule refuses to fire. The ratio also reduces confidence for moderately spiky workloads. There's a negative-control test for a spiky API with average CPU fifteen percent and p95 of seventy-two; it must produce nothing."

### Q9. Why DuckDB rather than Spark or Athena?

**Answer.** "The prototype has to run on any laptop with no AWS account and no cluster — DuckDB reads Parquet directly and runs real SQL window functions in-process. The important part is that the marts are named, grained, and documented, so production swaps the execution engine to Athena or Snowflake without changing the detector logic. Spark for a hundred thousand rows would be operational weight for no benefit, and Athena needs an account and credentials, which turns a demo into a credential test."

### Q10. Why not use an LLM to find the savings and write the rationale?

**Answer.** "Three reasons: determinism, auditability, and circularity. A cost-optimization tool whose numbers change between runs can't be tested or trusted. An LLM-generated rationale that isn't tied to evidence is exactly the kind of unverifiable advice engineers ignore. And spending model tokens to tell someone their model tokens are too expensive is a bad look. Every number in a rationale is in the evidence payload; that's only possible with deterministic rules."

### Q11. How do you know the recommendations are right?

**Answer.** "The dataset is constructed with known ground truth. Inefficiencies are planted in the raw rows, not aggregates, and the validation plan publishes the exact twelve recommendations the engine must recover, within five percent per item and half a percent on the total, plus the reconciliation identity. Negative controls cover the dangerous false positives. Invariant tests run on every ingestion regardless of the numbers. And there's a sensitivity sweep — moving each threshold twenty percent may change the set by at most one item — because a rule set that collapses under a small perturbation isn't robust."

### Q12. How would this scale to terabytes of CUR and OTEL in an enterprise?

**Answer.** "The four-layer shape doesn't change. S3 CUR 2.0 and Firehose gateway logs land in a data lake queried by Athena or dbt-on-Snowflake; detectors become one scheduled task each under Step Functions or Airflow; Aurora replaces SQLite; the API is unchanged. The design choices that matter at scale are already here: Parquet-native marts, detectors as pure functions of named tables, deterministic IDs for upserts, and an ingest that's idempotent."

### Q13. What about security and privacy of prompts?

**Answer.** "Raw prompt and completion text are never stored. The gateway hashes at the edge — salted SHA-256 truncated to sixteen hex characters — and sends only token counts and hashes. A privacy test introspects every table and response for forbidden text columns. Access is read-only, with an explicit deny on mutating AWS actions. And acceptance is advisory: it writes an approved change record and an immutable audit row, never an API call to terminate or resize anything."

### Q14. What are the biggest weaknesses of the prototype?

**Answer.** "Be specific. Synthetic data means thresholds are untuned priors; confidence is heuristic until backtested against realized savings; caching detection is exact-prefix only so semantic duplicates are missed; consolidation and provisioned-throughput target selection are deliberately simple; shadow AI is detected but not attributable without gateway coverage; and there's no realized-savings tracking yet. Each maps to a phase in the roadmap. Saying this plainly is better than pretending eleven rules cover every case."

## 3. Five-Minute Demo Outline

Full shot-by-shot script with timings, narration, numbers, and fallback: `demo_script.md`.

| Time | Beat | Key number |
|---|---|---|
| 0:00–0:35 | Problem and visibility gap | — |
| 0:35–1:15 | Four-layer architecture, reconciliation, advisory | — |
| 1:15–1:45 | Re-run on deterministic dataset | 12 recs, $18,450 |
| 1:45–2:45 | Caching deep dive in the drawer | $4,820.50, 92%, $11,200 → $6,379.50 |
| 2:45–3:25 | Rightsizing and no-double-count with Graviton | $1,620, 84%, medium |
| 3:25–4:05 | Accept and reject; audit history | $4,200 → $9,020.50 |
| 4:05–4:30 | Reconciliation chip and shadow spend | 4.96% drift, $1,220 |
| 4:30–5:00 | Production path and limitations | — |

## 4. Questions to Ask the Interviewer

- How is AI spend attributed to teams today — gateway, tags, or a showback model?
- Which commitment instruments are in use, and who owns the Savings Plan purchase decision?
- Who is the intended decision-maker for a model-routing recommendation: the service owner or a central AI platform team?
- What would "realized savings" need to look like for finance to accept the numbers?
- How much tagging coverage exists on EC2 and RDS today?

## 5. If Asked to Go Deeper on the Code

- Walk `recommendation_rules.md` for one infra rule and one AI rule, then the matching detector file.
- Show `validation_plan.md` §3 (truth table) next to the golden snapshot in `backend/tests/golden/`.
- Show `test_attribution.py` asserting `attributed + shadow == cur`.
- Show `test_detectors_infra.py` negative control for the spiky API.
- Show the decision transition test: same decision twice appends no audit row; decision on resolved returns 409.
