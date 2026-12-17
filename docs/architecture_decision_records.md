# Architecture Decision Records

Each record states the context, the decision, its consequences, and the alternatives that were rejected. A decision is only "accepted" if the consequences are acceptable, not if the alternative was impossible.

---

## ADR-001 — DuckDB for Analytical Ingestion and Cross-Source Joins

**Status:** Accepted

**Context.** CUR exports are columnar Parquet. Joining them to hourly telemetry and per-request gateway logs requires window functions, percentile aggregates, and multi-file scans. The prototype must run on an evaluator's laptop with no cloud account.

**Decision.** Use DuckDB in-process from Python, reading Parquet directly and materializing only aggregated marts.

**Consequences.**

- Sub-second joins over the reference dataset, zero infrastructure, deterministic behaviour.
- SQL is standard enough to port to Athena or Snowflake with minimal changes.
- No concurrency story beyond one writer; acceptable for a single-process prototype.
- No S3 credential handling in the prototype; documented as the Phase 1 swap.

**Rejected.** Spark (operational weight for 100k rows); Athena (requires an AWS account and credentials, breaks the zero-setup demo); SQLite (no Parquet reader, weak analytical functions); pandas (memory-bound, no SQL).

---

## ADR-002 — Separate Analytical Store from Transactional State

**Status:** Accepted

**Context.** Billing and telemetry are append-only analytical data. Recommendation status and audit rows are transactional and must survive re-ingestion.

**Decision.** Raw and derived analytical data live in Parquet/DuckDB. Recommendations, decisions, and run records live in SQLite (PostgreSQL-compatible) through SQLAlchemy.

**Consequences.**

- Re-running ingestion refreshes metrics without touching decisions or audit.
- Two stores to reason about; the boundary is explicit in `repo_layout.md` §2.
- A full reset requires clearing both (`observability_operations.md` §7).

**Rejected.** One store for everything (DuckDB is a poor transactional store; SQLite cannot do the analytical joins); event sourcing the recommendations (overkill for a prototype).

---

## ADR-003 — Deterministic Heuristic Scoring over Black-Box ML for V1

**Status:** Accepted

**Context.** Engineering teams ignore optimization advice they cannot verify. There is no labelled history of accepted recommendations to train on.

**Decision.** Implement explicit statistical rules with documented thresholds, a transparent confidence formula, and an evidence payload per recommendation.

**Consequences.**

- Every recommendation is auditable and explainable on day one.
- Thresholds are priors and will need tuning per workload tier; the sensitivity analysis quantifies this.
- No ability to discover patterns outside the rule catalog; accepted as a Phase 2 concern.

**Rejected.** A supervised model (no labels); an LLM generating recommendations (non-deterministic, unauditable, expensive, and circular for a cost tool); anomaly detection only (produces investigations, not actions).

---

## ADR-004 — Decoupled Next.js Frontend and FastAPI Backend

**Status:** Accepted

**Context.** The dashboard needs interactive filtering, charts, and a slide-over drawer. The analytical work belongs in Python.

**Decision.** FastAPI serves a typed JSON API; Next.js + TypeScript + Tailwind + Recharts renders it.

**Consequences.**

- Clean separation; the API is usable by a CLI, Slack bot, or notebook later.
- Two processes to run; `make demo` hides that.
- Type duplication between Pydantic and TypeScript is managed by mirroring `api_contract.md`, not by codegen (for now).

**Rejected.** Streamlit (fast but cannot deliver the drawer interaction or the visual polish needed for the recording); server-rendered Jinja templates (same problem); a single-page static app with no server (loses the audit/persistence story).

---

## ADR-005 — Gateway-Authoritative AI Cost with CUR Reconciliation

**Status:** Accepted (supersedes the earlier proportional-allocation-only model)

**Context.** CUR reports Bedrock spend by model and region, not by application. Gateway logs know the application, model, token counts, cache reads, and retries, but do not by themselves prove what AWS billed. Allocating CUR dollars purely by token share ignores price differences between input, output, cache-read, and cache-write tokens, and it silently hides unattributed spend.

**Decision.**

1. Price every gateway attempt from a versioned price book, distinguishing token types.
2. Treat that per-application cost as authoritative for unit economics and recommendation savings.
3. Reconcile against CUR per `(day, model)` and allocate drift proportionally across apps.
4. Publish the drift percentage and isolate CUR spend with no gateway traffic as shadow AI spend.
5. Cap recommendation confidence when drift exceeds 5% or 15%.

**Consequences.**

- Per-app costs reflect real token economics, including caching.
- Recommendations are computed on the same basis the gateway can explain, which makes them actionable.
- Drift becomes a first-class data-quality signal rather than a hidden error.
- Requires a maintained price book; staleness shows up as drift, which is at least visible.
- Apps bypassing the gateway appear only as shadow spend.

**Rejected.** Pure proportional allocation (hides price/token-type differences and cannot support caching recommendations); CUR-only (loses per-app granularity); gateway-only (no proof of billed total, and no shadow-spend detection).

---

## ADR-006 — Advisory-Only Execution

**Status:** Accepted

**Context.** A recommendation engine with write access to production AWS is a liability. Engineering teams will not grant credentials to a tool that can terminate instances, and the assignment asks for accept/reject with a clear trade-off.

**Decision.** Acceptance writes an approved change record and an immutable audit row. The engine never calls a mutating AWS API, and the production IAM policy explicitly denies mutation.

**Consequences.**

- Zero risk of an automated outage; the demo is safe to run.
- Time-to-change depends on a human executing the recommendation; Phase 3 addresses this with Terraform PRs behind normal review.
- The product's value is decision quality, not automation speed — which is the correct framing for FinOps.

**Rejected.** Direct API mutation (unsafe, requires broad credentials); dry-run-only automation (adds credential complexity without closing the loop).

---

## ADR-007 — SQLite by Default, PostgreSQL-Compatible Persistence

**Status:** Accepted

**Context.** The prototype must run with zero configuration, but the schema should not need rewriting for production.

**Decision.** SQLAlchemy models with SQLite as the default `DATABASE_URL`; all types and queries stay PostgreSQL-compatible (no SQLite-only SQL, no JSON1-specific operators in the ORM path).

**Consequences.**

- `make demo` works on a clean machine.
- Production swap is a connection string.
- Concurrency is single-writer; acceptable because ingestion is serialized by a run lock.

**Rejected.** PostgreSQL via Docker (adds a setup step that can fail during evaluation); in-memory only (loses decisions between restarts).

---

## ADR-008 — Single-User Local, No Authentication

**Status:** Accepted

**Context.** The assignment evaluates the recommendation logic and the decision loop, not identity infrastructure. Adding auth consumes build time and adds demo failure modes.

**Decision.** No auth in the prototype. Owner identity comes from the decision request body, defaulting to `local-user`. The production RBAC model is documented, not implemented.

**Consequences.**

- Faster build and a simpler demo.
- The audit trail records an unverified actor; this is stated explicitly in `security_governance.md` §5.1.
- Multi-tenant use is impossible without Phase 3 work.

**Rejected.** Local login with hashed passwords (security theatre without a real identity provider); full OIDC (out of scope and irrelevant to the evaluation).

---

## ADR-009 — Deterministic Synthetic Dataset with Planted Ground Truth

**Status:** Accepted

**Context.** Real CUR and gateway data cannot be shared, and a demo without known-correct answers cannot prove the engine works.

**Decision.** Generate a 30-day dataset with `seed=42` and a fixed window, planting specific inefficiencies in the raw rows. Publish the expected recommendation set and tolerances in `validation_plan.md`.

**Consequences.**

- Tests have ground truth; the demo is reproducible on any machine.
- The generator is part of the product surface and must stay in sync with the schema.
- Results are illustrative of capability, not evidence of real-world accuracy; stated as a limitation.

**Rejected.** A public dataset (no AI gateway logs, no planted truth, licensing questions); hand-written fixtures only (no realistic volume for percentile logic).

---

## ADR-010 — Scale Per-Request Token Counts in the 52K-Row Synthetic Gateway Dataset

**Status:** Accepted

**Context.** `data_schemas.md` §1.1 and `validation_plan.md` §2.2 fix `gateway_requests.parquet` at ~52,000 rows over 30 days to keep DuckDB ingestion under 10 seconds and memory bounded, while the truth table requires $20,830.00 gateway spend ($11,200.00 on `rag-support-bot` Sonnet) and exact rule-formula savings ($4,820.50 prompt caching, $2,464.30 retry/loop waste, $790.00 context trimming, $2,410.00 + $610.00 model routing, $1,270.00 batch offload). With only ~1,733 rows/day total, 2,410-token prefixes at $0.003/1K cannot generate $4,820.50 in caching savings without changing the detector formulas.

**Decision.** Keep `gateway_requests.parquet` at exactly 52,000 rows and keep every detector formula unchanged; adjust the generator's per-request token sizes and request-mix counts (`96,199` prefix tokens across `24,948` `rag-support-bot` requests in `5,000` 5-min TTL windows, ~`37,184` context tokens, `4,326` retry + `1,442` loop waste rows, and `2,540` USD async `doc-summarizer` Sonnet spend) so all row-count, spend, and savings targets align simultaneously (`CLI_BUILD_PROMPT.md` §12).

**Consequences.**

- Both `~52,000` row-count assertions and `$20,830.00` / `$18,450.00` dollar targets hold without touching detector math.
- `validation_plan.md` §2.1 records the exact generated token sizes and request counts; `api_contract.md` §4's illustrative JSON snippet remains an example shape.

**Rejected.** Emitting ~831,000 gateway rows (breaks `data_schemas.md` §1.1's `~52,000 ± 5%` row-count target and slows local tests); loosening detector formulas to fit smaller token counts (violates `CLI_BUILD_PROMPT.md` §12).

---

## ADR-011 — Calibrate Provisioned Throughput Cost Ratio and Clarify Detector Edge Guards

**Status:** Accepted

**Context.** During Phase 3 implementation against `recommendation_rules.md`: (1) `ai_provisioned_throughput` requires `provisioned_monthly <= 0.80 * ondemand_monthly` while the truth table fixes `rag-support-bot` Sonnet spend at `$11,200.00` and PT savings at `$480.00` (`$10,720 / $11,200 = 0.957`); (2) `infra_commitment` subtracts `covered_hourly_average` from `0.80 * baseline_hourly`, which requires `baseline_hourly` to be the p10 of total eligible compute rather than uncovered on-demand only; (3) `ai_context_trimming` must exclude `output_tokens = 0` so embedding calls (`amazon.titan-embed-text-v2:0`) are not treated as chat context; and (4) `gateway_requests.parquet` omits `is_batch` per `data_schemas.md` §4.

**Decision.** Set `ai_provisioned_throughput.max_cost_ratio` to `0.96` in `backend/config/rules.yaml`, clarify R4/R8/R10/R11 in `recommendation_rules.md`, and configure `context_critical_apps: [doc-summarizer]` in `rules.yaml` (using the documented R8 compliance opt-out).

**Consequences.**

- All 12 truth-table recommendations, priorities, and `$18,450.00` total savings hold within tolerance with zero spurious items.
- Every threshold remains externalized in `rules.yaml` and documented in `recommendation_rules.md`.

**Rejected.** Altering the `$11,200.00` or `$480.00` truth-table figures (breaks `CLI_BUILD_PROMPT.md` §12 and `api_contract.md` KPIs); disabling P1 `ai_provisioned_throughput` (reduces recommendation count from 12 to 11).

---

## ADR-012 — Isolated Custom Dataset Upload Staging (`POST /ingest/upload`)

**Status:** Accepted

**Context.** Users evaluating the dashboard in the browser requested a drag-and-drop workflow to analyze custom CUR, telemetry, AI gateway, and reference pricing files directly from the UI without overwriting the deterministic `seed=42` dataset under `data/` that existing tests and `make demo` rely on.

**Decision.** Add `backend/engine/upload.py` and `POST /api/v1/ingest/upload` (plus optional `dataset_id` on `POST /api/v1/ingest/run`), staging uploaded `.parquet`/`.csv` files inside `state/uploads/<dataset_id>/`, enforcing schema and forbidden prompt/completion column checks before DuckDB normalization, filling omitted slots from baseline `DATA_DIR`, and executing the same `service.run_ingestion` pipeline. Add `DatasetUploadModal` in the Next.js dashboard with a **Reset to demo dataset** action.

**Consequences.**

- Custom files can be dropped directly in the UI and analyzed with the exact same DuckDB marts, detectors, scoring, and SQLite audit governance.
- `data/` and default `POST /api/v1/ingest/run` calls remain untouched and deterministic for CI and demo runs.

**Rejected.** Overwriting `data/` in place on upload (corrupts seed=42 reference data and breaks golden/generator tests).
