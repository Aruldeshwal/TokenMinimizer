# Scoring, Confidence & KPI Definitions

This document fixes the math behind every number shown in the API and UI. All formulas are implemented in `backend/engine/scoring.py` and covered by unit tests in `backend/tests/test_scoring.py`.

## 1. Priority Score

Recommendations are ranked by a single **Priority Score**:

```
priority_score = estimated_monthly_savings × (confidence_score / 100) × impact_multiplier
```

| Performance / quality impact | Multiplier |
|---|---|
| `low` | 1.0 |
| `medium` | 0.8 |
| `high` | 0.6 |

Rounding: `priority_score` rounded half-up to 2 decimals. `estimated_monthly_savings` is rounded to 2 decimals before scoring so displayed and ranked values agree.

**Tie-breakers (in order):** `estimated_monthly_savings` desc → `confidence_score` desc → `id` asc. The final `id` tie-break guarantees a total order so list ordering is deterministic across runs.

### Why this shape

- Multiplying by confidence prevents a large but weakly evidenced saving from outranking a certain, smaller one.
- Multiplying by the impact multiplier pushes latency/quality risk down the list even when savings are large.
- Additive penalties were rejected: they make priority non-monotonic in savings and break the "dollars first, adjusted for risk" intuition.

## 2. Confidence Score (0–100 integer)

Confidence expresses **how likely the estimated saving is real and achievable without rework**, not how large it is. Every rule declares a `base` confidence. Two common modifiers and two caps are then applied.

### 2.1 Common Formula

```
window_factor    = 0.6 + 0.4 × min(1, observation_days / 14)          # 1.0 at 14+ days
spike            = max(0, (p95 / p50) - 1)                            # p95/p50 spread of the driving metric
stability_factor = 1 - 0.25 × min(1, spike / 1.5)                     # floor 0.75 for very spiky workloads

confidence = round_half_up( clamp( base × window_factor × stability_factor, 25, 97 ) )
```

- Rules whose evidence is deterministic (prompt caching, retry waste, scheduling of zero-traffic windows) set `stability_factor = 1.0` because there is no utilization spike risk.
- Rules that do not rely on an observation window (account-level commitments use 30-day hourly data) still apply `window_factor` from the days of hourly data available.

### 2.2 Caps and Modifiers

| Condition | Effect |
|---|---|
| Service's model has `reconciliation_quality = critical` (drift > 15%) | cap confidence at 70 |
| Service's model has `reconciliation_quality = warning` (drift > 5%) | cap confidence at 85 |
| `architecture_compatible` tag absent for a family-migration candidate | rule does not fire (see `recommendation_rules.md` R2) |
| Gateway `task_class` present and consistent with the routing pair | +5 before clamp |
| `observation_days < 14` for a utilization rule | rule does not fire |

Caps are applied last, after the clamp, and only lower the score.

### 2.3 Reference Confidence Values

| Rule | Base | Reference result |
|---|---|---|
| `infra_rightsizing` | 90 | 84 (mild spikiness: p95/p50 CPU = 1.4 over 30 days → stability factor 0.9333) |
| `infra_family_migration` | 82 | 82 |
| `infra_schedule` | 95 | 95 (deterministic, zero-traffic off-window) |
| `infra_commitment` | 78 | 78 |
| `infra_consolidation` | 74 | 74 |
| `ai_model_routing` | 81 | 80–81 (task_class modifier / output variance) |
| `ai_prompt_caching` | 92 | 92 |
| `ai_context_trimming` | 68 | 68 |
| `ai_retry_loop_waste` | 88 | 88 |
| `ai_batch_offload` | 76 | 76 |
| `ai_provisioned_throughput` | 70 | 70 |

## 3. Monthly Normalization

All savings are expressed as **estimated monthly savings** on a 30-day basis.

```
scale = 30 / observed_days_in_window
estimated_monthly_savings = round_half_up( window_savings × scale, 2 )
```

The reference dataset is exactly 30 days, so `scale = 1.0`. Any window shorter than 14 days is rejected by the ingestion layer for savings calculation (the run still succeeds and reports the window length).

## 4. No-Double-Counting Rule (`basis`)

Several rules can touch the same resource (e.g. rightsizing then Graviton on the same instance; scheduling and rightsizing on the same dev box). The engine must never sum overlapping savings.

- Each recommendation declares `basis`:
  - `standalone` — savings are independent of every other recommendation.
  - `incremental_to:<rec_id>` — savings are computed **on top of** the referenced recommendation's projected state, and only count if the referenced recommendation is accepted or still pending. If the referenced recommendation is `rejected` or `resolved`, the incremental recommendation must be recalculated against the current state on the next ingestion run.
- `potential_monthly_savings` sums all active recommendations' savings (standalone + incremental). Because incremental savings are computed against the post-change baseline, the sum is non-overlapping by construction.
- A validation test asserts: for any two active recommendations sharing `(service_name, resource_identifier)`, at least one is `incremental_to` the other or their savings bases are disjoint by rule design (e.g. prompt caching uses prefix tokens while context trimming uses non-prefix tokens).

## 5. KPI Definitions (served by `GET /summary`)

| KPI | Definition | Reference value |
|---|---|---|
| `total_monthly_spend` | `infra_spend + ai_spend` | 64,200.00 |
| `infra_spend` | CUR operating spend for non-AI product codes over the window, scaled to 30 days | 41,000.00 |
| `ai_spend` | CUR operating spend for `AmazonBedrock` (+ other AI product codes if present), scaled to 30 days | 23,200.00 |
| `potential_monthly_savings` | Sum of `estimated_monthly_savings` over all recommendations whose status is not `resolved` | 18,450.00 |
| `accepted_monthly_savings` | Sum over status = `accepted` | 4,200.00 |
| `ai_waste_usd` | Sum of savings from active `ai_prompt_caching` and `ai_retry_loop_waste` recommendations | 7,284.80 |
| `ai_waste_percentage` | `ai_waste_usd / ai_spend × 100`, rounded 1 decimal | 31.4 |
| `recommendation_counts` | Counts by status (`pending`, `accepted`, `rejected`, `resolved`) | 9 / 2 / 1 / 0 |
| `savings_pct_of_spend` | `potential_monthly_savings / total_monthly_spend × 100`, rounded 1 decimal | 28.7 |

**Why `potential_monthly_savings` includes rejected items:** it is the engine's total identified opportunity. Rejected items remain visible so finance can see what engineering declined and why. The UI sub-label breaks the number down by status so it is never mistaken for realized savings.

**Why `ai_waste_percentage` only counts caching and retry rules:** these two rules measure spend that buys no additional output (repeated uncached prefixes and retried/looped attempts). Model routing, batching, context trimming, and provisioned throughput are efficiency opportunities, not pure waste, so they are excluded from the waste KPI.

## 6. Reconciliation Block (served in `/summary` and `/reconciliation`)

| Field | Definition |
|---|---|
| `cur_ai_spend` | Bedrock effective cost from CUR (30-day) |
| `gateway_computed_spend` | Sum of gateway `cost_usd` (30-day), attributed + unattributed rows |
| `attributed_ai_spend` | Sum of `attributed_cost` across apps |
| `shadow_ai_spend` | CUR Bedrock spend with no matching gateway traffic |
| `drift_usd` | `(cur_ai_spend - shadow_ai_spend) - gateway_computed_spend` (zero when there is no shadow spend) |
| `drift_pct` | `drift_usd / cur_ai_spend × 100` |
| `quality` | Overall classification from the global `drift_pct`: `ok` (`≤ 5`), `warning` (`≤ 15`), `critical` (`> 15`) |
| `warnings` | List of **models** whose window-level `|drift_pct| > 5` (max 20 returned, sorted by absolute drift) |
| `warning_count` | Number of models in `warnings` (reference: 1) |

Per-model figures roll up `mart_reconciliation_daily` to `(model_id)` over the window; each model row is classified separately by its own `drift_pct` in `mart_reconciliation_model`. `/reconciliation` returns this breakdown as `by_model`, plus a top-level `warnings` list (subset with `|drift_pct| > 5`) and `summary.warning_count = len(warnings)`; `/summary` includes the same `warning_count` in its reconciliation block.

Reference: `cur_ai_spend = 23,200.00`, `attributed_ai_spend = 21,980.00`, `shadow_ai_spend = 1,220.00`, `gateway_computed_spend = 20,830.00`, `drift_usd = 1,150.00`, `drift_pct = 4.96` → overall `quality = ok` (just under the warning threshold), `warning_count = 1`. By model: Sonnet `4.55%` (`ok`), Haiku `9.31%` (`warning`), Titan `4.89%` (`ok`), Llama `$1,220.00` shadow. The shadow spend is explained by an untagged notebook calling Bedrock directly (planted in the dataset; see `validation_plan.md`).

## 7. Worked Example

`ai_prompt_caching` for `rag-support-bot` on `anthropic.claude-3-5-sonnet-20241022-v2:0`:

```
estimated_monthly_savings = 4820.50
confidence_score          = 92
performance_impact        = low  → multiplier 1.0

priority_score = 4820.50 × 0.92 × 1.0 = 4434.86
```

`infra_rightsizing` for `checkout-api` (`m5.24xlarge → m5.12xlarge`):

```
current_monthly_cost      = 3240.00   (30-day effective cost)
target_monthly_cost       = 3240.00 × (2.304 / 4.608) = 1620.00
estimated_monthly_savings = 1620.00
confidence_score          = 84        (base 90 × stability 0.9333; 14% p95 CPU → 28% projected)
performance_impact        = medium → multiplier 0.8   (prod, two-step downsize)

priority_score = 1620.00 × 0.84 × 0.8 = 1088.64
```

## 8. Sorting & Display Rules

- Default API ordering: `priority_score DESC, estimated_monthly_savings DESC, confidence_score DESC, id ASC`.
- Allowed `sort` values: `priority` (default), `savings`, `confidence`, `impact`.
- Currency display: `$12,450.00` via a shared `formatCurrency` helper. Percentages: one decimal. Confidence: integer with `%`.

## 9. Recalculation Triggers

`estimated_monthly_savings`, `confidence_score`, `priority_score`, `title`, `rationale`, `impact_summary`, and `evidence_json` are recalculated on every successful ingestion run and written back even for `accepted`/`rejected` rows. `status`, `basis`, and audit rows are never overwritten by ingestion. A recommendation that no longer passes its rule's firing threshold is marked `resolved` (metrics frozen at last detection) and excluded from `potential_monthly_savings`. A `resolved` recommendation that fires again returns to its previous decision status only if it was `accepted`/`rejected`; a previously `pending` one stays `pending`.
