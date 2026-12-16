# System Architecture

## 1. Purpose and Shape

TokenMinimizer is a four-layer pipeline. It joins billing data to runtime behaviour, converts that join into ranked, explainable recommendations, and records human decisions against them.

```text
+----------------------------------------------------------------------------------+
| 1. DATA SOURCES (Parquet / CSV)                                                   |
|   [AWS CUR 2.0 export]     [OTEL / Datadog hourly]     [AI Gateway request logs]  |
|    cost + tags              utilization + latency       tokens, model, retries    |
+-------------+----------------------+---------------------------+------------------+
              |                      |                           |
              v                      v                           v
+----------------------------------------------------------------------------------+
| 2. INGESTION & ATTRIBUTION (DuckDB, in-process)                                   |
|   normalize -> quarantine -> hourly/daily marts -> gateway cost -> CUR reconcile  |
|   outputs: mart_resource_profile, mart_attribution_daily, mart_reconciliation     |
+-----------------------------------------+----------------------------------------+
                                          |
                                          v
+----------------------------------------------------------------------------------+
| 3. DETECTION & SCORING (Python, pure functions)                                   |
|   4 infra detectors (P0) + 4 AI detectors (P0) + 3 P1 detectors                   |
|   savings -> confidence -> impact -> priority score -> deterministic IDs          |
+-----------------------------------------+----------------------------------------+
                                          |
                                          v
+----------------------------------------------------------------------------------+
| 4. SERVING & GOVERNANCE (FastAPI + Next.js)                                       |
|   SQLite/PostgreSQL: recommendations, decisions, audit, runs                      |
|   REST /api/v1: summary, recommendations, decisions, reconciliation               |
|   UI: KPI strip, spend/savings charts, ranked table, trade-off drawer             |
+----------------------------------------------------------------------------------+
```

## 2. Layer Responsibilities

### Layer 1 — Sources

| Source | What it proves | Grain |
|---|---|---|
| AWS CUR 2.0 | What was billed, to which account/resource/model, under which commitment | line item × resource × day |
| Telemetry | How hard each resource actually worked | resource × metric × hour |
| AI Gateway | Which application called which model, with how many tokens, how often retried, how fast | request attempt |

The three sources answer different questions on purpose. Cost alone cannot say whether a resource is oversized; utilization alone cannot say what it costs; gateway logs alone cannot prove what AWS actually billed. The product exists because none of them is sufficient alone.

### Layer 2 — Ingestion & Attribution

Implemented in `backend/engine/ingest.py` and `backend/engine/attribution.py`.

1. **Normalize** — cast timestamps to UTC, compute `usage_date`, compute `effective_cost`, coalesce tags.
2. **Quarantine** — rows failing schema or price-book checks are counted, never dropped silently (`data_schemas.md` §8).
3. **Build marts** — `mart_resource_daily`, `mart_resource_profile`, `mart_app_ai_daily`, `mart_cur_bedrock_daily`.
4. **Price requests** — apply the gateway cost model (`data_schemas.md` §4.2) per attempt.
5. **Reconcile** — compare gateway-computed cost to CUR Bedrock actuals per `(day, model)`, allocate drift proportionally, isolate shadow spend.
6. **Persist marts** — write DuckDB tables so detectors only run SQL, never re-parse raw files.

Attribution is **gateway-authoritative with CUR reconciliation**: the gateway supplies per-application unit economics, CUR supplies the billed total, and the difference is surfaced rather than hidden. Full rationale: ADR-005 in `architecture_decision_records.md`.

### Layer 3 — Detection & Scoring

Each detector is a pure function `detect(con, ctx) -> list[RecommendationCreate]` (contract in `recommendation_rules.md` §0). Detectors do not write to the database, call the network, or read the clock.

```
savings (per rule formula)
   -> confidence (base x window x stability, then caps)
   -> impact multiplier (low 1.0 / medium 0.8 / high 0.6)
   -> priority_score = savings x confidence/100 x multiplier
```

`engine/scoring.py` owns the formula, rounding, tie-breakers, and the no-double-count `basis` rule. `engine/service.py` orchestrates: run detectors → upsert → mark resolved → return run summary.

### Layer 4 — Serving & Governance

- **Persistence:** SQLAlchemy models for `recommendations`, `decision_audit`, `ingestion_runs`. SQLite by default; `DATABASE_URL` swaps to PostgreSQL with no code change.
- **API:** FastAPI routers under `/api/v1`, Pydantic response models that mirror `api_contract.md`.
- **UI:** Next.js App Router. Server components fetch on first paint; client components handle filtering, the drawer, and optimistic decision updates.
- **Governance:** acceptance is advisory. It records an approved change record and an immutable audit entry; it never calls AWS. See ADR-006.

## 3. Runtime Sequence — `POST /ingest/run`

```text
Client            API                Engine                 DuckDB            SQLite
  |  POST run       |                   |                      |                 |
  |---------------->|                   |                      |                 |
  |                 | acquire run lock  |                      |                 |
  |                 |------------------>|                      |                 |
  |                 |                   | read parquet ------->|                 |
  |                 |                   | build marts -------->|                 |
  |                 |                   | reconcile ---------->|                 |
  |                 |                   | run 11 detectors --->|                 |
  |                 |                   | score + dedupe       |                 |
  |                 |                   | upsert ------------------------------>|
  |                 |                   | mark resolved ------------------------>|
  |                 |                   | record run --------------------------->|
  |                 |<------------------| summary              |                 |
  |<----------------| 200 run summary   |                      |                 |
```

Failure semantics: a detector exception fails the run (status `failed`, error recorded) but never partially commits recommendations — upserts happen in a single transaction after all detectors succeed. The run lock is process-local plus a DB row check; a stale lock older than 15 minutes is reclaimed.

## 4. Component Map

| Path | Responsibility |
|---|---|
| `backend/main.py` | FastAPI app factory, CORS, router mounting, startup checks |
| `backend/api/summary.py` | `/summary`, `/reconciliation` |
| `backend/api/recommendations.py` | list/get/decision/audit |
| `backend/api/ingest.py` | `/ingest/run`, run lock |
| `backend/engine/ingest.py` | parquet → DuckDB marts |
| `backend/engine/attribution.py` | gateway pricing + CUR reconciliation + shadow spend |
| `backend/engine/scoring.py` | priority, confidence, KPI aggregation |
| `backend/engine/detectors/` | one module per rule, `registry.py` lists enabled rules |
| `backend/engine/service.py` | orchestration, upsert, resolve |
| `backend/db/` | SQLAlchemy models, session, migrations-lite |
| `backend/schemas/` | Pydantic request/response models |
| `backend/scripts/generate_mock_data.py` | deterministic synthetic dataset |
| `frontend/app/page.tsx` | dashboard shell |
| `frontend/components/` | KPI strip, charts, table, drawer, filters |
| `frontend/lib/api.ts` | typed client generated from `api_contract.md` shapes |

## 5. Technology Choices

| Layer | Choice | Why |
|---|---|---|
| Analytical engine | DuckDB | Columnar joins over Parquet with zero infrastructure; SQL stays portable to Athena/Snowflake |
| API | FastAPI + Pydantic | Typed contracts, automatic OpenAPI, fast iteration |
| State | SQLite (PostgreSQL-compatible via SQLAlchemy) | Zero-config demo, production-swappable |
| Frontend | Next.js + TypeScript + Tailwind + Recharts | Fast to build a credible dashboard with typed data |
| Data generation | Python + pandas/pyarrow | Deterministic fixtures with planted ground truth |

## 6. Scaling Path (documented, not built)

| Prototype | Production |
|---|---|
| Local Parquet | S3 CUR 2.0 export + Firehose gateway logs |
| DuckDB in-process | Athena or Snowflake, dbt models for marts |
| In-process detectors on request | Scheduled jobs (Step Functions / Airflow), one task per detector |
| SQLite | Aurora PostgreSQL with per-tenant schemas |
| Advisory accept | Terraform PR generation + approval workflow |
| Exact prefix hashing | + embedding-based semantic cache detection |
| Synthetic data | Real CUR + gateway + OTEL with tag governance |

The four-layer shape does not change; only the execution engines swap. That is the point of keeping detectors as pure SQL/Python functions over named marts.

## 7. Non-Goals

- Real-time streaming ingestion (Kafka/Kinesis).
- Automated remediation against live AWS APIs.
- Multi-tenant identity and RBAC.
- Full FOCUS 1.2 conformance (the CUR subset is FOCUS-compatible in spirit, not certified).
