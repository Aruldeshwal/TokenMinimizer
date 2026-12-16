# Repository Layout & Module Boundaries

The layout is part of the contract. A coding agent that invents new top-level directories, mixes layers, or puts business logic in the API layer has broken the design even if the tests pass.

## 1. Tree

```text
TokenMinimizer/
├── README.md
├── AGENTS.md                     # agent instructions (Codex/opencode)
├── CLAUDE.md                     # agent instructions (Claude Code) — see CLI_AGENT_ADAPTERS.md
├── Makefile
├── .gitignore
├── docs/                         # this documentation set
├── backend/
│   ├── main.py                   # app factory + uvicorn entry
│   ├── requirements.txt
│   ├── .env.example
│   ├── config/
│   │   ├── rules.yaml            # all detector thresholds
│   │   └── settings.py           # pydantic-settings, env parsing
│   ├── api/
│   │   ├── ingest.py             # POST /ingest/run, run lock
│   │   ├── summary.py            # GET /summary, GET /reconciliation
│   │   ├── recommendations.py    # list, get, decision, audit
│   │   └── reference.py          # GET /reference/models, /reference/rules
│   ├── db/
│   │   ├── base.py               # engine, SessionLocal, init_db()
│   │   └── models.py             # Recommendation, DecisionAudit, IngestionRun
│   ├── schemas/
│   │   ├── recommendation.py
│   │   ├── summary.py
│   │   └── decision.py
│   ├── engine/
│   │   ├── ingest.py             # parquet -> DuckDB marts
│   │   ├── attribution.py        # pricing, reconciliation, shadow spend
│   │   ├── scoring.py            # priority, confidence, KPI aggregation
│   │   ├── service.py            # orchestration, upsert, resolve
│   │   └── detectors/
│   │       ├── base.py           # DetectionContext, RecommendationCreate, registry
│   │       ├── infra_rightsizing.py
│   │       ├── infra_family_migration.py
│   │       ├── infra_schedule.py
│   │       ├── infra_commitment.py
│   │       ├── infra_consolidation.py
│   │       ├── ai_model_routing.py
│   │       ├── ai_prompt_caching.py
│   │       ├── ai_context_trimming.py
│   │       ├── ai_retry_loop_waste.py
│   │       ├── ai_batch_offload.py
│   │       └── ai_provisioned_throughput.py
│   ├── scripts/
│   │   ├── generate_mock_data.py # deterministic dataset
│   │   └── seed_decisions.py     # demo decisions via the API (idempotent)
│   └── tests/
│       ├── conftest.py
│       ├── fixtures/
│       ├── golden/
│       └── test_*.py
├── frontend/
│   ├── app/{layout.tsx,page.tsx,globals.css}
│   ├── components/               # KpiStrip, SpendChart, ..., TradeoffDrawer
│   ├── lib/{api.ts,format.ts,evidenceRows.ts}
│   ├── types/finops.ts
│   ├── next.config.mjs
│   ├── tailwind.config.ts
│   └── tsconfig.json
├── data/                         # generated, gitignored
└── state/                        # sqlite, gitignored
```

## 2. Layer Rules

```
api  ──►  engine/service  ──►  engine/{detectors, scoring, attribution, ingest}
                                 │
                                 ▼
                                db
```

| Rule | Reason |
|---|---|
| `api/*` may import `schemas`, `engine.service`, `db`, `config` | API is a thin transport layer |
| `api/*` must not contain business logic | Any rule, threshold, or aggregation in a router is a defect |
| `engine/service.py` is the only orchestrator | One place for run order, upsert, resolve |
| `engine/detectors/*` may import `base`, `config`, `engine.scoring` (pure helpers) | Detectors need types and the confidence formula |
| `engine/detectors/*` must not import `db`, `api`, or another detector | Prevents hidden coupling and ordering dependencies |
| `engine/ingest.py` must not import detectors | Ingestion produces marts; detection consumes them |
| `db/models.py` must not import `engine` | Persistence knows nothing about rules |
| `schemas/*` must not import `db.models` | API contracts are independent of ORM internals |
| `frontend` must not know rule thresholds | The API is the single source of numbers |

Import cycles are a build failure, not a style preference.

## 3. File Responsibilities

### `backend/main.py`

- `create_app()` returns the FastAPI instance.
- Mounts routers under `/api/v1`.
- Configures CORS from `settings.CORS_ORIGINS`.
- `startup` calls `init_db()` and verifies `DATA_DIR` exists (warn, do not crash).
- `app = create_app()` at module level so `uvicorn main:app` works from `backend/`.

### `backend/engine/ingest.py`

- `build_warehouse(con, data_dir, window) -> IngestResult`.
- Reads Parquet with `read_parquet`, never pandas.
- Creates/replaces all `stg_*` and `mart_*` objects in dependency order.
- Returns row counts, date range, and data-quality counters.
- No thresholds, no savings, no recommendations.

### `backend/engine/attribution.py`

- `price_requests(con) -> None` applies the model price book to gateway rows.
- `reconcile(con) -> ReconciliationSummary` computes drift, allocation, shadow spend, quality.
- `allocate_drift(con) -> None` writes `mart_attribution_daily`.
- All monetary math in `Decimal` or with explicit rounding at the end.

### `backend/engine/scoring.py`

- `compute_priority`, `compute_confidence`, `aggregate_kpis`, `resolve_basis`.
- No I/O. Fully unit-testable with plain numbers.

### `backend/engine/service.py`

- `run_ingestion(session, con, request) -> RunSummary`.
- Loads marts, builds `DetectionContext`, runs enabled detectors in registry order, resolves basis, scores, upserts, marks resolved, writes `ingestion_runs`.
- Single transaction for all recommendation writes.

### `backend/api/*`

- Parse and validate input, call `service`, map to response models.
- No SQL, no DuckDB, no thresholds.

### `backend/db/models.py`

- Three tables exactly as `data_schemas.md` §7.
- `Recommendation.previous_status` column for resolve/restore.
- No business methods beyond simple helpers.

### `backend/scripts/generate_mock_data.py`

- Deterministic, atomic writes, prints a summary.
- Must not import the API or the database.
- May import `engine.attribution` only for the price-book loader, not for reconciliation.

### `frontend/lib/api.ts`

- One function per endpoint, typed with `types/finops.ts`.
- Base URL from `NEXT_PUBLIC_API_BASE_URL`.
- Throws a typed `ApiError` with status and detail for the UI to render.

## 4. Naming

| Thing | Convention | Example |
|---|---|---|
| Rule ID | `<domain>_<action>` | `ai_prompt_caching` |
| Detector module | same as rule ID | `ai_prompt_caching.py` |
| Detector function | `detect` | `detect(con, ctx)` |
| Pydantic model | PascalCase, suffix by role | `RecommendationCreate`, `SummaryResponse` |
| ORM model | PascalCase, singular | `Recommendation`, `DecisionAudit` |
| DB table | snake_case, plural | `recommendations`, `decision_audit` |
| DuckDB mart | `mart_<entity>_<grain>` | `mart_resource_daily` |
| Test file | `test_<area>.py` | `test_detectors_ai.py` |
| Frontend component | PascalCase file and export | `TradeoffDrawer.tsx` |
| CSS/test id | kebab-case | `data-testid="drawer-accept"` |

## 5. `.gitignore`

```gitignore
# Python
.venv/
__pycache__/
*.pyc
.pytest_cache/
.ruff_cache/

# Node
node_modules/
.next/
out/
*.tsbuildinfo

# Secrets
.env
.env.local

# Generated
data/
state/
*.db
*.db-journal
*.parquet

# OS
.DS_Store
Thumbs.db
```

## 6. Makefile Targets

| Target | Does |
|---|---|
| `make install` | venv, pip install, npm install |
| `make data` | regenerate the deterministic dataset |
| `make api` | `uvicorn main:app --reload --port 8000` from `backend/` |
| `make web` | `npm run dev` from `frontend/` |
| `make test` | `pytest backend/tests -q` |
| `make lint` | `ruff check backend` + `tsc --noEmit` in frontend |
| `make demo` | data if missing → api + web → seed decisions → print URLs |
| `make reset` | delete `state/*.db` and `data/` (guarded by `CONFIRM=1`) |

`make demo` must be safe to run twice: it should not duplicate decisions or fail on an existing DB.

## 7. Configuration

All configuration is environment-driven with safe defaults for local use:

| Variable | Default | Used by |
|---|---|---|
| `DATA_DIR` | `./data` | ingest, generator |
| `DATABASE_URL` | `sqlite:///./state/finops.db` | db |
| `CORS_ORIGINS` | `http://localhost:3000` | main |
| `PROMPT_HASH_SALT` | `dev-salt-change-me` | generator, gateway fixtures |
| `RULES_CONFIG` | `./config/rules.yaml` | detectors |
| `WINDOW_DAYS` | `30` | ingest, scoring |
| `SEED` | `42` | generator |
| `NEXT_PUBLIC_API_BASE_URL` | `http://localhost:8000/api/v1` | frontend |

No configuration may be read from a file inside `data/` or from the request body, except the documented optional `window_days` and `rules` filters on `/ingest/run`.

## 8. What Not to Create

- `utils.py` catch-alls. Put a helper where it belongs (`scoring.py`, `format.ts`).
- A second ORM or a second analytical engine.
- An `alembic/` migration tree for a prototype with `init_db()`.
- `models/` at the repo root.
- A `services/` directory that duplicates `engine/`.
- Notebooks in the repo root; experiments belong in a gitignored `scratch/`.
- Extra documentation files beyond the approved set (`README.md` + `docs/`).
