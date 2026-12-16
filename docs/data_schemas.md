# Data Schemas & Contracts

This document is the single source of truth for every table, column, unit, and file the engine reads or writes. Detectors, generators, API schemas, and tests must all conform to it. If code needs a column that is not defined here, update this document first.

## 1. Global Conventions

| Concern | Rule |
|---|---|
| Timestamps | UTC, ISO-8601 with `Z` suffix (`2026-11-15T14:00:00Z`). Daily grains use `usage_date` (`DATE`, UTC). |
| Money | USD. Stored as `DECIMAL`/`DOUBLE` full precision; rounded to 2 decimals only at the API boundary. |
| Percentages | Stored 0–100 (not 0–1) unless the column name ends in `_ratio`. |
| Token counts | 64-bit integers. Never floats. |
| Identifiers | `snake_case`. Parquet files and columns are lowercase. |
| Storage format | Parquet (zstd) for all datasets. CSV allowed only for reference price books. |
| File layout | `data/cur/*.parquet`, `data/telemetry/*.parquet`, `data/ai_gateway/*.parquet`, `data/reference/*.csv`. |
| Missing data | `NULL` for unknown. Never sentinel values (`-1`, `"N/A"`). Detectors must be NULL-safe. |
| Raw prompt text | **Forbidden.** No column may store prompt or completion content. Only token counts and hashes. |

### 1.1 Reference Dataset Files

| File | Grain | Approx rows (30 days) |
|---|---|---|
| `data/cur/cur_export.parquet` | one row per CUR line item per resource per usage type per day | ~14,400 |
| `data/telemetry/telemetry_hourly.parquet` | one row per resource per metric per hour | ~28,800 |
| `data/ai_gateway/gateway_requests.parquet` | one row per LLM request attempt | ~52,000 |
| `data/reference/model_pricing.csv` | one row per model | ~10 |
| `data/reference/instance_pricing.csv` | one row per instance type | ~40 |
| `data/reference/routing_matrix.csv` | one row per (source_model, target_model) | ~12 |
| `data/reference/commitment_terms.csv` | one row per commitment term | ~6 |

The generator writes all files atomically and deterministically for `seed=42` (see `validation_plan.md` §2).

---

## 2. AWS CUR 2.0 Export (Subset)

The prototype consumes a **subset of real CUR 2.0 columns** with identical names so that a real S3 CUR export can be dropped in without schema changes. CUR 2.0 uses `line_item_product_code` (formerly `product_servicecode`).

### 2.1 Columns

| Column | Type | Null | Notes |
|---|---|---|---|
| `bill_payer_account_id` | VARCHAR | no | 12-digit account ID |
| `line_item_usage_account_id` | VARCHAR | no | Member account |
| `line_item_line_item_type` | VARCHAR | no | See §2.2 |
| `line_item_usage_start_date` | TIMESTAMP (UTC) | no | Start of usage hour/day |
| `line_item_usage_end_date` | TIMESTAMP (UTC) | no | End of usage hour/day |
| `line_item_product_code` | VARCHAR | no | `AmazonEC2`, `AmazonRDS`, `AmazonBedrock`, `AmazonS3`, `AWSLambda`, `AmazonEBS`, … |
| `line_item_usage_type` | VARCHAR | no | e.g. `BoxUsage:m5.24xlarge`, `USE1-InputTokens-Anthropic.Claude3.5Sonnet`, `EBS:VolumeUsage.gp3` |
| `line_item_operation` | VARCHAR | yes | e.g. `RunInstances`, `InvokeModel`, `CreateDBInstance` |
| `line_item_resource_id` | VARCHAR | yes | EC2 `i-…`, RDS `db-…`, volume `vol-…`. NULL for account-level charges. |
| `line_item_usage_amount` | DOUBLE | no | Quantity in `pricing_unit` |
| `pricing_unit` | VARCHAR | no | `Hrs`, `GB-Mo`, `Requests`, `1K tokens`, … |
| `line_item_unblended_cost` | DOUBLE | no | On-demand list cost of the line item |
| `line_item_currency_code` | VARCHAR | no | Always `USD` in prototype |
| `savings_plan_savings_plan_effective_cost` | DOUBLE | yes | Amortized cost when covered by a Savings Plan |
| `savings_plan_savings_plan_arn` | VARCHAR | yes | Plan ARN for covered usage |
| `savings_plan_total_commitment_to_date` | DOUBLE | yes | Cumulative commitment for the plan (RecurringFee rows) |
| `savings_plan_used_commitment` | DOUBLE | yes | Cumulative used commitment |
| `pricing_term` | VARCHAR | yes | `OnDemand`, `Reserved`, `SavingsPlan` |
| `product_instance_type` | VARCHAR | yes | `m5.24xlarge`, `db.r6g.large`, … (compute only) |
| `product_region` | VARCHAR | yes | `us-east-1`, … |
| `product_operating_system` | VARCHAR | yes | `Linux`, `Windows` |
| `resource_tags_user_app` | VARCHAR | yes | `tag_app`, e.g. `checkout-api` |
| `resource_tags_user_env` | VARCHAR | yes | `tag_env`: `prod`, `staging`, `dev`, `qa`, `sandbox` |
| `resource_tags_user_team` | VARCHAR | yes | Owning team |
| `resource_tags_user_cost_center` | VARCHAR | yes | Finance cost center |
| `resource_tags_user_arch_compatible` | VARCHAR | yes | `"true"` if the workload is verified to run on arm64 |

### 2.2 Line Item Types

| Type | Meaning | Included in "spend"? |
|---|---|---|
| `Usage` | On-demand usage | Yes |
| `SavingsPlanCoveredUsage` | Usage covered by a Savings Plan (use `savings_plan_savings_plan_effective_cost`) | Yes |
| `SavingsPlanRecurringFee` | Amortized Savings Plan commitment fee | Yes |
| `RIFee` | Reserved Instance recurring fee | Yes |
| `DiscountedUsage` | RI-covered usage | Yes |
| `Fee` | Other service fees | Yes |
| `Tax`, `Credit`, `Refund`, `Discount` | Not operating spend | No |

### 2.3 Cost Basis Rules

- **Effective cost** per row: `COALESCE(savings_plan_savings_plan_effective_cost, line_item_unblended_cost)`.
- **Operating spend** = `SUM(effective_cost)` filtered to the included line item types in §2.2.
- **On-demand (uncovered) cost** = rows where `line_item_line_item_type = 'Usage'`.
- **Bedrock actuals** = rows where `line_item_product_code = 'AmazonBedrock'`.
- Rows with `line_item_resource_id IS NULL` and `line_item_product_code IN ('AmazonEC2','AmazonRDS')` are quarantined and counted in `data_quality.quarantined_rows` (never silently dropped).

---

## 3. Infrastructure Telemetry (OTEL / Datadog Export)

Long format, hourly buckets. One row per `(timestamp_utc, resource_id, metric)`.

| Column | Type | Null | Notes |
|---|---|---|---|
| `timestamp_utc` | TIMESTAMP (UTC) | no | Start of the hourly bucket |
| `resource_id` | VARCHAR | no | Joins to `cur.line_item_resource_id` |
| `service_name` | VARCHAR | yes | `tag_app` |
| `env` | VARCHAR | yes | `tag_env` |
| `metric` | VARCHAR | no | See §3.1 |
| `value` | DOUBLE | no | Metric value |
| `unit` | VARCHAR | no | `percent`, `ms`, `count`, `bytes`, `ratio` |

### 3.1 Metric Catalog

| Metric | Unit | Used by |
|---|---|---|
| `cpu_utilization_pct` | percent | rightsizing, family migration, scheduling, consolidation |
| `memory_utilization_pct` | percent | rightsizing, consolidation |
| `request_count` | count | scheduling, consolidation |
| `error_count` | count | impact summaries, health guard |
| `latency_p50_ms` | ms | stability factor, health guard |
| `latency_p95_ms` | ms | stability factor, impact summaries |
| `network_in_bytes` / `network_out_bytes` | bytes | evidence only |
| `db_connections_avg` | count | evidence only |

### 3.2 Derived Daily Rollups (`mart_resource_daily`)

Per `(usage_date, resource_id)`:

`p50_cpu_pct`, `p95_cpu_pct`, `avg_cpu_pct`, `p95_mem_pct`, `avg_mem_pct`, `total_requests`, `total_errors`, `p95_latency_ms`, `observation_hours`, `p95_p50_cpu_ratio`.

`p95` is computed with `quantile_cont(value, 0.95)` over hourly observations. Resources with fewer than 14 observed days are flagged `insufficient_history = true` and skipped by utilization rules.

---

## 4. AI Gateway Logs

One row per LLM request **attempt**. No prompt or completion text.

| Column | Type | Null | Notes |
|---|---|---|---|
| `request_id` | VARCHAR | no | Unique attempt ID |
| `trace_id` | VARCHAR | no | Groups all attempts/steps of one user request |
| `session_id` | VARCHAR | yes | Conversation/session |
| `timestamp_utc` | TIMESTAMP (UTC) | no | Request start |
| `tag_app` | VARCHAR | yes | Application name; NULL rows are attributed to `unattributed` and flagged |
| `tag_env` | VARCHAR | yes | `prod`, `staging`, … |
| `team` | VARCHAR | yes | Owning team |
| `provider` | VARCHAR | no | `bedrock` (prototype), `openai`, `anthropic`, … |
| `model_id` | VARCHAR | no | Full Bedrock model/inference-profile ID |
| `input_tokens` | BIGINT | no | Total prompt tokens |
| `prefix_tokens` | BIGINT | no | Tokens in the stable, cacheable prefix (system prompt / instructions). `0` if none. |
| `context_tokens` | BIGINT | no | `input_tokens - prefix_tokens` (chat history, retrieved docs) |
| `output_tokens` | BIGINT | no | Completion tokens |
| `cache_read_tokens` | BIGINT | no | Prompt tokens served from cache (0 if cache disabled) |
| `cache_write_tokens` | BIGINT | no | Prompt tokens written to cache |
| `prompt_hash` | VARCHAR | no | SHA-256 (salted, truncated 16 hex) of the full prompt |
| `prompt_prefix_hash` | VARCHAR | no | SHA-256 (salted, truncated 16 hex) of the normalized stable prefix |
| `latency_ms` | INTEGER | no | End-to-end latency |
| `ttft_ms` | INTEGER | yes | Time to first token (streaming only) |
| `status_code` | INTEGER | no | 200, 429, 500, 503, … |
| `retry_attempt` | INTEGER | no | 1 = initial attempt, 2 = first retry, … |
| `agent_step_index` | INTEGER | no | 1 for single call; increments for multi-step agent calls in a trace |
| `is_stream` | BOOLEAN | no | Streaming response |
| `traffic_class` | VARCHAR | no | `interactive` or `async` (non-real-time) |
| `task_class` | VARCHAR | yes | Optional gateway classifier: `classification`, `extraction`, `routing`, `faq`, `summarization`, `generation`, `reasoning`, `agent` |
| `max_tokens` | INTEGER | yes | Requested completion cap |
| `temperature` | DOUBLE | yes | Sampling temperature |
| `cost_usd` | DOUBLE | no | Gateway-computed cost for this attempt (see §4.2) |

### 4.1 Privacy Rules

- Raw prompt and completion text are never persisted, logged, or accepted by any endpoint.
- Hashes are salted: `sha256(salt + "\x1f" + normalized_text)` truncated to 16 hex chars. The salt lives in env (`PROMPT_HASH_SALT`) and is never committed.
- `prompt_prefix_hash` is computed over the normalized prefix (whitespace collapsed, trailing spaces trimmed) so trivial formatting differences do not defeat cache detection.
- A schema test asserts no gateway/telemetry/CUR table contains a column matching `prompt_text|completion_text|messages|body|content`.

### 4.2 Gateway Cost Model (Authoritative Per-Request Cost)

For each request attempt:

```
cost_usd =
    (input_tokens - cache_read_tokens - cache_write_tokens) / 1000 * input_usd_per_1k
  + cache_read_tokens  / 1000 * cache_read_usd_per_1k
  + cache_write_tokens / 1000 * cache_write_usd_per_1k
  + output_tokens      / 1000 * output_usd_per_1k
```

All prices come from `model_pricing.csv`. `cache_read_usd_per_1k = 0.10 × input_usd_per_1k` and `cache_write_usd_per_1k = 1.25 × input_usd_per_1k` for cache-capable Anthropic models; `cache_read_usd_per_1k = 0` for models where `supports_prompt_cache = false` (those rows must have zero cache tokens).

If `model_id` is missing from the price book, the request is quarantined into `data_quality.unpriced_requests` and excluded from cost (never assigned price 0 silently).

---

## 5. Reference Tables

### 5.1 `model_pricing.csv`

| Column | Type | Notes |
|---|---|---|
| `model_id` | VARCHAR | Matches `gateway_requests.model_id` and CUR Bedrock usage type |
| `display_name` | VARCHAR | Human label |
| `family` | VARCHAR | `claude-3-5`, `claude-3`, `llama-3-1`, `titan`, … |
| `tier` | VARCHAR | `premium`, `balanced`, `economy` |
| `input_usd_per_1k` | DOUBLE | On-demand input price |
| `output_usd_per_1k` | DOUBLE | On-demand output price |
| `cache_read_usd_per_1k` | DOUBLE | |
| `cache_write_usd_per_1k` | DOUBLE | |
| `supports_prompt_cache` | BOOLEAN | |
| `supports_batch` | BOOLEAN | |
| `context_window_tokens` | INTEGER | |
| `provisioned_mu_usd_month` | DOUBLE | Price per Model Unit per month (NULL if not offered) |
| `mu_tokens_per_min` | INTEGER | Throughput per Model Unit (NULL if not offered) |

### 5.2 `instance_pricing.csv`

| Column | Type | Notes |
|---|---|---|
| `instance_type` | VARCHAR | `m5.24xlarge` |
| `family` | VARCHAR | `m5`, `m6g`, `c7g`, `r6g`, … |
| `arch` | VARCHAR | `x86_64` or `arm64` |
| `vcpu` | INTEGER | |
| `memory_gib` | DOUBLE | |
| `on_demand_hourly_usd` | DOUBLE | |
| `graviton_equivalent` | VARCHAR | arm64 equivalent type (NULL if none) |
| `sp_1yr_no_upfront_rate` | DOUBLE | Effective hourly rate under a 1-yr no-upfront Compute Savings Plan |

### 5.3 `routing_matrix.csv`

| Column | Type | Notes |
|---|---|---|
| `source_model_id` | VARCHAR | Current model |
| `target_model_id` | VARCHAR | Cheaper candidate |
| `task_classes` | VARCHAR | Comma-separated classes the pair is valid for (e.g. `classification,extraction,routing,faq`) |
| `quality_risk` | VARCHAR | `low` / `medium` |
| `notes` | VARCHAR | Rationale hint |

### 5.4 `commitment_terms.csv`

| Column | Type | Notes |
|---|---|---|
| `term_id` | VARCHAR | `compute_sp_1yr_no_upfront` |
| `plan_type` | VARCHAR | `ComputeSavingsPlan` |
| `term_months` | INTEGER | `12` |
| `payment_option` | VARCHAR | `NoUpfront` |
| `discount_rate` | DOUBLE | e.g. `0.28` (28% off on-demand) |

---

## 6. Derived Warehouse Objects (DuckDB)

All created by `engine/ingest.py` as views/tables in a single `run`:

| Object | Grain | Purpose |
|---|---|---|
| `stg_cur` | CUR row | Normalized CUR with `effective_cost`, `usage_date`, tags |
| `stg_telemetry` | telemetry row | Normalized telemetry |
| `stg_ai_requests` | gateway row | Normalized gateway rows with joined prices |
| `mart_resource_daily` | (date, resource_id) | Daily resource cost + utilization rollup |
| `mart_resource_profile` | resource_id | 30-day profile: monthly cost, instance type, tags, p50/p95 CPU/mem, observation days, request volume |
| `mart_app_ai_daily` | (date, tag_app, model_id) | Gateway-computed cost, tokens, request counts, cache reads, retry counts, async share |
| `mart_cur_bedrock_daily` | (date, model_id) | CUR Bedrock actual cost per model per day |
| `mart_reconciliation_daily` | (date, model_id) | Gateway cost vs CUR actual, drift USD, drift %, drift allocation |
| `mart_reconciliation_model` | model_id | Window-level rollup per model: CUR vs gateway cost, drift USD, drift %, quality classification (source for `/reconciliation.by_model`, `warnings`, `warning_count`) |
| `mart_attribution_daily` | (date, tag_app, model_id) | Gateway cost + allocated drift = attributed cost per app |
| `mart_waste_daily` | (date, tag_app, model_id) | Retry cost, loop cost, uncached repeated prefix cost, excess context tokens |

### 6.1 Attribution & Reconciliation Model (Authoritative)

Decision: **gateway-authoritative cost with CUR reconciliation.**

1. **Per-request cost** is computed by the gateway cost model (§4.2). This is the authoritative per-application cost because it distinguishes token types (input, output, cache read, cache write) and models.
2. **Per-app cost** = `SUM(cost_usd)` over gateway requests for that `tag_app`, model, day.
3. **CUR actual** = Bedrock effective cost per `(usage_date, model_id)`. CUR is the source of truth for **total dollars billed**.
4. **Shadow AI spend** = CUR Bedrock cost on a `(day, model_id)` where no gateway rows exist. It is set aside first and never enters drift or proportional allocation.
5. **Reconciliation per `(day, model_id)` with gateway traffic:**
   - `gateway_total = SUM(cost_usd)` for that day/model.
   - `cur_total = SUM(effective_cost)` from CUR for that day/model.
   - `drift_usd = cur_total - gateway_total`.
   - `drift_pct = drift_usd / NULLIF(cur_total, 0) * 100`.
   - `drift_share(app) = drift_usd × (app_gateway_cost / gateway_total)` when `gateway_total > 0`.
   - `attributed_cost(app) = app_gateway_cost + drift_share(app)`.
   - Identity over the window: `attributed_ai_spend + shadow_ai_spend = cur_ai_spend`.
6. **Global figures:**
   - `cur_ai_spend` = all CUR Bedrock cost.
   - `gateway_computed_spend` = all gateway `cost_usd`.
   - `shadow_ai_spend` = sum of step 4.
   - `drift_usd = (cur_ai_spend - shadow_ai_spend) - gateway_computed_spend`.
   - `drift_pct = drift_usd / cur_ai_spend × 100`.
7. Roll `mart_reconciliation_daily` up to `mart_reconciliation_model` per `(model_id)` over the window. Classify each model's published quality from its window-level `drift_pct`: `'ok'` (`|drift_pct| ≤ 5`), `'warning'` (`≤ 15`), `'critical'` (`> 15`). The overall `quality` in `/summary` is classified from the global `drift_pct` (4.96% → `ok`); `warnings` and `warning_count` list and count models with `|drift_pct| > 5%` (quality `warning` or `critical`; reference: 1 — Haiku at 9.31%). Service-level confidence is capped when its model has a warning or critical drift (see `scoring_model.md` §2.2).
8. Non-Bedrock AI services (e.g. `AmazonSageMaker` inference) are out of scope for per-request attribution and are listed under `other_ai_spend` if present in CUR.

Rationale for this choice and rejected alternatives: `architecture_decision_records.md` ADR-005 and `architectural_trade_offs.md` §3.

---

## 7. Persistence Schema (SQLAlchemy — SQLite default, PostgreSQL compatible)

### 7.1 `recommendations`

| Column | Type | Notes |
|---|---|---|
| `id` | VARCHAR(20) PK | `rec_` + first 10 hex of `sha256(rule_type\|service_name\|resource_identifier)` |
| `rule_type` | VARCHAR(40) | e.g. `ai_prompt_caching` |
| `category` | VARCHAR(10) | `infra` / `ai` |
| `service_name` | VARCHAR(80) | `tag_app` or `account` for account-level rules |
| `resource_identifier` | VARCHAR(200) | Instance ID, model ID, or `account` |
| `title` | VARCHAR(200) | |
| `rationale` | TEXT | |
| `estimated_monthly_savings` | NUMERIC(12,2) | |
| `performance_impact` | VARCHAR(10) | `low` / `medium` / `high` |
| `impact_summary` | TEXT | |
| `confidence_score` | INTEGER | 0–100 |
| `priority_score` | NUMERIC(12,2) | |
| `status` | VARCHAR(12) | `pending` / `accepted` / `rejected` / `resolved` |
| `basis` | VARCHAR(40) | `standalone` or `incremental_to:<rec_id>` |
| `evidence_json` | JSON/TEXT | Rule-specific evidence payload |
| `first_seen_run_id` | VARCHAR(36) | |
| `last_seen_run_id` | VARCHAR(36) | |
| `created_at` | TIMESTAMP (UTC) | First detection |
| `updated_at` | TIMESTAMP (UTC) | Last metric refresh or decision |

### 7.2 `decision_audit`

| Column | Type | Notes |
|---|---|---|
| `id` | INTEGER PK AUTOINCREMENT | |
| `recommendation_id` | VARCHAR(20) FK | |
| `decision` | VARCHAR(10) | `accepted` / `rejected` |
| `owner` | VARCHAR(64) | Actor identifier |
| `note` | VARCHAR(500) | Optional |
| `recommendation_snapshot_json` | TEXT | Full recommendation state at decision time |
| `created_at` | TIMESTAMP (UTC) | |

### 7.3 `ingestion_runs`

| Column | Type | Notes |
|---|---|---|
| `run_id` | VARCHAR(36) PK | UUIDv4 |
| `started_at`, `finished_at` | TIMESTAMP (UTC) | |
| `status` | VARCHAR(12) | `completed` / `failed` |
| `records_processed_json` | TEXT | Row counts per source |
| `recommendations_generated` | INTEGER | Active recommendations after run |
| `reconciliation_json` | TEXT | Drift summary |
| `error_message` | TEXT | NULL on success |

The audit table is append-only: no `UPDATE` or `DELETE` statements are permitted on it.

---

## 8. Data Quality Flags

The ingestion run returns a `data_quality` block; any non-zero counter is also logged.

| Flag | Trigger |
|---|---|
| `quarantined_cur_rows` | Null resource_id on EC2/RDS usage rows, negative cost, unparseable timestamp |
| `unpriced_requests` | `model_id` absent from price book |
| `unattributed_gateway_rows` | `tag_app IS NULL` |
| `insufficient_history_resources` | Fewer than 14 observed days |
| `reconciliation_warnings` | Models with window-level `|drift_pct| > 5%` (equals `warning_count` on `/summary`) |
| `orphan_telemetry_resources` | Telemetry `resource_id` absent from CUR |
| `untagged_cur_spend_usd` | CUR spend with `resource_tags_user_app IS NULL` |

---

## 9. Schema Evolution Rules

1. Additive columns only within the prototype; never rename a CUR 2.0 column away from its AWS name.
2. Any new derived field must be documented here before a detector uses it.
3. Generated Parquet must be reproducible: fixed seed, fixed row order, no wall-clock timestamps inside data (use a fixed reference window ending `2026-11-30T23:59:59Z`).
