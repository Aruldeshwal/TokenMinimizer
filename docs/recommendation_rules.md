# Recommendation Rule Catalog

This is the normative specification for every detector. Each rule is a pure function over the DuckDB warehouse defined in `data_schemas.md`; it emits zero or more `RecommendationCreate` objects. Thresholds live in `backend/config/rules.yaml` (defaults listed here) so they can be tuned without code changes.

Rule IDs follow `<domain>_<action>`. `P0` rules are required for the demo; `P1` rules are stretch goals that complete assignment coverage and must not block the demo.

| ID | Category | Tier | What it fixes |
|---|---|---|---|
| `infra_rightsizing` | infra | P0 | Oversized compute |
| `infra_family_migration` | infra | P0 | x86 → Graviton price gap |
| `infra_schedule` | infra | P0 | Non-prod running 24/7 |
| `infra_commitment` | infra | P0 | Savings Plan coverage gap or over-commitment |
| `infra_consolidation` | infra | P1 | Many under-utilized instances |
| `ai_model_routing` | ai | P0 | Premium model for simple tasks |
| `ai_prompt_caching` | ai | P0 | Repeated uncached prompt prefixes |
| `ai_context_trimming` | ai | P0 | Excess non-prefix context |
| `ai_retry_loop_waste` | ai | P0 | Retries and identical-prompt loops |
| `ai_batch_offload` | ai | P1 | Async traffic on on-demand pricing |
| `ai_provisioned_throughput` | ai | P1 | Steady load priced on-demand (or underused PT) |

## 0. Shared Detector Contract

```python
# backend/engine/detectors/base.py
class DetectionContext(BaseModel):
    run_id: str
    window_start: datetime
    window_end: datetime
    window_days: int
    scale: float                 # 30 / window_days
    rules_config: RulesConfig
    price_books: PriceBooks
    reconciliation: ReconciliationSummary

def detect(con: duckdb.DuckDBPyConnection, ctx: DetectionContext) -> list[RecommendationCreate]: ...
```

Hard requirements for every detector:

1. **Deterministic** — same input Parquet and config produce byte-identical output, including ordering.
2. **Pure** — no network, no filesystem writes, no clock reads (use `ctx`).
3. **Idempotent** — emitting the same recommendation twice with the same inputs is a no-op upsert.
4. **NULL-safe** — a NULL tag, metric, or price must never raise; it must either skip the row or quarantine it.
5. **Evidence-backed** — every number in `rationale` must appear in `evidence`.
6. **Bounded** — each rule may emit at most 25 recommendations per run (highest savings first); log when truncated.
7. **Basis-aware** — set `basis` correctly (`standalone` or `incremental_to:<rec_id>`), see `scoring_model.md` §4.
8. **No overlap** — never count the same tokens or dollars in two rules; the split points are stated per rule.

Shared output shape (`RecommendationCreate`):

```python
id                    # computed: "rec_" + sha256(f"{rule_type}|{service_name}|{resource_identifier}")[:10]
rule_type             # one of the IDs above
category              # "infra" | "ai"
service_name          # tag_app, or "account" for account-level rules
resource_identifier   # instance id, model id, or "account"
title                 # <= 200 chars, imperative, includes the key number
rationale             # 2-3 sentences, plain English, cites evidence
estimated_monthly_savings
performance_impact    # low | medium | high
impact_summary        # one sentence on perf/quality effect
confidence_score      # see scoring_model.md §2
evidence              # dict, documented per rule below
basis
```

---

## R1 `infra_rightsizing` (P0)

**Intent:** find compute resources whose observed p95 utilization leaves room for a smaller instance in the same family.

**Inputs:** `mart_resource_profile`, `instance_pricing`.

**Eligibility**

- `line_item_product_code IN ('AmazonEC2','AmazonRDS')`, `product_instance_type IS NOT NULL`.
- `observation_days >= 14`.
- Not a burst/spot-only resource: `pricing_term = 'OnDemand'` or `'SavingsPlan'` (skip `Reserved` — resizing an RI is a different conversation).
- Downsize one step requires `p95_cpu_pct <= 55` **and** `p95_mem_pct <= 70`.
- Downsize two or more steps requires `p95_cpu_pct <= 40` **and** `p95_mem_pct <= 60`.

**Target selection**

From `instance_pricing`, same `family` and `arch`, choose the **smallest** smaller size satisfying:

```
target_vcpu >= ceil(current_vcpu × p95_cpu_pct / 100 / 0.60)   # keeps projected p95 CPU at or below 60%
target_mem  >= ceil(current_mem  × p95_mem_pct / 100 / 0.70)   # keeps projected p95 memory at or below 70%
```

"Smallest satisfying" means the smallest size on the family's ascending size ladder that still keeps projected p95 within both ceilings. If no smaller size satisfies both, emit nothing (this is the guard against aggressive downsizing).

**Savings**

```
ratio              = target_on_demand_hourly_usd / current_on_demand_hourly_usd
target_monthly     = current_monthly_cost × ratio
savings            = (current_monthly_cost - target_monthly) × scale
```

Using the effective-cost ratio keeps the estimate correct when the resource is Savings-Plan covered.

**Firing threshold:** `savings >= $100/month` **or** `savings >= 10% of current_monthly_cost` (whichever is smaller).

**Impact**

- `medium` if `env = 'prod'` and the downsize is two or more size steps (size step = index difference on the family's ascending size ladder; `m5.24xlarge → m5.12xlarge` is two steps), else `low`.
- `impact_summary`: `"p95 CPU expected to move from {p95_cpu}% to ~{projected_cpu}% on {target_type}; memory headroom {mem_headroom_pct}%."`

**Confidence:** base 90; `stability_factor` applies. Reference: `checkout-api` `m5.24xlarge → m5.12xlarge`, p50 CPU 10% (p95/p50 = 1.4) → 84. Current effective cost `$3,240.00`, price ratio `2.304 / 4.608 = 0.5`, projected `$1,620.00`, saving `$1,620.00`.

**Evidence:** `current_instance_type`, `target_instance_type`, `current_monthly_cost`, `projected_monthly_cost`, `p95_cpu_pct`, `p95_mem_pct`, `projected_p95_cpu_pct`, `projected_p95_mem_pct`, `observation_days`, `p95_p50_cpu_ratio`.

**Rationale template:** `"{service} ran {instance} at p95 CPU {p95_cpu}% and p95 memory {p95_mem}% over {days} days. {target} provides equivalent vCPU/memory headroom at {pct}% lower effective cost."`

**Edge cases / false-positive guards**

- Spiky workloads: the `p95_p50_cpu_ratio` enters `stability_factor`, lowering confidence rather than blocking. If `p95/p50 > 2.0`, emit nothing (burst pattern, resizing is unsafe).
- Databases: require `p95_mem_pct <= 70` and no `db_connections_avg` above 80% of the instance's connection ceiling (evidence only in prototype).
- Autoscaling groups: if the resource ID is not a stable instance ID (e.g. `i-` missing), skip.

---

## R2 `infra_family_migration` (P0)

**Intent:** move compatible x86 workloads to the Graviton (arm64) equivalent for a structural price reduction.

**Inputs:** `mart_resource_profile`, `instance_pricing`, CUR tags.

**Eligibility**

- `arch = 'x86_64'`, `graviton_equivalent IS NOT NULL`.
- `resource_tags_user_arch_compatible = 'true'` (case-insensitive). **If the tag is absent, do not fire** — an unverified arm64 migration is a production incident, not a saving.
- `p95_cpu_pct <= 60` and `p95_mem_pct <= 75` on the equivalent size.

**Savings (incremental-aware)**

```
if an active infra_rightsizing rec exists for the same resource:
    base_monthly = that rec's projected_monthly_cost
    basis        = "incremental_to:<rightsizing_rec_id>"
else:
    base_monthly = current_monthly_cost
    basis        = "standalone"

graviton_hourly = instance_pricing[graviton_equivalent].on_demand_hourly_usd
savings = base_monthly × (1 - graviton_hourly / current_on_demand_hourly_usd) × scale
```

The configured `GRAVITON_EXPECTED_DISCOUNT` (default 0.20) is only a fallback when the price book lacks the equivalent type; the price book always wins.

**Firing threshold:** `savings >= $100/month`.

**Impact:** `low` when the compatibility tag is `true`; `impact_summary`: `"Same vCPU/memory on arm64; requires an arm64 container image or runtime rebuild. No expected latency change."`

**Confidence:** base 82. Reference: `checkout-api` worker `i-0b2d3c4e5f60718293`, `m5.24xlarge → m6g.24xlarge` (`$3.6864 / $4.608 = 0.8`), current effective cost `$3,800.00`, projected `$3,040.00`, saving `$760.00`, standalone (the worker's p95 CPU is 58%, so it gets no rightsizing recommendation).

**Evidence:** `current_instance_type`, `target_instance_type`, `current_monthly_cost`, `projected_monthly_cost`, `p95_cpu_pct`, `p95_mem_pct`, `arch_compatible_tag`, `basis_rec_id`.

**Rationale template:** `"{service} runs {instance} on x86_64 and is tagged architecture-compatible. {target} offers the same vCPU/memory at {discount}% lower on-demand price."`

**Edge cases:** Windows workloads (no Graviton equivalents in the price book) are skipped automatically. If the resource also has a scheduling recommendation, Graviton savings remain standalone because scheduling removes hours, not rate — verify by asserting the two savings bases are disjoint in tests.

---

## R3 `infra_schedule` (P0)

**Intent:** stop non-production resources outside working hours instead of paying for 168 hours/week of idle capacity.

**Inputs:** `mart_resource_daily`, hourly telemetry, `env` tag.

**Eligibility**

- `env IN ('dev','staging','qa','test','sandbox')`.
- Compute or database resource (not S3, not serverless).
- Off-window analysis over the last 14 days:
  - off-window = all hours outside `schedule.active_window` (default `Mon-Fri 08:00-20:00` in `America/New_York`, configurable).
  - `p95_cpu_pct_offwindow <= 10` **and** `total_requests_offwindow <= 5% of total_requests` **and** `total_errors_offwindow == 0` from production traffic sources.
- The resource must have been running during at least 90% of off-window hours (otherwise it is already scheduled and there is nothing to save).

**Savings**

```
off_hours_per_week  = 168 - (12 × 5) = 108
off_fraction        = 108 / 168 = 0.6429        # computed from the configured window, never hardcoded
savings             = current_monthly_cost × off_fraction × scale
```

`current_monthly_cost` is the resource's 30-day effective cost. If the resource is partially covered by a Savings Plan, note in evidence that unused commitment is not recovered — savings are only realized if the plan commitment is reallocated or expires. The rule still fires (the compute spend is real) but `impact_summary` must state the commitment caveat.

**Firing threshold:** `savings >= $50/month`.

**Impact:** `low`. `impact_summary`: `"Zero observed off-hours traffic; expected effect is no user-facing change. Developers lose 24/7 availability of {env} resources."`

**Confidence:** base 95 when off-window traffic is exactly zero; 85 if up to 5%.

**Evidence:** `env`, `current_monthly_cost`, `projected_monthly_cost`, `off_hours_per_week`, `off_fraction`, `p95_cpu_pct_offwindow`, `offwindow_request_share_pct`, `active_window`, `commitment_covered`.

**Rationale template:** `"{resource} in {env} shows p95 CPU {cpu}% and {share}% of requests outside {window}. Stopping it for {off_hours}h/week saves {pct}% of its {cost}/mo run-rate."`

**Edge cases:** shared staging clusters are usually tagged at the cluster level, not per node; skip resources without a stable instance ID. Never fire for `prod`.

---

## R4 `infra_commitment` (P0)

**Intent:** align Savings Plan coverage with steady-state eligible spend — buy coverage when under-covered, warn when over-committed.

**Inputs:** CUR hourly eligible spend (EC2, RDS, Fargate, Lambda — exclude Bedrock), `commitment_terms`, `savings_plan_*` columns.

**Eligibility (both directions)**

```
eligible_monthly_spend = 30-day effective cost for eligible product codes
covered_monthly_spend  = rows with line_item_line_item_type IN
                         ('SavingsPlanCoveredUsage','SavingsPlanRecurringFee','DiscountedUsage','RIFee')
coverage_ratio         = covered_monthly_spend / eligible_monthly_spend
hourly_eligible        = hourly series of eligible compute spend (720 points)
baseline_hourly        = quantile_cont(hourly_eligible, 0.10)     # steady floor, not the average
```

- **Under-covered:** `coverage_ratio < 0.80` and `baseline_hourly × 8760 / 12 >= $100`.
- **Over-committed:** `coverage_ratio >= 0.95` and plan utilization (`savings_plan_used_commitment / savings_plan_total_commitment_to_date`) `< 0.85`.

**Savings — under-covered**

```
target_coverage        = 0.80
proposed_hourly        = max(0, target_coverage × baseline_hourly - covered_hourly_average)
term                   = commitment_terms['compute_sp_1yr_no_upfront']
annual_savings         = proposed_hourly × 8760 × term.discount_rate
savings                = annual_savings / 12 × scale
```

**Savings — over-committed**

```
unused_hourly  = covered_hourly_average - used_hourly_average
savings        = unused_hourly × hours_remaining_in_term × term.discount_rate / months_remaining
```

Both directions produce the same `rule_type`; `evidence.direction` is `"under_covered"` or `"over_committed"` and the titles differ. They are separate recommendations with different `resource_identifier` values (`account:under_covered`, `account:over_committed`) so both can coexist.

**Impact:** `low` (financial only, no runtime change). `impact_summary` must state the lock-in risk: `"1-year commitment; if steady-state spend drops more than 20%, the commitment becomes a loss. No performance change."`

**Confidence:** base 78 (under-covered); 74 (over-committed, because plan utilization attribution is coarser).

**Evidence:** `eligible_monthly_spend`, `covered_monthly_spend`, `coverage_ratio`, `baseline_hourly_usd`, `p50_hourly_usd`, `proposed_hourly_commitment`, `term_id`, `discount_rate`, `direction`, `plan_utilization`.

**Rationale template:** `"Only {coverage}% of steady-state eligible compute ({$eligible}/mo) is covered. The p10 hourly spend of {$baseline} supports a 1-yr no-upfront Compute Savings Plan saving ~{discount}% on the uncovered floor."`

**Edge cases:** do not recommend coverage for spend driven by autoscaling bursts above p10 — that is exactly why the p10 floor is used instead of the average. Never fire on a window shorter than 21 days of hourly data.

---

## R5 `infra_consolidation` (P1)

**Intent:** replace several under-utilized instances of the same app/env with fewer larger ones.

**Eligibility**

- Group by `(service_name, env, family)`.
- At least 3 resources, each with `p95_cpu_pct <= 35` and `p95_mem_pct <= 50`.
- Combined projected utilization after consolidation ≤ 60% CPU and ≤ 70% memory on the target size:

```
required_vcpu   = Σ(vcpu_i × p95_cpu_pct_i / 100)
required_mem    = Σ(memory_gib_i × p95_mem_pct_i / 100)
target_count    = max(1, ceil(required_vcpu / (target_vcpu × 0.60)))   # must be <= group_size - 1
also require:   required_mem <= target_count × target_memory_gib × 0.70
```

- All resources in the group share the same `pricing_term` (mixed terms make the savings math dishonest).

**Savings**

```
current_monthly       = Σ current_monthly_cost over group
blended_effective_rate = current_monthly / (Σ (current_on_demand_hourly_i × 730))
target_monthly        = target_count × target_on_demand_hourly × 730 × blended_effective_rate
savings               = (current_monthly - target_monthly) × scale
```

Reference: `nightly-etl` group `4 × c5.xlarge` at p95 CPU 22% (`required_vcpu = 3.52`; `3.52 / (8 × 0.60) = 0.73 → target_count = 1`), current effective cost `$499.00`, `c5.xlarge $0.17/hr`, `c5.2xlarge $0.34/hr`; `blended_effective_rate = 499.00 / 496.40`, projected `$249.50`, saving `$249.50`.

**Impact:** `medium` — consolidation changes deployment topology and failure domains. `impact_summary` must say a rolling deployment and capacity re-test are required.

**Confidence:** base 74. **Firing threshold:** `savings >= $100/month`.

**Evidence:** `group_size`, `current_instance_types`, `target_instance_type`, `target_count`, `current_monthly_cost`, `projected_monthly_cost`, `combined_p95_cpu_pct`, `combined_p95_mem_pct`.

---

## R6 `ai_model_routing` (P0)

**Intent:** stop paying premium-model prices for short, structured, low-variance outputs.

**Inputs:** `stg_ai_requests`, `model_pricing`, `routing_matrix`.

**Eligibility**

Per `(tag_app, model_id)` where `tier IN ('premium','balanced')`:

- A request is **simple** when all hold:
  - `output_tokens <= 150`
  - `task_class IN routing_matrix.task_classes` for the candidate pair, **or** (`task_class IS NULL` and `input_tokens <= 1200` and `agent_step_index = 1`)
  - `status_code = 200`
- `output_tokens` coefficient of variation across the group `< 0.5`.
- Simple requests are `>= 20%` of that app's requests on that model, **or** estimated savings `>= $150/month`.
- The target model's `context_window_tokens >= p95(input_tokens)`.

**Savings**

```
for each simple request:
    cost_current = cost_usd
    cost_target  = input_tokens/1000 × target.input_usd_per_1k
                 + output_tokens/1000 × target.output_usd_per_1k
savings = Σ (cost_current - cost_target) × scale
```

Only requests with `cost_current > cost_target` contribute. Cache-aware costs are used as recorded (a request that already hit cache may have little headroom).

**Firing threshold:** `savings >= $150/month` and `savings >= 5% of the app's spend on that model`.

**Impact:** `medium`. `impact_summary`: `"Expected quality parity on short structured outputs; residual risk on edge cases. Validate with a shadow eval on {n} sampled prompts before rollout."`

**Confidence:** base 81; `+5` when `task_class` is present and in the routing matrix; `-5` when output CV `> 0.3`.

**Evidence:** `source_model`, `target_model`, `simple_request_share_pct`, `daily_simple_requests`, `p95_completion_tokens`, `completion_cv`, `current_monthly_cost`, `projected_monthly_cost`, `task_class`, `quality_risk`, `sampled_prompt_hashes` (max 10 hashes for the shadow-eval handoff — never raw prompts).

**Rationale template:** `"{share}% of {app}'s {model} requests ({n}/day) return short structured outputs (p95 {tokens} tokens, CV {cv}) typical of {task}. Routing them to {target} cuts unit cost by {pct}%."`

**Edge cases:** never route a request whose `prompt_hash` appears in an `accepted`-quality-gate denylist (out of scope for prototype, documented in `roadmap.md`). Never route agent/reasoning steps. `output_tokens = 0` (truncated or filtered) must be excluded.

---

## R7 `ai_prompt_caching` (P0)

**Intent:** enable provider prompt caching for large stable prefixes that are currently re-billed at full input price.

**Inputs:** `stg_ai_requests`, `model_pricing`.

**Eligibility**

Group by `(tag_app, model_id, prompt_prefix_hash)`:

- `prefix_tokens >= 1024` (Bedrock minimum cacheable prefix for Claude models) and `supports_prompt_cache = true`.
- `cache_read_tokens = 0` for at least 90% of requests in the group (otherwise caching is already on).
- `COUNT(*) >= 100` per 30 days **or** repeat rate `>= 20%`.
- Same prefix hash appears on at least 2 distinct days (guards against one-off batch jobs).

**Savings**

```
n                    = requests in group
writes               = number of distinct 5-minute TTL windows in which the prefix first appears
cacheable_reads      = n - writes
savings_per_read     = prefix_tokens/1000 × (input_usd_per_1k - cache_read_usd_per_1k)
write_overhead       = writes × prefix_tokens/1000 × (cache_write_usd_per_1k - input_usd_per_1k)
savings              = (cacheable_reads × savings_per_read - write_overhead) × scale
```

**Firing threshold:** `savings >= $100/month`.

**Impact:** `low` — and positive on latency. `impact_summary`: `"Reduces time-to-first-token by roughly 30-40% for cache hits; no change to output quality."`

**Confidence:** base 92 (deterministic token math, no statistical inference).

**Evidence:** `prefix_hash` (16 hex, salted), `prefix_tokens`, `daily_requests`, `repeat_prefix_rate_pct`, `avg_input_tokens`, `cacheable_reads`, `cache_writes`, `write_overhead_usd`, `current_monthly_cost`, `projected_monthly_cost`, `p95_latency_ms`, `ttft_p50_ms`.

**Rationale template:** `"{repeat}% of {app}'s {n} daily requests on {model} share an identical {prefix}-token prefix (hash {hash}…) with no cache reads. Cached reads bill at 10% of input price."`

**Reference:** `rag-support-bot`, 4,820.50/mo, confidence 92, current 11,200.00 → projected 6,379.50 (prefix 2,410 tokens, 89.1% repeat rate, 27,700 requests/day).

**Edge cases:** prefixes below 1024 tokens are not cacheable — skip, do not extrapolate. Models without cache support must be skipped even if the hash repeats. Cache TTL assumptions must be documented in evidence (`ttl_seconds: 300`). Semantic caching (paraphrased but equivalent prompts) is explicitly out of scope for this rule; see `roadmap.md` Phase 2.

---

## R8 `ai_context_trimming` (P0)

**Intent:** find requests paying for context that cannot influence a short answer.

**Inputs:** `stg_ai_requests`.

**Eligibility**

Per `(tag_app, model_id)`:

- `context_tokens = input_tokens - prefix_tokens > 2000`
- `0 < output_tokens <= 300` (excludes zero-output embedding calls)
- The group has at least 200 requests in the window.
- The app is not tagged `context_critical = true` (compliance/legal use cases can opt out via env config).

**Savings**

```
excess_tokens     = max(0, context_tokens - trim_target)          # trim_target = 2000
trimmable_tokens  = 0.30 × excess_tokens                          # conservative recoverable share
savings           = Σ trimmable_tokens/1000 × input_usd_per_1k × scale
```

The 30% recovery factor is a configurable prior (`CONTEXT_TRIM_RECOVERY = 0.30`), not a measured quantity — that is why confidence is low.

**Firing threshold:** `savings >= $75/month`.

**Impact:** `medium` — quality risk if the trimmed context was load-bearing. `impact_summary`: `"Risk of answer degradation if retrieved context or chat history is truncated. Recommend top-k retrieval reduction or rolling summarization, validated on a sampled eval set."`

**Confidence:** base 68.

**Evidence:** `p50_context_tokens`, `p95_context_tokens`, `p95_output_tokens`, `requests_above_threshold`, `excess_tokens_total`, `trimmable_tokens_total`, `recovery_factor`, `current_monthly_cost`, `projected_monthly_cost`, `context_critical`.

**Rationale template:** `"{share}% of {app} requests send more than {threshold} non-prefix context tokens for outputs under {out} tokens. Roughly 30% of that excess is typically redundant retrieval or stale chat history."`

**Edge cases:** must exclude `prefix_tokens` so it never double-counts with R7. If `prefix_tokens = 0` because the gateway did not segment the prompt, mark `evidence.prefix_segmented = false` and halve confidence (the rule cannot distinguish cacheable prefix from context).

---

## R9 `ai_retry_loop_waste` (P0)

**Intent:** quantify spend on attempts that produced no new answer.

**Inputs:** `stg_ai_requests` (`trace_id`, `retry_attempt`, `prompt_hash`, `agent_step_index`, `timestamp_utc`).

**Detection — two disjoint patterns**

1. **Explicit retries:** rows with `retry_attempt >= 2`. Their full `cost_usd` is waste (the initial attempt already paid for the answer).
2. **Identical-prompt loops:** within a `trace_id`, rows sharing the same `prompt_hash`, with increasing `agent_step_index`, and consecutive `timestamp_utc` gaps `< 10 seconds`. The **second and later** occurrences are waste. Rows already counted in pattern 1 are excluded.

**Savings**

```
waste_cost = Σ cost_usd(pattern 1) + Σ cost_usd(pattern 2, not in pattern 1)
savings    = waste_cost × scale
```

No recovery haircut: the recommendation is to fix retry policy/loop guard, and the measured waste is the ceiling.

**Firing threshold:** `savings >= $50/month` **or** `waste_cost / app_model_spend >= 2%`.

**Impact:** `low` — fixing retries usually improves reliability and p95 latency. `impact_summary`: `"Eliminates duplicate attempts; expect lower p95 latency and unchanged output quality. Requires a retry-policy and loop-guard fix in the caller."`

**Confidence:** base 88.

**Evidence:** `retry_attempts`, `loop_repeats`, `retry_cost_usd`, `loop_cost_usd`, `waste_share_of_spend_pct`, `p95_attempts_per_trace`, `top_error_codes` (list of `{status_code, count}`), `current_monthly_cost`, `projected_monthly_cost`.

**Rationale template:** `"{waste}% of {app}'s {model} spend (${x}/mo) is duplicate attempts: {retry}% explicit retries (top code {code}) and {loop}% identical prompts repeated within 10s in the same trace."`

**Edge cases:** legitimate multi-step agents call different prompts — they are not flagged because `prompt_hash` differs. A genuine A/B retry with a changed prompt also differs. Documented in `difficulties_mitigations.md` §3. If `trace_id` is missing, pattern 2 cannot run; log a data-quality warning.

---

## R10 `ai_batch_offload` (P1)

**Intent:** move non-real-time inference to Bedrock batch pricing (50% discount).

**Eligibility**

- `traffic_class = 'async'` and `supports_batch = true` (gateway rows represent online inference attempts; `is_batch` is omitted in `data_schemas.md` §4).
- Async share `>= 15%` of the app's spend on that model.

**Savings**

```
async_cost = Σ cost_usd where traffic_class='async' and is_batch=false
savings    = async_cost × batch_discount_pct × scale      # batch_discount_pct = 0.50
```

**Impact:** `medium` — results arrive via job completion, not inline. `impact_summary`: `"Async callers move from seconds to minutes/hours; interactive callers are unaffected."`

**Confidence:** base 76. **Firing threshold:** `savings >= $100/month`.

**Evidence:** `async_request_share_pct`, `async_daily_requests`, `async_cost_usd`, `batch_discount_pct`, `current_monthly_cost`, `projected_monthly_cost`, `app_latency_slo_ms`.

**Edge cases:** if `traffic_class` is missing for all rows, the rule does not fire (never infer async from latency alone — that would misclassify slow interactive calls).

---

## R11 `ai_provisioned_throughput` (P1)

**Intent:** compare on-demand and provisioned throughput for steady, high-volume model usage.

**Eligibility**

Per `(tag_app, model_id)` with `provisioned_mu_usd_month IS NOT NULL`:

- 30 days of hourly token throughput, `hours >= 500`.
- Steady state: `CV(hourly_tokens) <= 0.30` and `p10_hourly_tokens >= 0.5 × mean_hourly_tokens`.
- Peak headroom: required MUs sized to `p90_hourly_tokens`.

**Savings — buy PT**

```
required_mu          = ceil(p90_hourly_tokens / (mu_tokens_per_min × 60))
provisioned_monthly  = required_mu × provisioned_mu_usd_month
ondemand_monthly     = app's monthly cost on that model
savings              = (ondemand_monthly - provisioned_monthly) × scale     # only if > 0
```

**Savings — revert to on-demand** (when `throughput_mode = 'provisioned'` and utilization `< 70%`)

```
savings = provisioned_monthly × (1 - utilization_pct/100) × scale
```

**Impact:** `medium` for buy (capacity risk during spikes, monthly commitment), `low` for revert. `impact_summary` must include peak headroom and the commitment term.

**Confidence:** base 70 (buy), 74 (revert). **Firing threshold:** `savings >= $100/month` and `provisioned_monthly <= 0.96 × ondemand_monthly` for buy.

**Evidence:** `direction`, `mean_hourly_tokens`, `p10_hourly_tokens`, `p90_hourly_tokens`, `hourly_cv`, `required_mu`, `provisioned_monthly_cost`, `ondemand_monthly_cost`, `throughput_mode`, `commitment_months`.

**Edge cases:** bursty chat traffic rarely qualifies (CV > 0.3) — this is intentional. Model Units are sized to p90, not mean, to avoid throttling during normal peaks.

---

## 12. Threshold Configuration (`rules.yaml`)

```yaml
window_days: 30
min_observation_days: 14

infra_rightsizing:
  cpu_p95_one_step: 55
  cpu_p95_multi_step: 40
  mem_p95_one_step: 70
  mem_p95_multi_step: 60
  max_spike_ratio: 2.0
  min_savings_usd: 100

infra_family_migration:
  require_arch_tag: true
  fallback_discount: 0.20
  min_savings_usd: 100

infra_schedule:
  active_window: "Mon-Fri 08:00-20:00"
  timezone: "America/New_York"
  offwindow_cpu_p95_max: 10
  offwindow_request_share_max: 5
  min_savings_usd: 50

infra_commitment:
  target_coverage: 0.80
  undercovered_threshold: 0.80
  overcommitted_threshold: 0.95
  min_plan_utilization: 0.85
  term_id: compute_sp_1yr_no_upfront
  min_savings_usd: 100

infra_consolidation:
  min_group_size: 3
  max_p95_cpu: 35
  max_combined_utilization: 60
  min_savings_usd: 100

ai_model_routing:
  max_output_tokens: 150
  max_output_cv: 0.5
  min_simple_share: 0.20
  min_savings_usd: 150
  min_share_of_model_spend: 0.05

ai_prompt_caching:
  min_prefix_tokens: 1024
  min_requests: 100
  min_repeat_rate: 0.20
  min_distinct_days: 2
  ttl_seconds: 300
  min_savings_usd: 100

ai_context_trimming:
  trim_target_tokens: 2000
  max_output_tokens: 300
  recovery_factor: 0.30
  min_requests: 200
  min_savings_usd: 75

ai_retry_loop_waste:
  retry_attempt_threshold: 2
  loop_gap_seconds: 10
  min_savings_usd: 50
  min_share_of_spend: 0.02

ai_batch_offload:
  batch_discount: 0.50
  min_async_share: 0.15
  min_savings_usd: 100

ai_provisioned_throughput:
  max_hourly_cv: 0.30
  min_p10_to_mean: 0.50
  max_cost_ratio: 0.96
  min_utilization: 0.70
  min_savings_usd: 100

confidence:
  min: 25
  max: 97
  drift_warning_cap: 85
  drift_critical_cap: 70
```

Changing a threshold must not change the reference dataset's expected recommendation set without updating `validation_plan.md` and the golden snapshots in `backend/tests/golden/`.
