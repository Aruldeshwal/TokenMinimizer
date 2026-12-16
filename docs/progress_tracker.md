# Project Progress Tracker

Status legend: `[x]` verified with the stated command · `[~]` in progress · `[ ]` not started. Never check an item without running its verification.

Last updated: 2026-12-16.

## Milestone 0 — Documentation & Specification

**Exit criteria:** every document is internally consistent, links resolve, and the reference numbers agree across `validation_plan.md`, `api_contract.md`, `scoring_model.md`, and the CLI prompt.

- [x] System overview, architecture, and module boundaries defined
- [x] CUR 2.0 / telemetry / gateway schemas fixed with units and privacy rules
- [x] Attribution model chosen (gateway-authoritative + CUR reconciliation) and documented in ADR-005
- [x] Eleven-rule catalog with formulas, thresholds, evidence, and confidence bases
- [x] Scoring, confidence calibration, KPI definitions, no-double-count rule
- [x] API contract with status codes, transitions, and idempotency
- [x] UI specification with components, states, test IDs, and demo-critical details
- [x] Validation plan with planted dataset, truth table, tolerances, invariants, sensitivity
- [x] Security, governance, threat model, and production IAM policy
- [x] Testing strategy, repository layout, observability runbook
- [x] CLI build prompt, phase prompts, and agent adapters
- [x] One-page solution write-up and five-minute demo script
- [x] Reference numbers reconciled across all documents ($18,450 / $4,200 / 31.4% / 4.96%)
- [x] Link check across `docs/` (33 markdown files, all relative links resolve; no encoding corruption)
- [ ] One-page document exported and verified at exactly one page

## Milestone 1 — Deterministic Dataset

**Exit criteria:** `pytest backend/tests/test_generator.py` green; two runs byte-identical; totals within ±1%.

- [x] `generate_mock_data.py` with `seed=42` and fixed window
- [x] CUR export with the documented 26 columns (`data_schemas.md` §2.1) and line item mix
- [x] Hourly telemetry for every resource, including the spiky and idle fixtures
- [x] Gateway logs with prefix hashes, retries, loops, async share, cache gaps
- [x] Price books: model, instance, routing matrix, commitment terms
- [x] Planted inefficiencies present in raw rows (verified by assertion, not by aggregate)
- [x] Reference totals: infra $41,000 / AI $23,200 / total $64,200
- [x] Reconciliation plants: 4.96% drift, $1,220 shadow spend
- [x] Atomic writes and byte-identical regeneration

## Milestone 2 — Ingestion, Attribution, Reconciliation

**Exit criteria:** `pytest tests/test_ingest.py tests/test_attribution.py` green; INV-1 holds; ingestion under 10 s.

- [x] DuckDB connection manager and mart build order
- [x] `stg_cur`, `stg_telemetry`, `stg_ai_requests`
- [x] `mart_resource_daily`, `mart_resource_profile`
- [x] `mart_app_ai_daily`, `mart_cur_bedrock_daily`
- [x] Gateway cost model with cache-read and cache-write pricing
- [x] `mart_reconciliation_daily` with proportional drift allocation
- [x] `mart_attribution_daily` and shadow spend isolation
- [x] `mart_waste_daily`
- [x] Quarantine counters and `data_quality` block
- [x] Idempotent rebuild

## Milestone 3 — Detectors and Scoring

**Exit criteria:** `pytest tests/test_detectors_*.py tests/test_scoring.py` green; 12 reference recommendations within tolerance; INV-6, INV-9, INV-10 hold.

- [ ] `scoring.py`: priority, confidence, KPI aggregation, basis resolution
- [ ] `infra_rightsizing`
- [ ] `infra_family_migration`
- [ ] `infra_schedule`
- [ ] `infra_commitment`
- [ ] `ai_prompt_caching`
- [ ] `ai_model_routing`
- [ ] `ai_context_trimming`
- [ ] `ai_retry_loop_waste`
- [ ] Negative controls for all eight P0 rules
- [ ] P1: `infra_consolidation`
- [ ] P1: `ai_batch_offload`
- [ ] P1: `ai_provisioned_throughput`
- [ ] Golden snapshot for the reference run
- [ ] Sensitivity sweep recorded

## Milestone 4 — Persistence and API

**Exit criteria:** `pytest tests/test_api_contract.py tests/test_decisions.py tests/test_reingest.py` green; `/docs` loads.

- [ ] SQLAlchemy models (`recommendations`, `decision_audit`, `ingestion_runs`)
- [ ] `init_db()` on startup
- [ ] `GET /healthz`
- [ ] `POST /ingest/run` with run lock and run record
- [ ] `GET /summary` with KPI and reconciliation blocks
- [ ] `GET /recommendations` with filters and sorting
- [ ] `GET /recommendations/{id}` with audit
- [ ] `POST /recommendations/{id}/decision` with transitions and idempotency
- [ ] `GET /recommendations/{id}/audit`
- [ ] `GET /reconciliation`
- [ ] `GET /reference/models`, `GET /reference/rules`
- [ ] Upsert preserves status and IDs
- [ ] Resolved/reopened lifecycle
- [ ] Error shapes and status codes

## Milestone 5 — Dashboard

**Exit criteria:** `npm run build` green; five demo-critical details verified manually.

- [ ] KPI strip driven by `/summary`
- [ ] Spend vs projected chart
- [ ] Savings by rule chart
- [ ] Filter bar with URL state
- [ ] Ranked table with badges and confidence bars
- [ ] Trade-off drawer with before/after, rationale, evidence, confidence breakdown
- [ ] Decision footer with note, accept, reject, error handling
- [ ] Audit history in drawer
- [ ] Reconciliation chip and modal
- [ ] Loading, empty, error states, toasts
- [ ] Accessibility: focus trap, keyboard shortcuts, contrast
- [ ] `data-testid` coverage per spec

## Milestone 6 — Hardening and Deliverables

**Exit criteria:** `definition_of_done.md` fully checked.

- [ ] Privacy, performance, timezone, golden tests
- [ ] `make demo` idempotent and one-command
- [ ] `seed_decisions.py` idempotent
- [ ] README quick start verified on a clean environment
- [ ] One-page document exported
- [ ] Recording captured and reviewed against the script
- [ ] Progress tracker and docs reconciled with the built system

## Risks Being Watched

| Risk | Status | Mitigation |
|---|---|---|
| Reference numbers drift as the generator is tuned | Open | Truth table is the contract; tune the generator, not the formulas |
| P1 detectors delay the demo | Controlled | `enabled: false` in `rules.yaml`; P0 set is the demo |
| Windows path/venv friction for the grader | Open | `make` targets plus documented PowerShell equivalents |
| Frontend polish consuming the time budget | Open | Build the table and drawer first; charts last |
| Reconciliation accounting confusion | Resolved in docs | INV-1 and the truth table pin the arithmetic |

## Decision Log (short form)

| Date | Decision | Where |
|---|---|---|
| 2026-12-16 | Gateway-authoritative attribution + CUR reconciliation | ADR-005 |
| 2026-12-16 | Advisory-only acceptance, no AWS mutation | ADR-006 |
| 2026-12-16 | SQLite default, PostgreSQL-compatible | ADR-007 |
| 2026-12-16 | Single-user local, no auth | ADR-008 |
| 2026-12-16 | Deterministic synthetic data with planted truth | ADR-009 |
| 2026-12-16 | 8 P0 rules, 3 P1 rules | `recommendation_rules.md` |
