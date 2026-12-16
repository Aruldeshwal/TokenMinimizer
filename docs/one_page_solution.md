# One-Page Solution — TokenMinimizer

*Export target: exactly one A4/US-Letter page. See §Export notes. Body is ~540 words.*

---

## Problem

XYZ can see what it spends and what its systems do, but not which spend is unnecessary. CUR shows billed cost per resource and model; telemetry shows utilization and latency; AI gateway logs show tokens, model choice, retries, and cache hits per application. No system joins them, so infrastructure is rightsized by intuition and AI workloads run on the most expensive model regardless of task difficulty.

## Approach

A four-layer pipeline, each layer independently testable:

1. **Ingest.** Normalize CUR 2.0, hourly OTEL/Datadog telemetry, and gateway request logs into a DuckDB warehouse. Quarantine malformed rows and report them; never drop silently.
2. **Attribute.** Join infrastructure cost to telemetry on `resource_id` and day. For AI, price every gateway attempt from a versioned price book (input, output, cache-read, cache-write tokens), then reconcile against CUR Bedrock actuals per model-day. Drift is allocated proportionally and **published**; Bedrock spend with no gateway traffic is reported as *shadow AI spend* rather than guessed at.
3. **Detect and score.** Eleven transparent detectors — five infrastructure, six AI — emit a saving, an impact rating, a confidence score, and an evidence payload. Ranking is `savings × confidence/100 × impact multiplier`, so a certain small win outranks a speculative large one.
4. **Govern.** Owners accept or reject with a note. Acceptance writes an approved change record and an immutable audit row containing a snapshot of what they saw. The engine never mutates AWS.

## What it recommends

| Infrastructure | AI |
|---|---|
| Rightsizing from p95 utilization with headroom floors | Route short, low-variance tasks to a cheaper model |
| Graviton migration for architecture-tagged workloads | Enable prompt caching on repeated prefixes |
| Scheduling non-prod outside working hours | Trim excess non-prefix context |
| Savings Plan coverage from the p10 steady-state floor | Eliminate retries and identical-prompt loops |
| Consolidating under-utilized instances | Batch non-real-time traffic |
| — | Match provisioned vs on-demand to load shape |

## Why the numbers can be trusted

- **No double counting.** Overlapping recommendations declare `basis = incremental_to:<id>`; Graviton savings are computed on the post-rightsizing baseline, and context trimming excludes the tokens caching already claims.
- **Confidence is derived, not asserted.** Base confidence is scaled by observation-window completeness and utilization stability, then capped when CUR-to-gateway drift exceeds 5% or 15%.
- **Validation is constructive.** The demo dataset plants known inefficiencies in raw rows; the engine must recover exactly twelve recommendations totalling $18,450/month (28.7% of $64,200), with per-item savings within 5% and the reconciliation identity holding to the cent. Negative controls prove a spiky API is never downsized, a production service is never scheduled off, and a multi-step agent is never flagged as a retry loop.

## Governance and safety

No prompt or completion text is stored — only token counts and salted hashes, enforced by a schema test. Access is read-only; the production IAM policy explicitly denies mutation. Every decision is append-only and snapshotted, so a later recalculation cannot rewrite history.

## Production path

The layer boundaries stay; the engines swap. S3 + Athena replace local Parquet, scheduled jobs replace in-process runs, Aurora replaces SQLite, and acceptance opens a Terraform pull request behind normal code review. Next steps are semantic-cache detection, per-workload threshold learning from accept/reject history, and real CUR ingestion with tag-governance reporting.

**Limitations stated plainly:** 30-day estimates without seasonality, heuristic confidence, exact-prefix caching only, synthetic demo data, and advisory-only execution.

---

## Export Notes

To produce the PDF/Word deliverable:

1. Paste this file into a document with 2 cm margins, 10.5 pt body, 13 pt headings, single spacing.
2. Keep the table; drop the export notes section.
3. Verify it is one page before sending. If it overflows, cut the "Production path" paragraph to two sentences rather than shrinking the font below 10 pt.
4. Name it `TokenMinimizer-Solution.pdf`.
