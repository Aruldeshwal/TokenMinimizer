# Validation Plan

How we prove the engine is right, rather than merely running. This document defines the planted ground truth, the acceptance tolerances, the invariants that must always hold, and the sensitivity checks that keep the detectors honest.

Validation has two jobs: **prove the demo** (the reference dataset produces the documented recommendations) and **prove the logic** (fixtures with known answers pass, and pathological inputs do not produce dangerous recommendations).

## 1. Strategy

| Layer | Method | Why |
|---|---|---|
| Synthetic dataset | Planted inefficiencies with a published truth table | Ground truth exists by construction; no labelled history needed |
| Detector units | Small fixtures per rule with hand-computed expected output | Isolates rule logic from data volume |
| Invariants | Property-style assertions over any run | Catches accounting errors that fixtures miss |
| Golden snapshots | Full run output serialized and diffed | Catches unintended behaviour drift |
| Sensitivity | Threshold perturbation ±20% | Proves the recommendation set is not knife-edge |
| Negative controls | Fixtures that must produce zero recommendations | Proves no false positives |

## 2. Planted Dataset (seed 42, window 2026-11-01 → 2026-11-30)

Every inefficiency is planted in the **raw rows**, not injected into aggregates, so a detector must genuinely find it.

### 2.1 Service Economics

| Service | Env | Infra $/mo | AI $/mo | What is planted |
|---|---|---|---|---|
| `checkout-api` | prod | 18,400 | 0 | Oversized `m5.24xlarge` API node (30-day effective cost $3,240.00; p95 CPU 14%, p50 CPU 10%, p95 mem 30%) → rightsizing to `m5.12xlarge` saves $1,620.00; a second `m5.24xlarge` worker ($3,800.00; p95 CPU 58%, mem 61%) tagged architecture-compatible → `m6g.24xlarge` at 0.8× on-demand price saves $760.00; RDS at p95 CPU 63% (must **not** fire); no Savings Plan coverage |
| `rag-support-bot` | prod | 4,200 | 13,400 | Claude 3.5 Sonnet chat with a repeated 96,199-token policy/corpus prefix on 89.1% of 28,000 monthly requests (`5,000` 5-min TTL windows, `cache_read_tokens = 0`) plus 2,100 `faq` routing rows and 952 `agent` rows; 4,326 retry attempts (with 429s) and 1,442 identical-prompt loops totaling $2,464.30 waste; long chat history (~37,184 context tokens for <=190-token outputs); steady 24×7 load; plus Titan embeddings ($1,585.15 gateway / $1,666.67 attributed) |
| `doc-summarizer` | prod | 3,100 | 8,580 | Sonnet ($3,500 gateway) used for 7,440 short extraction calls (p95 output ~110 tokens, CV ~0.31) where Haiku is adequate, plus 560 summarization calls; $2,540.00 (72.6% of Sonnet spend, 31.6% of app gateway spend) is `traffic_class = async` on on-demand pricing; plus Haiku ($2,630) and Titan ($1,914.85) |
| `nightly-etl` | staging | 14,100 | 0 | Always-on `r5.8xlarge` cluster with zero off-hours requests (30-day effective cost $2,699.98; 108/168 off-hours → saves $1,735.70 = 64.3% of its compute); 4 × `c5.xlarge` workers at p95 CPU 22% (group effective cost $499.00) that consolidate into 1 × `c5.2xlarge` (saving $249.50) |
| untagged notebook | — | 1,200 | 1,220 | Direct Bedrock SDK calls (Llama 3.1 70B) with no gateway rows → shadow AI spend; untagged EC2 instance → untagged infra spend |

### 2.2 Totals

| Metric | Target | Tolerance |
|---|---|---|
| Infra spend | $41,000.00 | ±1% |
| AI spend | $23,200.00 | ±1% |
| Total spend | $64,200.00 | ±1% |
| CUR Bedrock actual | $23,200.00 | ±1% |
| Gateway-computed AI cost | $20,830.00 | ±1% |
| Attributed AI spend | $21,980.00 | ±1% |
| Shadow AI spend | $1,220.00 | ±2% |
| Reconciliation drift | $1,150.00 (4.96%) | ±0.2 pp |
| CUR rows | ~14,400 | ±5% |
| Telemetry rows | ~28,800 | ±5% |
| Gateway rows | ~52,000 | ±5% |

### 2.3 Pricing Assumptions (per 1K tokens)

| Model | Input | Output | Cache read | Cache write | Tier |
|---|---|---|---|---|---|
| `anthropic.claude-3-5-sonnet-20241022-v2:0` | 0.003 | 0.015 | 0.0003 | 0.00375 | premium |
| `anthropic.claude-3-5-haiku-20241022-v1:0` | 0.0008 | 0.004 | 0.00008 | 0.001 | balanced |
| `meta.llama3-1-70b-instruct-v1:0` | 0.00072 | 0.00072 | — | — | balanced |
| `amazon.titan-embed-text-v2:0` | 0.00002 | — | — | — | economy |

These are per 1K figures derived from published per-1M Bedrock prices ($3.00/$15.00 per 1M for Sonnet; $0.80/$4.00 per 1M for Haiku). The generator must read them from `model_pricing.csv`, never inline them.

**Instance price book (`instance_pricing.csv`, on-demand us-east-1 Linux).** Canonical rows used by the reference truth table:

| Instance type | vCPU | Memory GiB | On-demand $/hr | Graviton equivalent | Notes |
|---|---|---|---|---|---|
| `m5.24xlarge` | 96 | 384 | 4.608 | `m6g.24xlarge` | `checkout-api` API node and worker |
| `m5.16xlarge` | 64 | 256 | 3.072 | `m6g.16xlarge` | in price book; not selected for the API node |
| `m5.12xlarge` | 48 | 192 | 2.304 | `m6g.12xlarge` | rightsizing target for the API node |
| `m5.8xlarge` | 32 | 128 | 1.536 | `m6g.8xlarge` | fails memory headroom for the API node (needs 165 GiB) |
| `m6g.24xlarge` | 96 | 384 | 3.6864 | — | arm64 (20% below `m5.24xlarge`); Graviton target for the worker |
| `m6g.16xlarge` | 64 | 256 | 2.4576 | — | arm64 equivalent of `m5.16xlarge` |
| `m6g.12xlarge` | 48 | 192 | 1.8432 | — | arm64 equivalent of `m5.12xlarge` |
| `m6g.8xlarge` | 32 | 128 | 1.2288 | — | arm64 equivalent of `m5.8xlarge` |
| `r5.8xlarge` | 32 | 256 | 2.016 | — | `nightly-etl` cluster |
| `c5.xlarge` | 4 | 8 | 0.17 | — | 4 × worker group |
| `c5.2xlarge` | 8 | 16 | 0.34 | — | consolidation target (1 instance) |

The generator tunes each resource's 30-day **effective** `current_monthly_cost` so the truth table lands exactly (savings = `current_monthly_cost × (1 − target_price / current_price)` for rightsizing/Graviton, `current_monthly_cost × off_fraction` for scheduling, and the `blended_effective_rate` formula in `recommendation_rules.md` R5 for consolidation): API node `$3,240.00`, worker `$3,800.00`, `r5.8xlarge` cluster `$2,699.98`, `c5` group `$499.00`. List price ratios, not list×730, determine the reductions.

**Rightsizing target selection check (API node).** Required vCPU = `ceil(96 × 14 / 100 / 0.60) = 23`; required memory = `ceil(384 × 30 / 100 / 0.70) = 165 GiB`. Ascending candidates smaller than `m5.24xlarge`: `m5.16xlarge` (64/256) fits, `m5.12xlarge` (48/192) fits, `m5.8xlarge` (32/128) fails memory. The **smallest** satisfying size is `m5.12xlarge`; projected p95 CPU = `14% × 96/48 = 28%`, projected p95 memory = `60%`. Downsize is two size steps (`24xlarge → 16xlarge → 12xlarge`), so impact is `medium`; confidence = `90 × 1.0 × (1 − 0.25 × min(1, (1.4 − 1)/1.5)) = 84`.

## 3. Ground Truth — Reference Recommendations

The engine must produce exactly these 12 recommendations for the reference dataset. "Exact" means the `(rule_type, service_name, resource_identifier)` triple exists once, and no additional recommendation passes its firing threshold.

| # | Rule | Service | Resource | Savings | Conf | Impact | Priority | Status |
|---|---|---|---|---|---|---|---|---|
| 1 | `ai_prompt_caching` | rag-support-bot | `anthropic.claude-3-5-sonnet-20241022-v2:0` | 4,820.50 | 92 | low | 4,434.86 | pending |
| 2 | `ai_retry_loop_waste` | rag-support-bot | `anthropic.claude-3-5-sonnet-20241022-v2:0` | 2,464.30 | 88 | low | 2,168.58 | accepted |
| 3 | `infra_schedule` | nightly-etl | `i-0c3d4e5f60718293a` | 1,735.70 | 95 | low | 1,648.92 | accepted |
| 4 | `ai_model_routing` | doc-summarizer | `anthropic.claude-3-5-sonnet-20241022-v2:0` | 2,410.00 | 80 | medium | 1,542.40 | rejected |
| 5 | `infra_rightsizing` | checkout-api | `i-0a1c2b3d4e5f60001` | 1,620.00 | 84 | medium | 1,088.64 | pending |
| 6 | `infra_commitment` | account | `account:under_covered` | 1,240.00 | 78 | low | 967.20 | pending |
| 7 | `ai_batch_offload` | doc-summarizer | `anthropic.claude-3-5-sonnet-20241022-v2:0` | 1,270.00 | 76 | medium | 772.16 | pending |
| 8 | `infra_family_migration` | checkout-api | `i-0b2d3c4e5f60718293` | 760.00 | 82 | low | 623.20 | pending |
| 9 | `ai_context_trimming` | rag-support-bot | `anthropic.claude-3-5-sonnet-20241022-v2:0` | 790.00 | 68 | medium | 429.76 | pending |
| 10 | `ai_model_routing` | rag-support-bot | `anthropic.claude-3-5-sonnet-20241022-v2:0` | 610.00 | 81 | medium | 395.28 | pending |
| 11 | `ai_provisioned_throughput` | rag-support-bot | `anthropic.claude-3-5-sonnet-20241022-v2:0` | 480.00 | 70 | medium | 268.80 | pending |
| 12 | `infra_consolidation` | nightly-etl | `c5-group-nightly-etl` | 249.50 | 74 | medium | 147.70 | pending |

Totals: identified **$18,450.00**; accepted **$4,200.00**; pending **$11,840.00**; rejected **$2,410.00**; AI waste **$7,284.80** (31.4% of AI spend).

Rows 9, 10, and 11 share a resource identifier with row 1 and 2. They are not double counting: caching consumes `prefix_tokens`, context trimming consumes non-prefix `context_tokens`, retry waste consumes duplicate attempts, and model routing consumes the price delta on a request subset. The `basis` field records any true overlap.

### 3.1 Decisions Seeded for the Demo

| Recommendation | Seeded decision | Note |
|---|---|---|
| #2 retry loop waste | accepted | `Fixed retry policy with exponential backoff and jitter.` |
| #3 scheduling | accepted | `Staging ETL now stops at 20:00 ET.` |
| #4 model routing (doc-summarizer) | rejected | `Output quality regression on legal summaries. Revisit with an eval harness.` |

All other recommendations are `pending`. Seeding happens in `generate_mock_data.py`? No — decisions are state, not data. Seed them through the API in `make demo` (idempotent script `backend/scripts/seed_decisions.py`), so the audit trail is real.

## 4. Tolerances

| Quantity | Tolerance | Rationale |
|---|---|---|
| Total identified savings | ±0.5% | Must match the headline number exactly enough to demo |
| Per-recommendation savings | ±5% | Effective-cost blending and hour-boundary effects vary with generator tuning |
| Confidence score | ±3 points | Rounding and factor granularity |
| Priority score | ±6% | Derived from the two above |
| Spend totals | ±1% | Generator tuning |
| Recommendation count | exact (12) | A missing or extra item is a logic error, not a tolerance issue |
| Rule/service/resource triple | exact | IDs and attribution must be exact |
| Drift percentage | ±0.2 pp | |

If a detector cannot hit its target inside tolerance, the fix is to tune the **generator** (volume, mix, utilization) or to correct a **formula bug**. Never loosen the tolerance to make a test pass.

## 5. Invariant Tests (run on every ingestion)

These do not depend on the reference numbers and must hold for any dataset.

| ID | Invariant |
|---|---|
| INV-1 | `Σ attributed_ai_spend + shadow_ai_spend == cur_ai_spend` within $0.01 |
| INV-2 | `infra_spend + ai_spend == total_monthly_spend` |
| INV-3 | `potential_monthly_savings == Σ savings where status != resolved` |
| INV-4 | `accepted_monthly_savings == Σ savings where status == accepted` |
| INV-5 | `recommendation_counts` sums to the row count of the same filter |
| INV-6 | Every `priority_score == round(savings × confidence/100 × multiplier, 2)` |
| INV-7 | `0 < confidence_score <= 100`; `savings >= 0`; `priority_score >= 0` |
| INV-8 | IDs are unique and equal to `rec_` + `sha256(rule_type\|service\|resource)[:10]` |
| INV-9 | No two active recommendations on the same resource double count (basis check) |
| INV-10 | Every rationale number appears in `evidence` |
| INV-11 | No recommendation fires on `env = 'prod'` for `infra_schedule` |
| INV-12 | No `infra_family_migration` fires without `arch_compatible = 'true'` |
| INV-13 | Every `ai_model_routing` target has a larger context window than the source's p95 input |
| INV-14 | Re-running ingestion with unchanged data produces identical IDs, savings, and ordering |
| INV-15 | No table, API response, or log contains prompt or completion text |
| INV-16 | Drift > 15% caps confidence at 70; drift > 5% caps at 85 |

## 6. Sensitivity Analysis

Thresholds are priors. A recommendation set that collapses when a threshold moves 20% is not robust, and one that explodes is too loose.

Procedure: for each threshold in `rules.yaml`, run ingestion at `0.8×`, `1.0×`, and `1.2×`, then compare the recommendation set.

Acceptance:

- The set may change by at most **one** recommendation per threshold step.
- No new recommendation may appear that was not in the truth table, except where the perturbation is expected to unlock it (documented per threshold).
- Totals must stay within ±10% across the sweep.
- `infra_rightsizing` must not fire on the spiky fixture at any perturbation.
- `ai_model_routing` must not fire on a high-output-variance fixture at any perturbation.

Record results in `backend/tests/golden/sensitivity.json` and summarise the three most sensitive thresholds in `README.md` limitations.

## 7. Negative Controls

Fixtures that must produce **zero** recommendations. These are the most valuable tests because they prevent the tool from crying wolf.

| Fixture | Setup | Expected |
|---|---|---|
| `spiky_api` | avg CPU 15%, p95 CPU 72%, p95/p50 = 2.4 | no rightsizing |
| `prod_always_on` | prod, p95 CPU 8%, traffic 24×7 | no scheduling |
| `arch_unknown` | x86 instance, no arch tag | no family migration |
| `bursty_chat` | hourly token CV 0.8 | no provisioned throughput |
| `interactive_only` | `traffic_class = interactive` for all rows | no batch offload |
| `agent_multistep` | 5 distinct prompts in one trace | no retry waste |
| `well_cached` | `cache_read_tokens > 0` on 95% of requests | no prompt caching |
| `covered_compute` | coverage ratio 0.92, plan utilization 0.94 | no commitment buy |
| `large_outputs` | p95 output 900 tokens | no model routing |
| `short_prefix` | repeated prefix of 700 tokens | no prompt caching (below cache minimum) |

## 8. Reconciliation Validation

The reference dataset plants three reconciliation conditions:

| Condition | Planted value | Expected classification |
|---|---|---|
| Sonnet model drift (window-level rollup) | 4.55% | `ok` |
| Haiku model drift (window-level rollup) | 9.31% | `warning` |
| Titan model drift (window-level rollup) | 4.89% | `ok` |
| Llama with no gateway rows | $1,220 | `shadow_spend` entry, not drift |
| Overall drift (global, all models) | 4.96% | `ok`, with `warning_count = 1` (Haiku) |

Per-model figures come from `mart_reconciliation_model`, which rolls up `mart_reconciliation_daily` across the 30-day window; the generator plants a constant proportional drift per model-day so the daily and window-level drift percentages agree. Overall `quality` uses the global `drift_pct`.

Tests assert:

1. Drift allocation sums to the daily model drift exactly (`Σ drift_share == drift_usd` per model-day).
2. Shadow spend is never allocated to an app.
3. A service whose model has a `warning` has confidence capped at 85; a `critical` model caps at 70.
4. A synthetic `critical` fixture (20% model drift) produces the cap, includes the model in `warnings`, and sets `warning_count` to the number of warning/critical models.
5. `Σ by_model.cur_cost + Σ shadow_spend.cur_cost == cur_ai_spend` (`21,980 + 1,220 = 23,200`), `Σ by_model.gateway_cost == gateway_computed_spend` (`20,830`), `Σ by_model.drift_usd == drift_usd` (`1,150`), and `warning_count == 1` (Haiku, 9.31%).

## 9. End-to-End Acceptance

Run in this order; all must pass before recording.

```bash
python backend/scripts/generate_mock_data.py
pytest backend/tests -q
uvicorn main:app --port 8000 &          # from backend/
python backend/scripts/seed_decisions.py
curl -s localhost:8000/api/v1/summary | python -m json.tool
```

Expected summary:

```json
{
  "total_monthly_spend": 64200.00,
  "infra_spend": 41000.00,
  "ai_spend": 23200.00,
  "potential_monthly_savings": 18450.00,
  "accepted_monthly_savings": 4200.00,
  "ai_waste_percentage": 31.4,
  "recommendation_counts": { "pending": 9, "accepted": 2, "rejected": 1, "resolved": 0 }
}
```

Then in the UI: accept the top recommendation and confirm `accepted_monthly_savings` becomes `9,020.50` and one audit row is appended.

## 10. Manual QA Checklist

- [ ] Every row in the table shows a non-empty rationale and a non-zero evidence payload.
- [ ] Opening a drawer for each of the 12 items renders without console errors.
- [ ] The rejected row is visible under `Status = All` and hidden under `Status = Pending`.
- [ ] Filtering by `AI workloads` returns 7 items; `Infrastructure` returns 5.
- [ ] Sorting by savings descending changes the order and the header indicator.
- [ ] Accepting then rejecting the same item produces two audit entries.
- [ ] Re-running ingestion keeps the decision, keeps the ID, and refreshes the savings.
- [ ] Reconciliation chip shows `OK · 4.96% drift` and the modal lists the Haiku warning.
- [ ] No number in the UI is a hardcoded literal (grep the components for `$` amounts).
- [ ] The dashboard is usable at 1280×720, which is the recording resolution.

## 11. Known Limitations to State Honestly

1. Savings are estimates from a 30-day window; seasonality is not modelled.
2. Confidence is a calibrated heuristic, not a statistical guarantee.
3. Shadow AI spend is detected but cannot be attributed without gateway instrumentation.
4. Consolidation and provisioned-throughput recommendations need human topology and commitment review.
5. Semantic caching is not detected; only exact prefix repeats are.
6. The dataset is synthetic; thresholds would need a tuning period on real data.
