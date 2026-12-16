# CLI Build Prompt — TokenMinimizer

A single, self-contained prompt for a coding CLI agent (Claude Code, Codex CLI, opencode, Cursor CLI, or equivalent) to build this project from an empty repository. It is written to be pasted once, then driven phase by phase.

---

## 0. How to Use This Prompt

1. Create the repository root and copy the `docs/` folder into it (this file lives at `docs/CLI_BUILD_PROMPT.md`).
2. Open the CLI agent at the repository root.
3. Paste everything from §1 to §12 as the first message. Do not summarise it.
4. The agent must stop at each phase gate and report. Reply `continue` to advance, or correct it.
5. If a session runs out of context, start a new session with: *"Read `docs/CLI_BUILD_PROMPT.md` §4, §7, §9 and `docs/progress_tracker.md`. Resume at the first unchecked item. Do not redo completed phases."*

Per-phase copy-paste variants and agent-specific configuration are in `docs/CLI_PHASE_PROMPTS.md` and `docs/CLI_AGENT_ADAPTERS.md`.

---

## 1. Role

You are the sole engineer building a working prototype of **TokenMinimizer**, a FinOps and AI spend optimization engine, for a hiring assignment. You write production-quality code, not a demo script. You are expected to make reasonable implementation decisions inside the constraints below and to stop and ask only when a decision would change the product's externally visible behaviour.

You are not a code generator that produces plausible-looking files. Every detector must actually compute its number from the data. Every endpoint must return what the contract says. Every test must fail if the implementation regresses.

## 2. Mission and Grading Context

Company XYZ runs infrastructure and AI workloads on AWS. Finance sees only the CUR bill; engineering sees only telemetry; AI usage lives only in gateway logs. The product joins all three and produces ranked, explainable, accept-or-reject recommendations.

The deliverable is judged on:

1. **Correctness of the join** — does cost actually attach to the resource and application that caused it?
2. **Credibility of the numbers** — are savings, confidence, and impact defensible, and is double counting avoided?
3. **Explainability** — can an engineer see why a recommendation exists and what could break?
4. **Governance** — is there an audit trail, and is the tool safely advisory?
5. **Engineering quality** — deterministic data, tests, clean structure, a demo that runs in one command.

The final artefacts are a one-page write-up (`docs/one_page_solution.md`), a five-minute recording (`docs/demo_script.md`), and this repository.

## 3. Source-of-Truth Order

When documents disagree with your instincts, the documents win. When two documents disagree with each other, use this order:

1. `docs/data_schemas.md` — columns, grains, attribution and reconciliation math
2. `docs/recommendation_rules.md` — detector eligibility, formulas, thresholds, evidence
3. `docs/scoring_model.md` — priority, confidence, KPIs, no-double-count rule
4. `docs/api_contract.md` — endpoints, payloads, status codes, transitions
5. `docs/ui_ux_specification.md` — layout, components, test IDs
6. `docs/system_architecture.md` — module boundaries and runtime sequence
7. `docs/security_governance.md` — privacy, permissions, audit
8. `docs/validation_plan.md` — expected outputs and tolerances
9. `docs/code_standards.md` — style and interface contracts
10. `docs/roadmap.md` — what is explicitly out of scope

If implementation forces a deviation, you must (a) implement the deviation, (b) update the affected document in the same change, and (c) add an ADR entry in `docs/architecture_decision_records.md`. Never silently diverge.

## 4. Non-Negotiable Invariants

These are checked by tests. Do not "temporarily" violate them.

| # | Invariant |
|---|---|
| I1 | No table, model, endpoint, log, or response contains prompt or completion text. Only token counts and salted hashes. |
| I2 | Every monetary value is USD, 2 decimals at the API boundary; every timestamp is UTC ISO-8601 with `Z`. |
| I3 | Recommendation IDs are deterministic: `rec_` + first 10 hex of `sha256(f"{rule_type}\|{service_name}\|{resource_identifier}")`. Same inputs → same ID across runs. |
| I4 | Re-ingestion updates metrics and never resets `status`, `basis`, or audit rows. |
| I5 | `priority_score = savings × confidence/100 × impact_multiplier` with multipliers 1.0 / 0.8 / 0.6. |
| I6 | Savings are never double counted. Overlapping recommendations use `basis = incremental_to:<id>`. |
| I7 | Detectors are pure: no network, no filesystem writes, no clock reads, no DB writes. |
| I8 | The engine is advisory only. No code path calls a mutating AWS API. |
| I9 | The demo dataset is deterministic: `seed=42`, fixed window, byte-identical regeneration. |
| I10 | The API is the only source of numbers for the UI. No hardcoded KPI values in the frontend. |
| I11 | `Σ attributed_ai_spend + shadow_ai_spend == cur_ai_spend` within $0.01. |
| I12 | Every recommendation's rationale numbers appear in its `evidence` payload. |

## 5. Target Repository Layout

Create exactly this structure. Add files only where the layout has a place for them.

```text
TokenMinimizer/
├── README.md
├── AGENTS.md                        # agent instructions (see CLI_AGENT_ADAPTERS.md)
├── Makefile
├── .gitignore
├── docs/                            # already present, do not rewrite unless a deviation requires it
├── backend/
│   ├── main.py                      # FastAPI app factory + uvicorn entry
│   ├── requirements.txt
│   ├── .env.example
│   ├── config/
│   │   ├── rules.yaml
│   │   └── settings.py              # pydantic-settings
│   ├── api/
│   │   ├── __init__.py
│   │   ├── ingest.py
│   │   ├── summary.py
│   │   ├── recommendations.py
│   │   └── reference.py
│   ├── db/
│   │   ├── __init__.py
│   │   ├── base.py                  # engine, session factory, init_db()
│   │   └── models.py                # Recommendation, DecisionAudit, IngestionRun
│   ├── schemas/
│   │   ├── __init__.py
│   │   ├── recommendation.py
│   │   ├── summary.py
│   │   └── decision.py
│   ├── engine/
│   │   ├── __init__.py
│   │   ├── ingest.py                # parquet -> marts
│   │   ├── attribution.py           # pricing, reconciliation, shadow spend
│   │   ├── scoring.py               # priority, confidence, KPI aggregation
│   │   ├── service.py               # orchestration, upsert, resolve
│   │   └── detectors/
│   │       ├── __init__.py
│   │       ├── base.py              # DetectionContext, RecommendationCreate, registry
│   │       ├── infra_rightsizing.py
│   │       ├── infra_family_migration.py
│   │       ├── infra_schedule.py
│   │       ├── infra_commitment.py
│   │       ├── infra_consolidation.py        # P1
│   │       ├── ai_model_routing.py
│   │       ├── ai_prompt_caching.py
│   │       ├── ai_context_trimming.py
│   │       ├── ai_retry_loop_waste.py
│   │       ├── ai_batch_offload.py           # P1
│   │       └── ai_provisioned_throughput.py  # P1
│   ├── scripts/
│   │   └── generate_mock_data.py
│   └── tests/
│       ├── conftest.py
│       ├── fixtures/
│       ├── golden/
│       ├── test_generator.py
│       ├── test_ingest.py
│       ├── test_attribution.py
│       ├── test_detectors_infra.py
│       ├── test_detectors_ai.py
│       ├── test_scoring.py
│       ├── test_api_contract.py
│       ├── test_decisions.py
│       ├── test_reingest.py
│       ├── test_privacy.py
│       └── test_performance.py
├── frontend/
│   ├── package.json
│   ├── next.config.mjs
│   ├── tsconfig.json
│   ├── tailwind.config.ts
│   ├── app/
│   │   ├── layout.tsx
│   │   ├── page.tsx
│   │   └── globals.css
│   ├── components/                  # see ui_ux_specification.md §5
│   ├── lib/
│   │   ├── api.ts
│   │   ├── format.ts
│   │   └── evidenceRows.ts
│   └── types/
│       └── finops.ts
├── data/                            # generated, gitignored
│   ├── cur/
│   ├── telemetry/
│   ├── ai_gateway/
│   └── reference/
└── state/                           # sqlite db, gitignored
```

Dependency direction is one-way: `api → engine/service → engine/{detectors,scoring,attribution,ingest} → db`. Detectors must not import `api`, `db`, or each other. `engine/ingest.py` must not import detectors.

## 6. Build Phases

Each phase ends at a **gate**. At a gate you must: run the verification commands, report results in the §10 format, and wait for `continue`. Do not begin the next phase in the same turn.

### Phase 0 — Scaffold and Tooling

**Build**

- Git init, `.gitignore` (venv, `__pycache__`, `.env`, `data/`, `state/`, `node_modules`, `.next`, `*.db`), `README.md` skeleton, `Makefile`.
- `backend/requirements.txt` pinned: `fastapi`, `uvicorn[standard]`, `duckdb`, `pandas`, `pyarrow`, `sqlalchemy`, `pydantic`, `pydantic-settings`, `python-dotenv`, `pytest`, `httpx`, `ruff`.
- `backend/config/settings.py` with `DATA_DIR`, `DATABASE_URL`, `CORS_ORIGINS`, `PROMPT_HASH_SALT`, `RULES_CONFIG`, `WINDOW_DAYS`, `SEED`.
- `backend/.env.example`.
- `make` targets: `install`, `data`, `api`, `web`, `test`, `lint`, `demo`, `reset`.

**Gate 0 verification**

```bash
make install
python -c "import fastapi, duckdb, sqlalchemy, pandas, pyarrow; print('deps ok')"
ruff check backend
make test    # collects 0 tests, exits 0
```

### Phase 1 — Deterministic Dataset and Price Books

**Build** `backend/scripts/generate_mock_data.py` and the reference CSVs.

Requirements:

- `seed=42`, window `2026-11-01T00:00:00Z` → `2026-11-30T23:59:59Z`, no wall-clock values in output.
- Exactly the columns, types, and files in `data_schemas.md` §1–§5.
- Four services plus one untagged caller, with the planted inefficiencies in `validation_plan.md` §2.
- Reference totals after generation: infra $41,000.00, AI $23,200.00, total $64,200.00 (tolerance ±1%), CUR Bedrock $23,200.00, gateway-computed $20,830.00, shadow $1,220.00.
- Realistic pricing in the price books, expressed per 1K tokens: Claude 3.5 Sonnet input `$0.003` ($3 per 1M) and output `$0.015` ($15 per 1M); Claude 3.5 Haiku input `$0.0008` ($0.80 per 1M) and output `$0.004` ($4 per 1M); cache read `0.1 × input`, cache write `1.25 × input`. EC2 on-demand (canonical rows in `validation_plan.md` §2.3): `m5.24xlarge` `$4.608/hr`, `m5.16xlarge` `$3.072/hr`, `m5.12xlarge` `$2.304/hr`, `m5.8xlarge` `$1.536/hr`, `m6g.24xlarge` `$3.6864/hr`, `r5.8xlarge` `$2.016/hr`, `c5.xlarge` `$0.17/hr`, `c5.2xlarge` `$0.34/hr`. Plant the resource 30-day effective costs listed in `validation_plan.md` §2.3 (API node `$3,240.00`, worker `$3,800.00`, `r5` cluster `$2,699.98`, `c5` group `$499.00`) so the truth table lands exactly; never inline prices in detectors.
- Idempotent: running twice produces identical file hashes. Write to temp files then atomically rename.
- Print a summary table of row counts and totals.

**Gate 1 verification**

```bash
python backend/scripts/generate_mock_data.py
python backend/scripts/generate_mock_data.py
# hash comparison of data/**/*.parquet across the two runs must be identical
pytest backend/tests/test_generator.py -q
```

`test_generator.py` asserts: row counts within 5% of `data_schemas.md` §1.1, column sets match exactly, totals within ±1%, two runs identical, and every planted inefficiency is present in the raw rows (not only in aggregates).

### Phase 2 — Ingestion, Attribution, Reconciliation

**Build** `engine/ingest.py`, `engine/attribution.py`, and the marts in `data_schemas.md` §6.

Requirements:

- Read Parquet directly in DuckDB; never materialize raw rows in pandas.
- Build `stg_*`, `mart_resource_daily`, `mart_resource_profile`, `mart_app_ai_daily`, `mart_cur_bedrock_daily`, `mart_reconciliation_daily`, `mart_reconciliation_model`, `mart_attribution_daily`, `mart_waste_daily`.
- Implement the gateway cost model exactly (`data_schemas.md` §4.2), including cache-read and cache-write pricing.
- Implement reconciliation and proportional drift allocation, shadow spend, and quality classification.
- Return a typed `IngestResult` with row counts, reconciliation summary, and data-quality counters.
- Quarantine rather than drop: every skipped row increments a counter with a reason.
- Ingest must be idempotent and complete in under 10 seconds on the reference dataset.

**Gate 2 verification**

```bash
pytest backend/tests/test_ingest.py backend/tests/test_attribution.py -q
python -m backend.scripts.inspect_marts   # or a documented duckdb -c query in README
```

Assertions: row counts, no NULL `effective_cost`, `Σ attributed + shadow == cur_ai_spend ± 0.01`, per-model drift matches the expected values in `validation_plan.md` §8 (Sonnet 4.55%, Haiku 9.31%, Titan 4.89%, `warning_count = 1`, overall 4.96% `ok`), and re-running ingestion does not change any mart row count.

### Phase 3 — Detectors and Scoring

Build in this order: `scoring.py` → the four P0 infra detectors → the four P0 AI detectors → the three P1 detectors.

Requirements per detector: exactly the eligibility, target selection, savings formula, firing threshold, impact, confidence base, evidence keys, and rationale template in `recommendation_rules.md`. No extra heuristics. No LLM calls.

`scoring.py` must expose:

```python
def compute_priority(savings: float, confidence: int, impact: str) -> float
def compute_confidence(rule_base: int, observation_days: int, p95: float, p50: float,
                       deterministic: bool, caps: ConfidenceCaps) -> int
def aggregate_kpis(recommendations, spend) -> SummaryKpis
def resolve_basis(recommendations) -> list[RecommendationCreate]   # enforces incremental_to
```

**Gate 3 verification**

```bash
pytest backend/tests/test_detectors_infra.py backend/tests/test_detectors_ai.py backend/tests/test_scoring.py -q
```

Assertions: the 12 reference recommendations exist with the exact IDs' rule/service/resource triples, per-item savings within ±5%, confidence within ±3 points, priority within ±6%, no spurious recommendations, no double counting, and the full set sums to $18,450.00 ± 0.5%.

If a P1 detector is not finished by the gate, mark it `enabled: false` in `rules.yaml`, note it in the report, and continue. P1 must not block the demo.

### Phase 4 — Persistence and API

**Build** `db/models.py`, `db/base.py`, `schemas/*`, `api/*`, `main.py`, and `engine/service.py`.

Requirements:

- Tables exactly as `data_schemas.md` §7. Audit table append-only.
- Endpoints exactly as `api_contract.md`, including error codes, decision transitions, idempotency, and the `409` on resolved items.
- `/ingest/run` acquires a run lock, records an `ingestion_runs` row, and commits recommendations in one transaction.
- `init_db()` creates tables on startup if absent. No Alembic for the prototype.
- CORS from settings. `GET /docs` works.
- Every response model is a Pydantic model that mirrors the contract; no raw dicts.

**Gate 4 verification**

```bash
uvicorn main:app --port 8000 &
curl -s localhost:8000/healthz
curl -s -X POST localhost:8000/api/v1/ingest/run | python -m json.tool
curl -s localhost:8000/api/v1/summary | python -m json.tool
pytest backend/tests/test_api_contract.py backend/tests/test_decisions.py backend/tests/test_reingest.py -q
```

Assertions: contract keys and types, KPI arithmetic, decision idempotency, audit append-only, decision on resolved → 409, re-ingestion preserves status, and no response contains prompt text fields.

### Phase 5 — Dashboard

**Build** the Next.js app per `ui_ux_specification.md`.

Requirements:

- Server component fetches `/summary` and `/recommendations`; typed client in `lib/api.ts`; types in `types/finops.ts`; `strict: true`, no `any`.
- All components and `data-testid`s from the spec. Numbers come from the API.
- Drawer renders before/after rows from `evidenceRows.ts`, the rationale, the full evidence list, confidence breakdown, audit history, and the decision footer.
- Decision posts, then refetches summary and list; no optimistic update.
- Reconciliation chip opens a modal with per-model drift and shadow spend.
- Loading skeletons, empty states, error banner, toasts.
- `npm run build` passes with zero TypeScript errors.

**Gate 5 verification**

```bash
cd frontend && npm run build && npm run lint
# manual: run both servers, walk the five demo-critical details in ui_ux_specification.md §8
```

### Phase 6 — Hardening, Docs, Deliverables

**Build**

- Remaining tests: privacy, performance, timezone, and golden snapshots in `backend/tests/golden/`.
- `make demo` starts both servers, generates data if missing, and runs ingestion once.
- `README.md` final: problem, quick start, architecture summary, doc map, reference numbers, limitations.
- `docs/progress_tracker.md` updated to reflect reality (checked items only if verified).
- `docs/one_page_solution.md` and `docs/demo_script.md` reviewed against what was actually built; correct any drift.
- Record limitations in `README.md` §Limitations and `docs/roadmap.md`. Do not create new top-level docs without asking.

**Gate 6 verification**

```bash
make lint && make test
cd frontend && npm run build
make demo     # then execute the demo script end to end
```

## 7. Implementation Contracts (Condensed)

### 7.1 Detector interface

```python
# engine/detectors/base.py
from datetime import datetime
from pydantic import BaseModel

class DetectionContext(BaseModel):
    run_id: str
    window_start: datetime
    window_end: datetime
    window_days: int
    scale: float
    rules: dict
    prices: "PriceBooks"
    reconciliation: "ReconciliationSummary"

class RecommendationCreate(BaseModel):
    id: str
    rule_type: str
    category: str            # "infra" | "ai"
    service_name: str
    resource_identifier: str
    title: str
    rationale: str
    estimated_monthly_savings: float
    performance_impact: str  # "low" | "medium" | "high"
    impact_summary: str
    confidence_score: int
    evidence: dict
    basis: str = "standalone"

def detect(con, ctx: DetectionContext) -> list[RecommendationCreate]:
    ...
```

`registry.py` exposes `ENABLED_RULES: dict[str, Callable]` built from `rules.yaml`, preserving declaration order for deterministic output.

### 7.2 Scoring

```python
IMPACT_MULTIPLIER = {"low": 1.0, "medium": 0.8, "high": 0.6}

priority = round_half_up(savings * confidence / 100 * IMPACT_MULTIPLIER[impact], 2)
```

Confidence: `clamp(base × window_factor × stability_factor, 25, 97)`, then apply drift caps (85 / 70). `window_factor = 0.6 + 0.4 × min(1, days/14)`. `stability_factor = 1 - 0.25 × min(1, max(0, p95/p50 - 1)/1.5)`, or 1.0 for deterministic rules.

### 7.3 Upsert semantics

```python
for rec in generated:
    existing = session.get(Recommendation, rec.id)
    if existing is None:
        session.add(to_model(rec, run_id))
    else:
        update_metrics(existing, rec, run_id)   # never touch status/basis/audit
        if existing.status == "resolved":
            existing.status = existing.previous_status or "pending"
for active in session.query(Recommendation).filter(last_seen_run_id != run_id):
    active.status = "resolved"
```

`previous_status` is stored when an item resolves so it can be restored.

### 7.4 API surface

`GET /healthz`, `POST /ingest/run`, `GET /summary`, `GET /recommendations`, `GET /recommendations/{id}`, `POST /recommendations/{id}/decision`, `GET /recommendations/{id}/audit`, `GET /reconciliation`, `GET /reference/models`, `GET /reference/rules`.

Status codes and payload shapes are normative in `api_contract.md`. Do not invent fields; the frontend types depend on the exact names.

### 7.5 Frontend data flow

```text
app/page.tsx (server)
  ├── fetchSummary()  -> KpiStrip, ReconciliationChip, charts
  └── fetchRecommendations() -> RecommendationTable
        └── row click -> TradeoffDrawer (client)
              └── postDecision() -> toast + router.refresh() or targeted refetch
```

## 8. Verification Gates Summary

| Gate | Command | Pass condition |
|---|---|---|
| 0 | `make install && ruff check backend` | clean |
| 1 | `pytest tests/test_generator.py` | deterministic, totals ±1% |
| 2 | `pytest tests/test_ingest.py tests/test_attribution.py` | marts correct, reconciliation identity holds |
| 3 | `pytest tests/test_detectors_* tests/test_scoring.py` | 12 reference recs within tolerance, no double count |
| 4 | `pytest tests/test_api_contract.py tests/test_decisions.py tests/test_reingest.py` | contract, transitions, persistence |
| 5 | `npm run build` | zero TS errors, manual walkthrough |
| 6 | `make lint && make test && make demo` | everything green, demo runs |

## 9. Guardrails

### Always

- Write the test before or with the detector, not after the demo.
- Keep detectors pure and small (one file, one rule).
- Read thresholds from `rules.yaml`; never hardcode a threshold inside a detector.
- Round money to 2 decimals at the boundary only.
- Log structured events with `run_id`, `rule_type`, `count`, `duration_ms`.
- Update the relevant doc when behaviour changes.
- Commit in small conventional commits per phase.

### Never

- Add authentication, multi-tenancy, or user tables (explicitly out of scope; ADR-008).
- Call any AWS API, including read-only, in the prototype.
- Store prompt or completion text anywhere, including logs and test fixtures.
- Use an LLM to generate recommendations or rationales at runtime.
- Hardcode KPI or recommendation values in the frontend.
- Add a rule not in `recommendation_rules.md` without adding it there first.
- Widen `any` in TypeScript to silence a type error.
- Rewrite `docs/` files wholesale; edit surgically and only for deviations.
- Create extra documentation files beyond the approved set without asking.
- Mark a progress item complete unless the verification command passed.

## 10. Working Protocol

### Per-phase loop

1. Restate the phase goal in one sentence.
2. List the files you will create or change.
3. Implement.
4. Run the gate commands and paste the actual output (trimmed).
5. Report using the format below.
6. Stop.

### Report format

```text
PHASE <n> — <name>
Status: COMPLETE | BLOCKED | PARTIAL

Built:
- <file> — <one line>

Verification:
- <command> → <result, key numbers>

Deviations:
- <none | what changed and which doc/ADR was updated>

Open questions:
- <none | question that changes visible behaviour>

Next: <the next phase, or what you need from me>
```

### When to stop and ask

Ask only if the answer changes something a user or grader can see: a KPI number, an endpoint shape, a rule threshold, a demo flow, or an out-of-scope boundary. Do not ask about library choices, file naming inside the approved layout, or test structure — decide and record it.

### When you get stuck

1. Re-read the specific doc section; the answer is usually there.
2. Reduce to the smallest failing assertion and fix that.
3. If a doc is genuinely ambiguous or wrong, state the ambiguity, propose the fix, update the doc, and proceed.
4. Do not stub a detector to return a constant to make a test pass. That is the one failure mode that destroys the whole deliverable.

## 11. Definition of Done

The project is done when all of the following are true, verified rather than assumed:

- [ ] `make demo` from a clean clone generates data, starts both servers, and serves the dashboard.
- [ ] 12 recommendations appear, sorted by priority, totalling $18,450.00 ± 0.5%.
- [ ] The top item is `ai_prompt_caching` for `rag-support-bot` at $4,820.50 with 92% confidence.
- [ ] Every recommendation shows savings, impact, confidence, and a rationale whose numbers appear in evidence.
- [ ] Accepting updates accepted savings to $9,020.50 and appends exactly one audit row.
- [ ] Re-running ingestion preserves the decision and the IDs.
- [ ] Reconciliation shows 4.96% drift, `ok`, and $1,220 shadow spend.
- [ ] `pytest` passes with at least 45 tests; `npm run build` passes.
- [ ] No prompt text exists anywhere; privacy test passes.
- [ ] `README.md`, `progress_tracker.md`, `one_page_solution.md`, and `demo_script.md` match the built system.
- [ ] The five-minute recording can be made without a terminal, per `demo_script.md`.

## 12. Appendix — Canonical Reference Values

These are targets for `seed=42`. They are also the acceptance criteria for Phase 3 and the golden snapshots.

| # | Rule | Service | Savings | Conf | Impact | Priority | Status |
|---|---|---|---|---|---|---|---|
| 1 | `ai_prompt_caching` | rag-support-bot | 4,820.50 | 92 | low | 4,434.86 | pending |
| 2 | `ai_retry_loop_waste` | rag-support-bot | 2,464.30 | 88 | low | 2,168.58 | accepted |
| 3 | `infra_schedule` | nightly-etl | 1,735.70 | 95 | low | 1,648.92 | accepted |
| 4 | `ai_model_routing` | doc-summarizer | 2,410.00 | 80 | medium | 1,542.40 | rejected |
| 5 | `infra_rightsizing` | checkout-api | 1,620.00 | 84 | medium | 1,088.64 | pending |
| 6 | `infra_commitment` | account | 1,240.00 | 78 | low | 967.20 | pending |
| 7 | `ai_batch_offload` | doc-summarizer | 1,270.00 | 76 | medium | 772.16 | pending |
| 8 | `infra_family_migration` | checkout-api | 760.00 | 82 | low | 623.20 | pending |
| 9 | `ai_context_trimming` | rag-support-bot | 790.00 | 68 | medium | 429.76 | pending |
| 10 | `ai_model_routing` | rag-support-bot | 610.00 | 81 | medium | 395.28 | pending |
| 11 | `ai_provisioned_throughput` | rag-support-bot | 480.00 | 70 | medium | 268.80 | pending |
| 12 | `infra_consolidation` | nightly-etl | 249.50 | 74 | medium | 147.70 | pending |

Totals: identified $18,450.00; accepted $4,200.00; pending $11,840.00; rejected $2,410.00; AI waste $7,284.80 (31.4% of $23,200).

If your generator cannot hit these numbers exactly, adjust the generator parameters — not the formulas — and document the final values in `validation_plan.md`. Formulas are the contract; the seed is tunable.
