# System Overview

## 1. Purpose

TokenMinimizer closes the gap between what company XYZ spends on AWS and AI, and what that spend actually delivers. Finance sees a CUR bill; engineering sees telemetry; AI usage lives in gateway logs. None of the three answers the only question that matters: *which specific change reduces cost without breaking performance or quality?*

The system ingests all three sources, evaluates every resource and AI workload against cost, performance, and efficiency objectives, and produces a ranked list of recommendations. Each one carries an estimated monthly saving, an expected performance or quality impact, a confidence score, and a stated rationale.

## 2. Target Users

| User | What they need | What they get |
|---|---|---|
| FinOps / cloud finance analyst | Where the money goes and what is recoverable | Spend and savings KPIs, savings by rule, commitment coverage, reconciliation drift |
| Engineering / service owner | Proof that a change is safe | Before/after metrics, evidence payload, confidence, impact badge, accept/reject with note |
| AI platform team | Token efficiency and runaway usage | Cache hit gaps, retry/loop waste, model routing candidates, async batching, provisioned throughput fit |
| Engineering leadership | Whether the programme is working | Accepted vs identified savings, decision audit trail, per-team attribution |

## 3. Core Principles

1. **Unit economics over raw totals.** High token spend on a high-value endpoint can be healthy. Moderate spend caused by four retries per request is pure margin leakage. Every recommendation is expressed per service and per month, not as an account-level lump.
2. **Evidence before action.** No recommendation can be accepted without a rationale and a numeric evidence payload. The UI enforces this by putting the evidence in the drawer, not the table.
3. **Reconcile, never assume.** Gateway logs give per-application cost; CUR gives billed truth. The engine publishes the difference as drift and shadow spend instead of quietly trusting one side (`data_schemas.md` §6.1).
4. **Advisory by default.** The prototype never mutates AWS. Acceptance creates an approved change record and an audit entry; execution stays human (ADR-006).
5. **Deterministic and reproducible.** Same inputs and seed produce the same recommendations, IDs, ordering, and totals. This is what makes the demo and the tests trustworthy.

## 4. Functional Pillars

### 4.1 Unified ingestion and reconciliation

- Normalizes CUR 2.0, hourly telemetry, and gateway request logs into a shared DuckDB warehouse.
- Prices every LLM attempt from a versioned model price book (input, output, cache read, cache write).
- Reconciles gateway-computed Bedrock cost against CUR Bedrock actuals per model-day, allocates drift proportionally, and isolates untagged/shadow AI spend.
- Quarantines bad rows and reports them instead of dropping them.

### 4.2 Multi-objective evaluation

Every workload is evaluated on three axes:

| Axis | Signals |
|---|---|
| Cost | effective monthly run-rate, on-demand vs covered spend, cost per request, cost per 1K tokens |
| Performance | p95 CPU/memory, p95 latency, TTFT, error rate, request volume |
| Efficiency | utilization headroom, cache hit rate, output-token ratio, retry rate, async share, throughput stability |

### 4.3 Recommendation coverage

Eleven rules across infrastructure and AI. Eight are required for the demo (P0); three complete assignment coverage (P1).

| Category | Rule | Action |
|---|---|---|
| Infra | `infra_rightsizing` | downsize an oversized instance |
| Infra | `infra_family_migration` | move compatible x86 to Graviton |
| Infra | `infra_schedule` | stop non-prod outside working hours |
| Infra | `infra_commitment` | buy or reduce Savings Plan coverage |
| Infra | `infra_consolidation` (P1) | merge under-utilized instances |
| AI | `ai_model_routing` | route simple tasks to a cheaper model |
| AI | `ai_prompt_caching` | enable provider prompt caching |
| AI | `ai_context_trimming` | cut redundant non-prefix context |
| AI | `ai_retry_loop_waste` | remove retries and identical-prompt loops |
| AI | `ai_batch_offload` (P1) | move async traffic to batch pricing |
| AI | `ai_provisioned_throughput` (P1) | match provisioned vs on-demand to load shape |

Full thresholds and formulas: `recommendation_rules.md`.

### 4.4 Explainable scoring

```
priority_score = estimated_monthly_savings × (confidence / 100) × impact_multiplier
```

Confidence is calibrated from observation-window completeness, utilization stability, and attribution quality — not asserted. Details and worked examples: `scoring_model.md`.

### 4.5 Human-in-the-loop governance

- Owner accepts or rejects with an optional note.
- Every decision appends an immutable audit row containing a snapshot of the recommendation at decision time.
- Re-running ingestion refreshes metrics but never resets a decision.
- A recommendation that stops firing becomes `resolved` and leaves the savings total; if it fires again, its previous decision is restored.

## 5. Reference Dataset and Expected Outcome

The demo runs on a deterministic 30-day synthetic dataset (`seed=42`) with four services and one deliberately untagged AI caller:

| Service | Profile | Planted inefficiency |
|---|---|---|
| `rag-support-bot` | prod, high-volume RAG chat on Claude 3.5 Sonnet | repeated 2,410-token system prefix uncached; retry storms on 429s; long chat history |
| `checkout-api` | prod, `m5.24xlarge` x86 | API node p95 CPU 14% (p50 10%), mem 30%; sibling worker tagged architecture-compatible; no Savings Plan coverage |
| `doc-summarizer` | prod, async document pipeline on Claude 3.5 Sonnet | premium model for short extraction; async traffic on on-demand pricing |
| `nightly-etl` | staging, always-on ETL box | zero off-hours traffic, running 168 h/week |
| untagged notebook | direct Bedrock SDK calls | shadow AI spend, no gateway instrumentation |

Expected output: 12 recommendations, **$18,450.00/month** identified savings (28.7% of $64,200 spend), 31.4% AI waste, 9 pending / 2 accepted / 1 rejected. Exact per-recommendation truth table: `validation_plan.md` §3.

## 6. Scope

**In scope (prototype)**

- Deterministic synthetic dataset with planted ground truth and a documented truth table.
- DuckDB ingestion, gateway pricing, CUR reconciliation, shadow-spend detection.
- 8 P0 detectors (+3 P1 if time allows), scoring, confidence calibration, no-double-count basis.
- FastAPI service with 10 endpoints and contract tests.
- Next.js dashboard: KPI strip, two charts, filterable ranked table, trade-off drawer, accept/reject with audit.
- Documentation set including CLI build prompt, validation plan, demo script, and one-page write-up.

**Out of scope (documented roadmap, `roadmap.md`)**

- Automated remediation (Terraform PRs, AWS API mutation).
- Real-time streaming ingestion.
- Semantic/embedding-based cache detection.
- Multi-tenant RBAC and SSO.
- Real CUR ingestion from S3 (the schema is real; the loader is local).

## 7. Success Criteria

The prototype is successful when:

1. `make demo` produces the reference dataset and the documented recommendation set within tolerance (`validation_plan.md` §4).
2. Every recommendation displays savings, impact, confidence, and a rationale that cites its own evidence.
3. Accepting a recommendation updates the accepted-savings KPI and appends exactly one audit row.
4. Re-running ingestion preserves decisions and produces identical IDs.
5. The 5-minute recording can be delivered without touching a terminal (`demo_script.md`).
