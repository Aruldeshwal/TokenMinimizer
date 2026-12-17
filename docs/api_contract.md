# API Contract

Base URL: `http://localhost:8000/api/v1`
Content type: `application/json; charset=utf-8`. All timestamps are UTC ISO-8601 with `Z`. All money is USD with 2 decimals. All percentages are 0–100 with 1 decimal.

The OpenAPI schema at `/docs` is generated from the Pydantic models and must match this document. `backend/tests/test_api_contract.py` asserts the response keys listed here.

## 0. Conventions

| Concern | Rule |
|---|---|
| Auth | None in the prototype (single-user local). Production RBAC is documented in `security_governance.md` §2. |
| Owner identity | Supplied in the decision request body (`owner`). Defaults to `local-user` when omitted. |
| Versioning | Path-prefixed `/api/v1`. Breaking changes require `/api/v2`. |
| Errors | `{"detail": "<message>"}` for all 4xx/5xx, plus `{"code": "<machine_code>"}` where listed. |
| Idempotency | `POST /recommendations/{id}/decision` is idempotent for the same `decision` + `note`. |
| Pagination | Not needed at reference scale. `GET /recommendations` supports `limit` (default 200, max 500). |
| CORS | `CORS_ORIGINS` env var, default `http://localhost:3000`. |

## 1. Health

### `GET /healthz` (alias: `GET /health`)

```json
{ "status": "ok", "version": "0.1.0", "database": "ok", "data_dir_present": true }
```

Returns `503` with `{"status":"degraded","database":"unavailable"}` if the DB cannot be opened.

## 2. Trigger Ingestion & Analysis

### `POST /ingest/run`

Re-reads Parquet sources in DuckDB, rebuilds the warehouse objects, runs all enabled detectors, and upserts recommendations. Optional body:

```json
{ "window_days": 30, "rules": ["infra_rightsizing", "ai_prompt_caching"], "dry_run": false, "dataset_id": null }
```

All fields optional. `rules` defaults to every enabled rule. `dry_run: true` computes recommendations without persisting.

**Response `200 OK`:**

```json
{
  "run_id": "3f1c9a52-7d4e-4c1b-9a3e-6b2f0c8d1e77",
  "status": "completed",
  "window": { "start": "2026-11-01T00:00:00Z", "end": "2026-11-30T23:59:59Z", "days": 30 },
  "duration_ms": 4120,
  "records_processed": {
    "cur_rows": 14400,
    "telemetry_rows": 28800,
    "ai_gateway_rows": 52000
  },
  "recommendations_generated": 12,
  "recommendations_resolved": 0,
  "total_potential_monthly_savings": 18450.00,
  "reconciliation": {
    "cur_ai_spend": 23200.00,
    "gateway_computed_spend": 20830.00,
    "attributed_ai_spend": 21980.00,
    "shadow_ai_spend": 1220.00,
    "drift_usd": 1150.00,
    "drift_pct": 4.96,
    "quality": "ok",
    "warning_count": 1
  },
  "data_quality": {
    "quarantined_cur_rows": 0,
    "unpriced_requests": 0,
    "unattributed_gateway_rows": 0,
    "insufficient_history_resources": 0,
    "orphan_telemetry_resources": 0,
    "untagged_cur_spend_usd": 310.00
  }
}
```

**Errors:** `409` if a run is already in progress (`{"detail":"An ingestion run is already in progress.","code":"run_in_progress"}`); `422` for an invalid window, unknown rule ID, or unknown `dataset_id`; `500` on engine failure, with the run recorded as `failed` in `ingestion_runs`.

### `POST /ingest/upload`

Accepts multipart form-data uploads (`cur_file`, `telemetry_file`, `gateway_file` in `.parquet` or `.csv`, plus optional reference CSVs `model_pricing_file`, `instance_pricing_file`, `routing_matrix_file`, `commitment_terms_file` and optional form fields `dataset_id`, `window_days`, `dry_run`). Validates schema columns and enforces the no-raw-prompt/completion-text privacy rule before normalizing CSV inputs to Parquet in DuckDB, filling unreplaced slots from the previous dataset or `DATA_DIR`, and executing the standard `run_ingestion` pipeline. Returns the `IngestRunResponse` payload extended with `"dataset_id"` and `"uploaded_slots"`.

## 3. Executive KPI Summary

### `GET /summary`

**Response `200 OK`:**

```json
{
  "window": { "start": "2026-11-01T00:00:00Z", "end": "2026-11-30T23:59:59Z", "days": 30 },
  "total_monthly_spend": 64200.00,
  "infra_spend": 41000.00,
  "ai_spend": 23200.00,
  "potential_monthly_savings": 18450.00,
  "accepted_monthly_savings": 4200.00,
  "savings_pct_of_spend": 28.7,
  "ai_waste_usd": 7284.80,
  "ai_waste_percentage": 31.4,
  "recommendation_counts": { "pending": 9, "accepted": 2, "rejected": 1, "resolved": 0 },
  "spend_by_service": [
    { "service_name": "checkout-api", "infra_spend": 18400.00, "ai_spend": 0.00 },
    { "service_name": "rag-support-bot", "infra_spend": 4200.00, "ai_spend": 13400.00 },
    { "service_name": "doc-summarizer", "infra_spend": 3100.00, "ai_spend": 8580.00 },
    { "service_name": "nightly-etl", "infra_spend": 14100.00, "ai_spend": 0.00 },
    { "service_name": "unattributed", "infra_spend": 1200.00, "ai_spend": 1220.00 }
  ],
  "savings_by_rule": [
    { "rule_type": "ai_prompt_caching", "category": "ai", "savings": 4820.50 },
    { "rule_type": "ai_retry_loop_waste", "category": "ai", "savings": 2464.30 },
    { "rule_type": "ai_model_routing", "category": "ai", "savings": 3020.00 },
    { "rule_type": "infra_rightsizing", "category": "infra", "savings": 1620.00 },
    { "rule_type": "infra_schedule", "category": "infra", "savings": 1735.70 },
    { "rule_type": "infra_commitment", "category": "infra", "savings": 1240.00 },
    { "rule_type": "infra_family_migration", "category": "infra", "savings": 760.00 },
    { "rule_type": "ai_context_trimming", "category": "ai", "savings": 790.00 },
    { "rule_type": "ai_batch_offload", "category": "ai", "savings": 1270.00 },
    { "rule_type": "ai_provisioned_throughput", "category": "ai", "savings": 480.00 },
    { "rule_type": "infra_consolidation", "category": "infra", "savings": 249.50 }
  ],
  "reconciliation": {
    "cur_ai_spend": 23200.00,
    "gateway_computed_spend": 20830.00,
    "attributed_ai_spend": 21980.00,
    "shadow_ai_spend": 1220.00,
    "drift_usd": 1150.00,
    "drift_pct": 4.96,
    "quality": "ok",
    "warning_count": 1
  },
  "last_run_at": "2026-12-15T10:00:00Z"
}
```

`reconciliation.quality` classifies the **overall** (global) drift: `ok` at 4.96%. `reconciliation.warning_count` is the number of models whose window-level `|drift_pct| > 5%` (reference: `1`, the Haiku model at 9.31%); a model-level warning does not change the overall `ok` label. Per-model detail is served by `GET /reconciliation`.

KPI definitions and reference values: `scoring_model.md` §5. `spend_by_service` and `savings_by_rule` are ordered by amount descending and are derived from persisted data, not hardcoded.

## 4. List Ranked Recommendations

### `GET /recommendations`

**Query parameters**

| Param | Values | Default |
|---|---|---|
| `category` | `infra` \| `ai` | all |
| `status` | `pending` \| `accepted` \| `rejected` \| `resolved` \| `all` | `all` |
| `impact` | `low` \| `medium` \| `high` | all |
| `service` | substring match on `service_name`, case-insensitive | all |
| `rule_type` | exact rule ID | all |
| `sort` | `priority` \| `savings` \| `confidence` \| `impact` | `priority` |
| `limit` | 1–500 | 200 |

**Response `200 OK`:**

```json
{
  "total": 12,
  "items": [
    {
      "id": "rec_7f3a91c2b0",
      "category": "ai",
      "rule_type": "ai_prompt_caching",
      "service_name": "rag-support-bot",
      "resource_identifier": "anthropic.claude-3-5-sonnet-20241022-v2:0",
      "title": "Enable prompt caching for a repeated 2,410-token system prefix",
      "estimated_monthly_savings": 4820.50,
      "performance_impact": "low",
      "impact_summary": "Cuts time-to-first-token by roughly 30-40% on cache hits; no change to output quality.",
      "confidence_score": 92,
      "priority_score": 4434.86,
      "status": "pending",
      "basis": "standalone",
      "rationale": "89.1% of rag-support-bot's 27,700 daily requests on claude-3-5-sonnet share an identical 2,410-token prefix (hash 9c1f2a7b3d4e…) with no cache reads. Cached reads bill at 10% of input price.",
      "evidence": {
        "current_monthly_cost": 11200.00,
        "projected_monthly_cost": 6379.50,
        "repeat_prefix_rate_pct": 89.1,
        "prefix_tokens": 2410,
        "avg_input_tokens": 2890,
        "daily_requests": 27700,
        "cacheable_reads": 740900,
        "cache_writes": 8640,
        "write_overhead_usd": 15.60,
        "p95_latency_ms": 1840,
        "ttft_p50_ms": 620,
        "prefix_hash": "9c1f2a7b3d4e"
      },
      "created_at": "2026-12-15T10:00:00Z",
      "updated_at": "2026-12-15T10:00:00Z"
    }
  ]
}
```

Ordering: `priority_score DESC, estimated_monthly_savings DESC, confidence_score DESC, id ASC` for `sort=priority`.

## 5. Single Recommendation

### `GET /recommendations/{id}`

Returns the same object shape as an `items[]` entry plus:

```json
{
  "audit": [
    {
      "decision": "accepted",
      "owner": "platform-team",
      "note": "Approved for Q1 sprint.",
      "created_at": "2026-12-15T10:15:00Z"
    }
  ],
  "first_seen_run_id": "3f1c9a52-7d4e-4c1b-9a3e-6b2f0c8d1e77",
  "last_seen_run_id": "3f1c9a52-7d4e-4c1b-9a3e-6b2f0c8d1e77"
}
```

`404` with `{"detail":"Recommendation rec_xxx not found.","code":"not_found"}` when missing.

## 6. Submit Owner Decision

### `POST /recommendations/{id}/decision`

**Request body**

```json
{
  "decision": "accepted",
  "owner": "platform-team",
  "note": "Approved for Q1 sprint; compatible with Bedrock prompt caching."
}
```

| Field | Rules |
|---|---|
| `decision` | required, `accepted` \| `rejected` |
| `owner` | optional, 1–64 chars, defaults to `local-user` |
| `note` | optional, max 500 chars, stored verbatim |

**Response `200 OK`:**

```json
{
  "id": "rec_7f3a91c2b0",
  "status": "accepted",
  "owner": "platform-team",
  "note": "Approved for Q1 sprint; compatible with Bedrock prompt caching.",
  "updated_at": "2026-12-15T10:15:00Z",
  "accepted_monthly_savings": 4200.00
}
```

**Transition rules**

| From | To | Result |
|---|---|---|
| `pending` | `accepted` / `rejected` | `200`, audit row appended |
| `accepted` | `rejected` (or reverse) | `200`, audit row appended, `accepted_monthly_savings` recalculated |
| same status, same note | — | `200`, no audit row (idempotent) |
| same status, different note | — | `200`, audit row appended |
| `resolved` | `accepted` / `rejected` | `409` `{"code":"recommendation_resolved"}` — a resolved item cannot be decided |
| unknown id | — | `404` |
| invalid enum / over-long note | — | `422` |

`accepted_monthly_savings` in the response is the account-wide accepted total after the decision, so the UI can update the KPI without a second call.

## 7. Audit Trail

### `GET /recommendations/{id}/audit`

```json
{
  "items": [
    {
      "decision": "accepted",
      "owner": "platform-team",
      "note": "Approved for Q1 sprint.",
      "recommendation_snapshot": { "estimated_monthly_savings": 4820.50, "confidence_score": 92, "status": "pending" },
      "created_at": "2026-12-15T10:15:00Z"
    }
  ]
}
```

Append-only. No endpoint may modify or delete audit rows.

## 8. Reconciliation Detail

### `GET /reconciliation`

**Query parameters:** `quality` (`ok|warning|critical`), `limit` (default 50).

```json
{
  "summary": {
    "cur_ai_spend": 23200.00,
    "gateway_computed_spend": 20830.00,
    "attributed_ai_spend": 21980.00,
    "shadow_ai_spend": 1220.00,
    "drift_usd": 1150.00,
    "drift_pct": 4.96,
    "quality": "ok",
    "warning_count": 1
  },
  "warnings": [
    {
      "model_id": "anthropic.claude-3-5-haiku-20241022-v1:0",
      "drift_pct": 9.31,
      "quality": "warning"
    }
  ],
  "by_model": [
    {
      "model_id": "anthropic.claude-3-5-sonnet-20241022-v2:0",
      "cur_cost": 15400.00,
      "gateway_cost": 14700.00,
      "drift_usd": 700.00,
      "drift_pct": 4.55,
      "quality": "ok",
      "shadow_spend": 0.00
    },
    {
      "model_id": "anthropic.claude-3-5-haiku-20241022-v1:0",
      "cur_cost": 2900.00,
      "gateway_cost": 2630.00,
      "drift_usd": 270.00,
      "drift_pct": 9.31,
      "quality": "warning",
      "shadow_spend": 0.00
    },
    {
      "model_id": "amazon.titan-embed-text-v2:0",
      "cur_cost": 3680.00,
      "gateway_cost": 3500.00,
      "drift_usd": 180.00,
      "drift_pct": 4.89,
      "quality": "ok",
      "shadow_spend": 0.00
    }
  ],
  "shadow_spend": [
    { "model_id": "meta.llama3-1-70b-instruct-v1:0", "cur_cost": 1220.00, "gateway_cost": 0.00, "reason": "no_gateway_traffic" }
  ]
}
```

`warnings` lists the models whose window-level `|drift_pct| > 5%` (max 20, sorted by absolute drift; here the single Haiku warning). `warning_count` is its length. `by_model` covers models with gateway traffic: `Σ cur_cost = 21,980.00` (= `attributed_ai_spend`), `Σ gateway_cost = 20,830.00` (= `gateway_computed_spend`), `Σ drift_usd = 1,150.00`. Shadow models appear only in `shadow_spend` (`$1,220.00`). Together: `by_model.cur_cost + shadow_spend.cur_cost = 21,980.00 + 1,220.00 = 23,200.00 = cur_ai_spend`. `quality` per `by_model` row is computed from that row's `drift_pct`; `warning_count = 1` counts the Haiku row.

## 9. Reference Data

### `GET /reference/models`

Returns the price book rows the engine used (`model_id`, `display_name`, `tier`, prices, cache/batch support). Used by the UI tooltip and by tests.

### `GET /reference/rules`

Returns the effective `rules.yaml` thresholds (read-only), so the UI can display the threshold behind a rationale.

## 10. Error Codes

| HTTP | `code` | Meaning |
|---|---|---|
| 400 | `bad_request` | Malformed body or query |
| 404 | `not_found` | Unknown recommendation ID |
| 409 | `run_in_progress` | Concurrent ingestion run |
| 409 | `recommendation_resolved` | Decision attempted on a resolved item |
| 422 | `validation_error` | Pydantic validation failure (FastAPI default body) |
| 500 | `engine_error` | Ingestion or scoring failure |
| 503 | `database_unavailable` | Health check failure |

## 11. Contract Tests

`backend/tests/test_api_contract.py` must assert:

1. Every documented key exists with the documented type.
2. `/summary` totals satisfy `infra_spend + ai_spend == total_monthly_spend` (exact to 2dp).
3. `potential_monthly_savings` equals the sum of non-resolved recommendation savings.
4. `accepted_monthly_savings` equals the sum of accepted savings.
5. `recommendation_counts` sums to the number of recommendations returned with `status=all`.
6. Re-submitting an identical decision does not change the audit length.
7. Decision on a resolved recommendation returns `409`.
8. No response body contains a field matching `prompt_text|completion_text|messages|content`.
9. `/reconciliation` satisfies `Σ by_model.cur_cost + Σ shadow_spend.cur_cost == summary.cur_ai_spend`, `Σ by_model.gateway_cost == summary.gateway_computed_spend`, and `summary.warning_count == count(by_model where quality == "warning")` (reference: 1).
