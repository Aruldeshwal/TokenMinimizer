# Code Standards

Conventions that keep the codebase reviewable and the numbers trustworthy. Style is enforced by tooling; the rules below are the ones a linter cannot check.

## 1. Python (backend, engine, scripts)

| Concern | Rule |
|---|---|
| Version | Python 3.11+ |
| Formatting | `ruff format`, line length 100 |
| Linting | `ruff check` with `E,F,I,UP,B,SIM,RUF` rules |
| Types | Type hints on every function signature, including return types. No bare `dict` in public signatures; use `dict[str, Any]` or a Pydantic model. |
| Docstrings | One-line summary on every public module, class, and function. No multi-paragraph docstrings. |
| Exceptions | Raise specific exceptions (`IngestError`, `RuleConfigError`, `NotFound`). Never `raise Exception`. |
| Logging | Structured `logger.info("event", extra={...})`; never f-string log messages. |
| Time | `datetime.now(timezone.utc)` only at the edge; pass `window_start`/`window_end` through `DetectionContext`. |
| Money | Compute in `float` or `Decimal` but round only at the boundary with `round_half_up(value, 2)`. Never round intermediate aggregates. |
| Nulls | Treat NULL as missing data. Never coalesce to 0 for cost or utilization without logging a data-quality flag. |

### 1.1 Detector Interface Contract

Every detector is a module with a single public function:

```python
def detect(con: duckdb.DuckDBPyConnection, ctx: DetectionContext) -> list[RecommendationCreate]:
    """Return recommendations for <rule>, or [] when the rule does not fire."""
```

Rules for detector code:

1. One rule per module, named exactly after the rule ID.
2. No imports from `db`, `api`, or sibling detectors.
3. No `datetime.now()`, no `requests`, no file writes.
4. All thresholds read from `ctx.rules[rule_id]`; no numeric literals for thresholds.
5. Cap output at 25 items, ordered by savings descending; log when truncated.
6. Every emitted recommendation must set `basis` and populate every evidence key documented in `recommendation_rules.md`.
7. SQL must be parameterised for any user-derived value; internal identifiers may be interpolated only after validation against a known set.

### 1.2 Naming

| Kind | Convention | Example |
|---|---|---|
| Module | snake_case | `ai_prompt_caching.py` |
| Function | snake_case, verb-first | `compute_confidence`, `build_warehouse` |
| Pydantic model | PascalCase, role suffix | `RecommendationCreate`, `SummaryResponse` |
| ORM model | PascalCase, singular | `DecisionAudit` |
| Constant | UPPER_SNAKE | `IMPACT_MULTIPLIER` |
| Rule ID | `<domain>_<action>` | `infra_rightsizing` |
| DuckDB object | `stg_` / `mart_` prefix | `mart_resource_profile` |
| Private helper | leading underscore | `_target_instance` |

### 1.3 SQL Standards

- All timestamps in UTC; `usage_date` derived once in `stg_cur` and reused.
- Prefer CTEs over nested subqueries; one CTE per logical step, named for what it holds.
- Window functions over self-joins for percentiles: `quantile_cont(value, 0.95)`.
- Never `SELECT *` in a mart definition; list columns.
- Use `NULLIF(x, 0)` before division.
- Comments explain *why* a filter exists, not what the SQL syntax does.
- Every mart must have a documented grain in `data_schemas.md` §6.

### 1.4 Error Handling

```python
class IngestError(RuntimeError):
    """Raised when a source file cannot be read or normalized."""

# in the API layer
except IngestError as exc:
    logger.error("ingest.failed", extra={"run_id": run_id, "error": str(exc)})
    raise HTTPException(status_code=500, detail={"detail": "Ingestion failed.", "code": "engine_error"})
```

Never swallow an exception to keep a demo alive. A silent failure in a FinOps tool is worse than a visible one.

## 2. TypeScript / React (frontend)

| Concern | Rule |
|---|---|
| Strictness | `"strict": true`; no `any`, no non-null assertions on API data |
| Types | All API shapes in `src/types/finops.ts`; mirrors `api_contract.md` exactly |
| Components | Function components; props typed with an interface; no default exports except pages |
| Data fetching | Server components fetch; client components receive props. Only the decision mutation posts directly. |
| State | Local `useState` for filters and drawer; URL query string for shareable filter state |
| Formatting | Prettier defaults; Tailwind class sorting |
| Numbers | `lib/format.ts` only — `formatCurrency`, `formatPercent`, `formatConfidence`, `formatDate` |
| Accessibility | Every interactive element has a role/label; drawer traps focus |

### 2.1 Component Rules

- One component per file, named after the file.
- No business logic in components: no threshold checks, no savings arithmetic. If a value is derived, the API should provide it or `lib/` should compute it with a test.
- No hardcoded money or percentage literals. Grep for `$` before committing.
- Loading and error states are required props, not optional extras.
- Every component that appears in `ui_ux_specification.md` §5 has the `data-testid` listed there.

## 3. API Layer Rules

- Routers validate input with Pydantic and call `engine.service`. No SQL, no DuckDB, no thresholds.
- Response models are explicit (`response_model=SummaryResponse`), never `dict`.
- Status codes follow `api_contract.md` §10; a new code requires a doc update.
- Every endpoint has a contract test.
- Errors return `{"detail": ..., "code": ...}`; stack traces never reach the client.

## 4. Testing Standards

- Test names state a claim: `test_spiky_workload_is_not_rightsized`.
- One behaviour per test; no assertion soup.
- Fixtures are built from the real schema builders, not hand-written dicts.
- No network, no sleeps, no clock dependence. Freeze the window.
- Golden files are reviewed like code; an unexplained diff fails review.
- Every rule needs at least one positive and one negative test.

## 5. Git and Review

- Conventional commits: `feat(engine): add prompt caching detector`.
- One logical change per commit; tests with the change they protect.
- Branch names: `feat/<scope>`, `fix/<scope>`, `docs/<scope>`.
- A PR description states: what changed, which invariant it protects, and the gate command output.
- No commented-out code, no `TODO` without an owner and a reason, no debugging prints.

## 6. Documentation Rules

- Code that changes behaviour must update the document that specifies that behaviour in the same change.
- A deviation needs an ADR entry, not a comment.
- Numbers in docs must be traceable to `validation_plan.md`; do not invent a new illustrative figure.
- Relative links must resolve; run the link check before finishing.

## 7. Definition of Reviewable

A change is reviewable when:

1. It has tests that fail without it.
2. It respects the import direction in `repo_layout.md` §2.
3. It introduces no new dependency without a stated reason.
4. It does not hardcode a threshold, a KPI, or a price.
5. It leaves `make lint && make test` green.
