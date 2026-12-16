# Technical Difficulties & Mitigations

Each entry states the problem, why the naive approach fails, the mitigation implemented, and how it is verified.

## 1. Bridging the Granularity Gap Between CUR and AI Logs

**Difficulty.** CUR reports Bedrock spend by account, model, and region. Token counts, retries, cache hits, and latency exist only per request in gateway logs. A row-level join is impossible: there is no shared key below `(day, model)`.

**Why the naive fix fails.** Two tempting shortcuts both distort the answer. Joining on model alone assigns every app the same unit cost, so a team using a cheap model looks identical to a team using an expensive one. Trusting CUR alone loses the application dimension entirely, which is the whole point of the product.

**Mitigation.** Gateway-authoritative pricing with CUR reconciliation (`data_schemas.md` §6.1):

1. Price every gateway attempt from a versioned price book, distinguishing input, output, cache-read, and cache-write tokens.
2. Aggregate to `(day, model)` and compare against CUR Bedrock actuals.
3. Allocate the residual drift proportionally across apps by their share of gateway cost, so attributed costs sum to the billed total.
4. Surface CUR spend with no gateway traffic as **shadow AI spend** instead of silently assigning it.
5. Cap recommendation confidence when a model's window-level drift exceeds 5% or 15%.

**Verification.** `test_reconciliation.py` asserts `Σ attributed_cost + shadow_ai_spend == cur_ai_spend` within $0.01, and that planted drift produces the expected `warning`/`critical` classifications.

**Residual risk.** Apps that bypass the gateway remain invisible except as shadow spend; the UI makes that visible but cannot attribute it.

## 2. Avoiding False-Positive Rightsizing on Spiky Workloads

**Difficulty.** A bursty API can average 15% CPU while hitting 70% at peak. Downsizing on the average causes latency incidents.

**Mitigation.**

- Use **p95**, never average, as the utilization signal.
- Require a 14-day minimum observation window.
- Require both CPU and memory headroom before downsizing.
- Compute the target size from p95 with explicit headroom ceilings (60% CPU, 70% memory).
- Feed the `p95/p50` ratio into `stability_factor`, lowering confidence for spiky workloads.
- Refuse to fire at all when `p95/p50 > 2.0`.

**Verification.** Fixture `spiky_api` has average CPU 15% and p95 72%; the detector must emit nothing. Fixture `steady_oversized` must emit exactly one recommendation with the expected target type.

## 3. Distinguishing Legitimate Agents from Runaway Loops

**Difficulty.** Multi-step agents legitimately call the model several times per user request. A naive "more than one call per trace" rule flags every agent as waste.

**Mitigation.** Two disjoint patterns only:

- **Explicit retries:** `retry_attempt >= 2` (1 = initial attempt). These are unambiguously duplicate attempts.
- **Identical-prompt loops:** within one `trace_id`, the same `prompt_hash`, increasing `agent_step_index`, and consecutive gaps under 10 seconds. Different prompts in the same trace are treated as legitimate steps.

Rows counted in the retry pattern are excluded from the loop pattern so waste is never double-counted.

**Verification.** `test_retry_detector.py` includes a 5-step agent trace with five distinct prompts (expect zero waste) and a trace that repeats one prompt five times within 8 seconds (expect four wasted attempts).

## 4. Preserving Decisions Across Repeated Ingestion

**Difficulty.** Re-running analysis on fresh telemetry must refresh savings and confidence without resetting accepted or rejected items to pending, and without losing audit history.

**Mitigation.**

- Deterministic IDs: `rec_` + `sha256(rule_type|service_name|resource_identifier)[:10]`.
- Upsert on that ID; update metric fields only.
- Never touch `status`, `basis`, or `decision_audit` during ingestion.
- Mark recommendations that stop firing as `resolved` rather than deleting them, and exclude them from savings totals.
- Restore the previous decision if a resolved recommendation fires again.

**Verification.** `test_reingest.py` runs ingestion twice, accepts a recommendation in between, and asserts identical IDs, unchanged status, unchanged audit length, and refreshed savings.

## 5. Static Thresholds and Cold Start

**Difficulty.** A rule-based engine has no labelled history, so thresholds are priors. Too loose and the tool cries wolf; too tight and it finds nothing.

**Mitigation.**

- Thresholds live in `rules.yaml`, are returned by `GET /reference/rules`, and are shown in the UI so a recommendation's basis is inspectable.
- Confidence, not the threshold, carries the uncertainty: a borderline case still appears but ranks lower.
- The validation plan defines a sensitivity sweep: ±20% on each threshold must not change the reference recommendation set by more than one item (`validation_plan.md` §6).
- Owner decisions are stored in a form that can later train per-workload thresholds (roadmap Phase 2).

**Residual risk.** Real environments will need a tuning period; the demo should say so rather than pretend otherwise.

## 6. Day Boundaries and Timezones

**Difficulty.** CUR timestamps are UTC, telemetry may be exported in local time, and "non-working hours" is a local concept. Mixing them shifts savings by hours and breaks the schedule rule.

**Mitigation.**

- Everything is normalized to UTC at ingestion.
- The scheduling rule evaluates the configured `active_window` in an explicit `timezone` (`America/New_York` by default) and converts to UTC before comparison.
- `usage_date` is always derived in UTC, and the reconciliation join uses the same derivation on both sides.

**Verification.** `test_schedule_timezone.py` runs the same fixture under two timezones and asserts the off-hours fraction changes accordingly, and that a DST transition week does not produce 23- or 25-hour artifacts.

## 7. Hash-Based Repeat Detection and Privacy

**Difficulty.** Detecting repeated prompts requires comparing prompt content, but storing prompt content is prohibited.

**Mitigation.** Salted SHA-256 hashes computed at the gateway, truncated to 16 hex chars. Grouping happens on the hash. The salt is per deployment. Raw text never enters the pipeline, and a schema test enforces the absence of text columns.

**Residual risk.** 64-bit truncation can theoretically collide; inside a single deployment with thousands of distinct prefixes the probability is negligible, and a collision only merges two cache groups rather than leaking content.

## 8. Double Counting Across Rules

**Difficulty.** Rightsizing and Graviton migration can both target the same instance. Prompt caching and context trimming both reduce input tokens. Summing their savings overstates the opportunity.

**Mitigation.**

- Every recommendation declares `basis`: `standalone` or `incremental_to:<rec_id>`.
- Graviton savings are computed on the post-rightsizing cost when both fire.
- Context trimming excludes `prefix_tokens`, which are the caching rule's territory.
- Tests assert the disjointness invariant for every pair of active recommendations on the same resource (`scoring_model.md` §4).

## 9. Memory and Runtime on Larger Files

**Difficulty.** A real CUR export is far larger than the demo dataset; loading it into pandas defeats the purpose of DuckDB.

**Mitigation.**

- Query Parquet directly with DuckDB; never materialize raw rows in Python.
- Persist only aggregated marts.
- Reference dataset ingestion completes in under 10 seconds; the architecture scales by pointing DuckDB at a partitioned directory rather than by changing code.
- Detector result sets are capped at 25 rows per rule so a pathological dataset cannot flood the API.

## 10. Demo Failure Modes

**Difficulty.** A live demo can fail on a missing dataset, a port conflict, or a stale database.

**Mitigation.** `make demo` is idempotent: regenerates data if absent, resets the state DB only when `RESET=1`, and refuses to start if port 8000 is occupied. The recording is made from a pre-warmed run, and `demo_script.md` includes a fallback path that uses cached API responses if ingestion fails on camera.
