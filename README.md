# TokenMinimizer — FinOps & AI Spend Optimization Engine

A prototype recommendation system that connects AWS cost (CUR 2.0), infrastructure telemetry (OTEL/Datadog), and AI gateway logs into one ranked, explainable, accept-or-reject list of cost optimizations.

> **Status:** prototype implemented and verified against [`docs/CLI_BUILD_PROMPT.md`](docs/CLI_BUILD_PROMPT.md) (Phases 0–6 complete).

## The Problem

Company XYZ's engineering and finance teams see three disconnected views: Finance sees the CUR bill, engineering sees utilization and latency telemetry, and AI usage lives in gateway logs. Nobody can answer *which specific change reduces cost without breaking performance or quality*. As Bedrock usage grows, AI workloads run on the most expensive model regardless of task complexity, repeated uncached prompts and retry loops go unnoticed, and cost per unit of business outcome cannot be measured.

## What It Does

1. **Ingests** CUR 2.0 line items, hourly telemetry, and per-attempt AI gateway logs into an in-process DuckDB warehouse.
2. **Attributes** infrastructure cost by `resource_id` and AI cost by pricing every gateway attempt from a versioned price book, then reconciling against CUR Bedrock actuals per model-day. Drift is published; Bedrock spend with no gateway traffic is surfaced as **shadow AI spend**.
3. **Evaluates** every resource and AI workload with eleven transparent rules — five infrastructure, six AI.
4. **Ranks** recommendations by `savings × confidence/100 × impact multiplier`, with a stated rationale and a numeric evidence payload for each.
5. **Governs** decisions: owners accept or reject with a note, producing an immutable audit row with a snapshot. The engine is advisory only and never mutates AWS.

### Rules

| Infrastructure | AI |
|---|---|
| `infra_rightsizing` — downsize on p95 with headroom ceilings | `ai_model_routing` — cheaper model for short structured tasks |
| `infra_family_migration` — x86 → Graviton when tagged compatible | `ai_prompt_caching` — repeated uncached prefixes |
| `infra_schedule` — stop non-prod outside working hours | `ai_context_trimming` — excess non-prefix context |
| `infra_commitment` — Savings Plan coverage from the p10 floor | `ai_retry_loop_waste` — retries and identical-prompt loops |
| `infra_consolidation` *(P1)* — merge under-utilized instances | `ai_batch_offload` *(P1)* — async traffic to batch pricing |
| | `ai_provisioned_throughput` *(P1)* — match capacity to load shape |

## Reference Result

On the deterministic 30-day demo dataset (`seed=42`):

| KPI | Value |
|---|---|
| Total monthly spend | $64,200.00 (infra $41,000 / AI $23,200) |
| Identified monthly savings | **$18,450.00** (28.7% of spend) |
| Accepted savings | $4,200.00 |
| AI waste rate | 31.4% ($7,284.80/mo) |
| Recommendations | 12 (9 pending, 2 accepted, 1 rejected) |
| Reconciliation drift | 4.96% (`ok`), shadow AI spend $1,220.00 |

## Tech Stack

| Layer | Technology |
|---|---|
| Analytical engine | DuckDB over Parquet |
| Backend API & scoring | Python 3.11+, FastAPI, SQLAlchemy, Pydantic |
| State store | SQLite (default) or PostgreSQL via `DATABASE_URL` |
| Frontend | Next.js (App Router), TypeScript, Tailwind CSS, Recharts |

## Quick Start

```bash
# backend
python -m venv backend/.venv && source backend/.venv/bin/activate   # Windows: backend\.venv\Scripts\Activate.ps1
pip install -r backend/requirements.txt
cd backend
python scripts/generate_mock_data.py
uvicorn main:app --reload --port 8000

# frontend (second terminal)
cd frontend
npm install
npm run dev
```

Open `http://localhost:3000` and click **Run analysis** (or run `make demo` for the one-command path).

## Repository Structure

```text
TokenMinimizer/
├── README.md
├── CLAUDE.md / AGENTS.md        # CLI agent instructions
├── Makefile
├── docs/                        # full documentation set
├── backend/                     # FastAPI, engine, detectors, generator, tests
├── frontend/                    # Next.js dashboard
├── data/                        # generated datasets (gitignored)
└── state/                       # SQLite database (gitignored)
```

Detailed target layout and module boundaries: [`docs/repo_layout.md`](docs/repo_layout.md).

## Documentation Map

### Start here

| Document | What it answers |
|---|---|
| [`docs/system_overview.md`](docs/system_overview.md) | Purpose, users, principles, rule coverage, success criteria |
| [`docs/system_architecture.md`](docs/system_architecture.md) | Four-layer pipeline, attribution, runtime sequence, scaling path |
| [`docs/one_page_solution.md`](docs/one_page_solution.md) | The one-page written deliverable |
| [`docs/demo_script.md`](docs/demo_script.md) | The five-minute recording script |

### Specifications (normative)

| Document | What it fixes |
|---|---|
| [`docs/data_schemas.md`](docs/data_schemas.md) | Columns, grains, pricing, reconciliation, persistence |
| [`docs/recommendation_rules.md`](docs/recommendation_rules.md) | Every detector's eligibility, formula, thresholds, evidence |
| [`docs/scoring_model.md`](docs/scoring_model.md) | Priority, confidence, KPI definitions, no-double-count rule |
| [`docs/api_contract.md`](docs/api_contract.md) | Endpoints, payloads, status codes, decision transitions |
| [`docs/ui_ux_specification.md`](docs/ui_ux_specification.md) | Layout, components, states, test IDs |
| [`docs/security_governance.md`](docs/security_governance.md) | Privacy, IAM, RBAC model, audit, threat summary |

### Build with a CLI agent

| Document | Purpose |
|---|---|
| [`docs/CLI_BUILD_PROMPT.md`](docs/CLI_BUILD_PROMPT.md) | The full, self-contained build prompt (paste this) |
| [`docs/CLI_PHASE_PROMPTS.md`](docs/CLI_PHASE_PROMPTS.md) | Per-phase prompts, recovery and review prompts |
| [`docs/CLI_AGENT_ADAPTERS.md`](docs/CLI_AGENT_ADAPTERS.md) | Config for Claude Code, Codex CLI, opencode, Cursor, generic |
| [`docs/repo_layout.md`](docs/repo_layout.md) | Directory tree, layer import rules, Makefile targets |
| [`docs/code_standards.md`](docs/code_standards.md) | Python, SQL, TypeScript, testing, documentation rules |
| [`docs/definition_of_done.md`](docs/definition_of_done.md) | Verifiable completion checklist |

### Engineering rationale

| Document | Purpose |
|---|---|
| [`docs/validation_plan.md`](docs/validation_plan.md) | Planted dataset, truth table, tolerances, invariants, sensitivity |
| [`docs/testing_strategy.md`](docs/testing_strategy.md) | Test pyramid, fixtures, test inventory |
| [`docs/architecture_decision_records.md`](docs/architecture_decision_records.md) | ADR-001 … ADR-009 |
| [`docs/architectural_trade_offs.md`](docs/architectural_trade_offs.md) | Fourteen trade-offs with costs and revisit triggers |
| [`docs/difficulties_mitigations.md`](docs/difficulties_mitigations.md) | Hard problems and how each was solved |
| [`docs/environment_setup.md`](docs/environment_setup.md) | Setup, env vars, Windows notes, troubleshooting |
| [`docs/git_workflow.md`](docs/git_workflow.md) | Branching, commits, pre-merge checklist |
| [`docs/observability_operations.md`](docs/observability_operations.md) | Logging, metrics, runbook, recovery |
| [`docs/roadmap.md`](docs/roadmap.md) | Prototype → real data → closed loop → scale |

### Reference and reflection

| Document | Purpose |
|---|---|
| [`docs/glossary.md`](docs/glossary.md) | Terms: CUR, Savings Plan, effective cost, drift, shadow AI, … |
| [`docs/interview_demo_prep.md`](docs/interview_demo_prep.md) | Pitch, anticipated questions, demo outline |
| [`docs/key_engineering_finops_learnings.md`](docs/key_engineering_finops_learnings.md) | What the build teaches about AI FinOps |
| [`docs/traceability_matrix.md`](docs/traceability_matrix.md) | Assignment requirement → spec → code → test → demo |
| [`docs/progress_tracker.md`](docs/progress_tracker.md) | Milestones, checkboxes, risks |

## Limitations (stated, not hidden)

- Demo data is synthetic and deterministic; thresholds would need a tuning period on real data. In ±20% threshold sensitivity sweeps (`backend/tests/golden/sensitivity.json`), the three most sensitive parameters are `infra_commitment.target_coverage` (±6.72% total savings), `infra_family_migration.max_p95_cpu` (-4.12% at 0.8×), and `ai_model_routing.max_output_tokens` (-3.65% at 0.8×).
- Confidence is a calibrated heuristic, not a statistical guarantee, until backtested against realized savings.
- Caching detection covers exact repeated prefixes only; semantic caching is deferred.
- Advisory only: accepting a recommendation records approval; it does not change infrastructure.
- Single-user local by design; the RBAC model is documented for production.
- Reconciliation turns CUR-vs-gateway differences into visible drift; it cannot attribute spend that never passed through the gateway.
