# Testing Strategy

Tests exist to protect four things: the numbers, the decisions, the privacy boundary, and the demo. A test that cannot fail on a real regression is noise.

## 1. Pyramid

```text
                 manual demo walkthrough (5 min)
              ┌──────────────────────────────────┐
              │  E2E / contract (API + build)    │  ~15 tests
              ├──────────────────────────────────┤
              │  integration (ingest -> marts)   │  ~12 tests
              ├──────────────────────────────────┤
              │  unit (detectors, scoring)       │  ~35 tests
              └──────────────────────────────────┘
```

Target: **at least 45 backend tests**, all passing in under 60 seconds on the reference dataset plus fixtures.

## 2. Tools

| Concern | Tool |
|---|---|
| Test runner | `pytest` |
| API client | `fastapi.testclient.TestClient` (no server needed) |
| Temporary data | `tmp_path` + tiny Parquet fixtures written by a helper |
| DB isolation | SQLite file per test under `tmp_path`, or in-memory with `StaticPool` |
| Snapshots | Plain JSON files in `tests/golden/`, compared with a diff helper |
| Frontend | `npm run build` (type check) + optional Playwright smoke test |

No mocking of DuckDB. It is fast, embedded, and deterministic; mocking it would test the mock.

## 3. Fixtures

`tests/fixtures/` contains small builders, not large static files:

```python
# conftest.py
def make_cur(tmp_path, rows) -> Path
def make_telemetry(tmp_path, rows) -> Path
def make_gateway(tmp_path, rows) -> Path
def make_price_books(tmp_path) -> Path
def build_con(data_dir) -> duckdb.DuckDBPyConnection
```

Each builder writes the minimum rows needed and reuses the real schema. Fixtures are named by scenario (`spiky_api`, `steady_oversized`, `agent_multistep`, `well_cached`, …) so a failing test reads like a sentence.

## 4. Test Inventory

### 4.1 Generator — `test_generator.py`

- Column sets match `data_schemas.md` exactly (no extra, no missing).
- Row counts within 5% of the documented approximations.
- Totals within ±1% of infra/AI/total targets.
- Two runs produce identical bytes.
- Every planted inefficiency exists in raw rows (e.g., at least 100 gateway rows with `cache_read_tokens = 0` and the planted prefix hash).
- No forbidden text columns exist.

### 4.2 Ingestion — `test_ingest.py`

- Marts are created with the documented grains.
- `mart_resource_profile` has one row per resource and correct p95 values.
- Null tags do not raise and land in `unattributed`.
- Quarantine counters increment for malformed rows.
- Re-running ingestion does not duplicate mart rows.
- Ingestion completes in under 10 seconds (marked `@pytest.mark.slow`, run in CI but skippable locally).

### 4.3 Attribution — `test_attribution.py`

- Per-request cost matches hand-computed values for input, output, cache-read, and cache-write tokens.
- Unknown model → quarantined, not priced at zero.
- Drift allocation sums to the daily model drift.
- `Σ attributed + shadow == cur` within $0.01.
- Drift classification thresholds (5%, 15%) produce `ok`/`warning`/`critical`.
- Confidence caps applied when a model's window-level drift is `warning` or `critical`.

### 4.4 Detectors — `test_detectors_infra.py`, `test_detectors_ai.py`

One test per rule for the positive case and at least one negative control:

| Rule | Positive | Negative |
|---|---|---|
| rightsizing | steady oversized → target chosen | spiky → none; 10 days history → none |
| family migration | tagged x86 → arm64 target | missing tag → none; Windows → none |
| scheduling | staging idle off-hours → fires | prod idle → none; already scheduled → none |
| commitment | coverage 0.45 → buy | coverage 0.92 + utilization 0.94 → none |
| consolidation | 4 × c5.xlarge at 22% → 1 target | 2 instances → none |
| model routing | short structured outputs → Haiku | long outputs → none; CV high → none |
| prompt caching | repeated 2.4K prefix, zero cache reads → fires | 700-token prefix → none; cache reads present → none |
| context trimming | 2,850 context, 180 output → fires | prefix tokens excluded from excess |
| retry waste | retry_attempt 3 → cost counted | 5 distinct prompts in a trace → none |
| batch offload | async share 33% → 50% saving | all interactive → none |
| provisioned throughput | steady CV 0.12 → buy | CV 0.8 → none |

### 4.5 Scoring — `test_scoring.py`

- Priority formula for all three impact levels.
- Rounding is half-up to 2 decimals.
- Confidence: window factor at 7/14/30 days; stability factor at p95/p50 = 1.0/1.5/3.0; clamps at 25 and 97; drift caps at 85/70.
- Deterministic rules ignore the stability factor.
- Tie-breakers produce a total order.
- `resolve_basis` marks the lower-ranked overlapping recommendation `incremental_to`.
- KPI aggregation matches `scoring_model.md` §5 with hand-computed inputs.

### 4.6 API — `test_api_contract.py`

- Every documented key exists with the documented type (walk the JSON schema).
- Summary arithmetic invariants (INV-2 … INV-5).
- Filter combinations return the expected subsets.
- `limit` bounds and default.
- `404`, `409`, `422` shapes.
- `/reference/rules` returns the effective config.

### 4.7 Decisions — `test_decisions.py`

- pending → accepted appends one audit row and updates accepted savings.
- Same decision twice appends nothing.
- Same decision with a new note appends one row.
- accepted → rejected is allowed and appends.
- Decision on resolved → 409.
- Audit endpoint is read-only and returns snapshots.
- Owner defaults to `local-user`.

### 4.8 Re-ingestion — `test_reingest.py`

- IDs identical across runs.
- Status preserved.
- Audit length unchanged.
- Savings refreshed when the fixture changes.
- A recommendation that stops firing becomes `resolved` and leaves the total.
- A resolved recommendation that fires again restores its previous status.

### 4.9 Privacy — `test_privacy.py`

- Introspect every DuckDB table and ORM model for forbidden column names.
- Serialize every API response and assert no forbidden key.
- Assert the logger configuration does not include request bodies.
- Assert the salt is used (same text, different salt → different hash).

### 4.10 Performance — `test_performance.py`

- Full ingestion + all detectors under 10 seconds on the reference dataset.
- `/summary` under 200 ms warm.
- `/recommendations` under 150 ms warm.
- Memory ceiling: the process stays under 512 MB during ingestion (measure with `tracemalloc` or skip on Windows if unreliable, documented).

### 4.11 Timezone — `test_timezone.py`

- Off-hours fraction changes with the configured timezone.
- A DST transition week does not produce 23- or 25-hour artifacts in the fraction.
- `usage_date` is identical in CUR and telemetry for the same instant.

## 5. Golden Snapshots

`tests/golden/reference_run.json` stores the full recommendation list (IDs, savings, confidence, priority, status, basis) for the reference dataset.

- Regenerate only with `pytest --update-golden`, and only after a deliberate rule change.
- The diff is reviewed as part of the commit; an unexplained snapshot change is a bug.
- `sensitivity.json` stores the threshold sweep results from `validation_plan.md` §6.

## 6. Frontend Testing

Minimum for the prototype:

1. `npm run build` — TypeScript strict, zero errors. This is the main gate.
2. `npm run lint` — no unused imports, no `any`.
3. Manual walkthrough of `ui_ux_specification.md` §8 (five demo-critical details).
4. Optional Playwright smoke test: load page, assert four KPI test IDs, open the first row, accept, assert the accepted KPI changed.

If Playwright is added, it must run against a seeded backend and must not require a browser download in the grader's environment (mark it optional).

## 7. Running

```bash
# fast suite (default)
pytest backend/tests -q

# include slow performance tests
pytest backend/tests -q -m "slow"

# single area
pytest backend/tests/test_detectors_ai.py -q

# update golden after a deliberate change
pytest backend/tests/test_detectors_ai.py --update-golden
```

CI-equivalent local gate before recording:

```bash
make lint && make test && (cd frontend && npm run build)
```

## 8. What Not to Test

- DuckDB internals or FastAPI internals.
- Exact HTML markup; use test IDs and accessible roles.
- Log message wording.
- Third-party pricing accuracy beyond the values in `model_pricing.csv` (the price book is the contract).
- The synthetic dataset's random noise beyond the documented tolerances.

## 9. Definition of a Good Test Here

A test in this project should read as a claim about the product:

> "A spiky API with p95 CPU of 72% must never be recommended for downsizing."

If a test cannot be phrased that way, it is probably testing implementation detail. Rewrite it or delete it.
