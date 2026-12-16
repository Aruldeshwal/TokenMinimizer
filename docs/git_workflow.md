# Git Workflow

A lightweight trunk-based workflow for a fast prototype. The rules exist so the history tells the story of the build and any commit can be checked out and run.

## 1. Branches

| Branch | Purpose |
|---|---|
| `main` | Always runnable, demo-ready. Every commit passes `make lint && make test`. |
| `feat/<scope>` | Short-lived feature branch, e.g. `feat/duckdb-ingestion`, `feat/ai-detectors`, `feat/tradeoff-drawer` |
| `fix/<scope>` | Bug fixes, e.g. `fix/drift-allocation-rounding` |
| `docs/<scope>` | Documentation and the one-page PDF assets |
| `chore/<scope>` | Tooling, dependencies, CI-equivalent scripts |

Rules:

- Branch from `main`, merge back within a day or two. No long-running branches.
- Rebase or squash-merge before merging; the merged history should be a clean line of meaningful commits.
- Delete branches after merge.

## 2. Commit Messages (Conventional Commits)

Format: `<type>(<scope>): <imperative description>`

Types: `feat`, `fix`, `data`, `test`, `docs`, `refactor`, `chore`, `perf`.
Scopes: `engine`, `api`, `ui`, `db`, `data`, `docs`, `test`, `config`, `build`.

Examples from this project:

```text
feat(engine): add prompt caching detector with prefix hashing
feat(engine): implement gateway-authoritative attribution and CUR reconciliation
feat(engine): add p95-based rightsizing with headroom ceilings
feat(api): add decision endpoint with idempotent transitions
feat(ui): implement trade-off drawer with evidence and audit history
fix(ingest): handle null tag_app values in Bedrock attribution
fix(scoring): prevent double counting between rightsizing and Graviton
data(mock): generate deterministic 30-day CUR, telemetry, and gateway parquet
test(engine): add negative controls for spiky and agent workloads
docs(arch): add ADR-005 gateway-authoritative attribution
docs(cli): add phase prompts and agent adapters
```

Rules:

- Imperative mood, lowercase, no trailing period.
- One logical change per commit. Do not mix a detector with a UI change.
- Reference the invariant or ADR when relevant: `fix(scoring): enforce incremental_to basis (INV-9)`.

## 3. What Not to Commit

`.env`, `data/`, `state/`, `*.db`, `node_modules/`, `.next/`, `.venv/`, generated PDFs larger than 5 MB unless they are deliverables, and any file containing a real credential or prompt text.

A pre-commit check should fail on:

- files matching the ignore list,
- `PROMPT_HASH_SALT=` with a non-placeholder value,
- the strings `boto3`, `requests.post` to AWS endpoints, or `aws ` inside `backend/`,
- prompt or completion text columns in fixtures.

## 4. Pre-Merge Checklist

1. `python backend/scripts/generate_mock_data.py` runs cleanly; two runs are byte-identical.
2. `pytest backend/tests -q` is green.
3. `ruff check backend` is clean.
4. `cd frontend && npm run build` has zero TypeScript errors.
5. `curl` against `/summary` and `/recommendations` returns the documented shapes.
6. If behaviour changed, the matching document and (if a deviation) an ADR entry are in the same PR.
7. `docs/progress_tracker.md` reflects only verified items.

## 5. Tagging

| Tag | When |
|---|---|
| `v0.1.0-demo` | Demo recording complete, one-page document exported |
| `v0.2.0-p1` | All three P1 detectors enabled and tested |

Tags are annotated with a one-line summary of what was verified.

## 6. History Hygiene

- Never rewrite `main`.
- Do not commit generated artefacts; they are reproducible.
- If a commit is found to contain a secret, rotate the secret first, then clean the history before pushing anywhere shared.
- Keep the first commit meaningful: `chore: scaffold repository layout and tooling`.

## 7. Working With a CLI Agent

When an agent is authoring commits:

- One commit per completed phase item, not one giant commit at the end.
- The commit body may include the gate command that passed.
- The agent must not push unless asked.
- The agent must not commit `data/`, `state/`, or `.env` even if they are untracked and present.
