# CLAUDE.md — TokenMinimizer

You are building TokenMinimizer, a FinOps and AI spend optimization prototype. The operating contract is [`docs/CLI_BUILD_PROMPT.md`](docs/CLI_BUILD_PROMPT.md). Read it, then `docs/data_schemas.md`, `docs/recommendation_rules.md`, `docs/scoring_model.md`, and `docs/api_contract.md` before editing code.

The same hard rules apply as in [`AGENTS.md`](AGENTS.md):

- No prompt or completion text anywhere — token counts and salted hashes only.
- Deterministic recommendation IDs: `rec_` + `sha256(rule_type|service_name|resource_identifier)[:10]`.
- Re-ingestion never resets `status`, `basis`, or audit rows.
- No double-counted savings; overlapping rules use `basis = incremental_to:<id>`.
- Detectors are pure functions: no network, no clock reads, no DB writes, no sibling imports.
- Advisory only; no `boto3`, no AWS calls.
- Thresholds live in `backend/config/rules.yaml`, never inline.
- Deterministic dataset: `seed=42`, fixed window.
- Frontend numbers come from the API only.
- No auth, tenancy, or extra docs without being asked.

## Workflow

- Work one phase at a time from `docs/CLI_BUILD_PROMPT.md` §6.
- Stop at each gate, run the gate command, and report in the §10 format.
- Update the affected doc and add an ADR when behaviour deviates.
- Conventional commits: `feat(engine|api|ui|data|docs|test): <imperative>`.

## Commands

```bash
make data      # regenerate deterministic dataset
make api       # FastAPI on :8000
make web       # Next.js on :3000
make test      # pytest backend/tests -q
make lint      # ruff + tsc
make demo      # full stack
```

## Reference Targets (seed 42)

12 recommendations, $18,450.00/month identified savings (28.7% of $64,200), accepted $4,200.00, AI waste 31.4%, drift 4.96%, shadow AI $1,220.00. Truth table: `docs/validation_plan.md` §3.
