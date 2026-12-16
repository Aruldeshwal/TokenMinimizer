# AGENTS.md — TokenMinimizer

Instructions for coding CLI agents working in this repository. The full operating contract is [`docs/CLI_BUILD_PROMPT.md`](docs/CLI_BUILD_PROMPT.md); read it, then `docs/data_schemas.md`, `docs/recommendation_rules.md`, `docs/scoring_model.md`, and `docs/api_contract.md` before editing code.

## Hard Rules

1. **No prompt or completion text anywhere.** Token counts and salted hashes only. The privacy test enforces this.
2. **Deterministic IDs.** `rec_` + first 10 hex of `sha256(rule_type|service_name|resource_identifier)`.
3. **Re-ingestion never resets** `status`, `basis`, or audit rows. Metrics refresh; decisions persist.
4. **No double-counted savings.** Overlapping rules set `basis = incremental_to:<rec_id>`.
5. **Detectors are pure functions** of `(duckdb connection, DetectionContext)`. No network, no clock, no DB writes, no imports from `api`, `db`, or sibling detectors.
6. **Advisory only.** No mutating AWS calls, no `boto3`. Production IAM explicitly denies mutation.
7. **Thresholds live in `backend/config/rules.yaml`.** Never inline a threshold in a detector.
8. **Deterministic dataset.** `seed=42`, fixed window, byte-identical regeneration.
9. **The API is the only source of numbers for the UI.** No hardcoded KPIs in components.
10. **No auth, no tenancy, no extra docs** without being asked.

## Commands

```bash
python backend/scripts/generate_mock_data.py
pytest backend/tests -q
ruff check backend
cd backend && uvicorn main:app --reload --port 8000
cd frontend && npm run dev
cd frontend && npm run build
make demo
```

## Process

- Work **one phase at a time** from `docs/CLI_BUILD_PROMPT.md` §6.
- At each phase gate: run the gate command, paste the actual output, report in the §10 format, then stop.
- Do not mark a `docs/progress_tracker.md` item complete without running its verification.
- Update the relevant doc in the same change when behaviour deviates, and add an ADR entry.
- Commit in small conventional commits: `feat(engine|api|ui|data|docs|test): <imperative>`.
- Never stub a detector to return a constant to pass a test. That is the one failure mode that invalidates the whole deliverable.

## Where Things Belong

- Business logic and thresholds: `backend/engine/`, `backend/config/rules.yaml`
- Transport and validation: `backend/api/`, `backend/schemas/`
- Persistence: `backend/db/`
- UI: `frontend/components/`, types in `frontend/types/finops.ts`
- Directory tree and import direction: `docs/repo_layout.md` §2

## Reference Targets (seed 42)

12 recommendations, **$18,450.00/month** identified savings (28.7% of $64,200), accepted $4,200.00, AI waste 31.4%, drift 4.96%, shadow AI $1,220.00. Full truth table: `docs/validation_plan.md` §3 and `docs/CLI_BUILD_PROMPT.md` §12.
