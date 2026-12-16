# CLI Phase Prompts

Use these instead of the full `CLI_BUILD_PROMPT.md` when you want to drive the build one gate at a time, or when a session has lost context. Each prompt assumes the repository already contains `docs/`.

Paste the **bootstrap** prompt first in a new session, then the phase prompt you are on.

---

## Bootstrap (any session)

```text
You are building TokenMinimizer, a FinOps and AI spend optimization prototype.

Read these files before writing any code, in this order:
1. docs/CLI_BUILD_PROMPT.md  (sections 1-12; this is your operating contract)
2. docs/data_schemas.md
3. docs/recommendation_rules.md
4. docs/scoring_model.md
5. docs/api_contract.md

Then read docs/progress_tracker.md and tell me:
- which phase is complete,
- which phase is next,
- the exact gate command for that phase.

Do not write code yet. Do not rewrite the docs. Reply with the status only.
```

---

## Phase 0 — Scaffold

```text
Execute Phase 0 of docs/CLI_BUILD_PROMPT.md exactly.

Create the repository skeleton in section 5 (backend, frontend, data, state), the Makefile, .gitignore, backend/requirements.txt with pinned versions, backend/config/settings.py using pydantic-settings, backend/.env.example, and the README skeleton.

Do not create detector, API, or frontend logic yet.

Then run Gate 0 verification and report in the section 10 format.
```

## Phase 1 — Deterministic dataset

```text
Execute Phase 1.

Build backend/scripts/generate_mock_data.py and the four reference CSVs so that:
- seed=42 and the window 2026-11-01T00:00:00Z to 2026-11-30T23:59:59Z,
- every column matches docs/data_schemas.md sections 1-5 exactly,
- the planted inefficiencies in docs/validation_plan.md section 2 are present in the raw rows,
- totals land at infra $41,000, AI $23,200, total $64,200 (tolerance 1%),
- gateway-computed AI cost is $20,830 and shadow spend is $1,220,
- two consecutive runs produce byte-identical Parquet files.

Write backend/tests/test_generator.py with the assertions in Gate 1, run it, and report.
```

## Phase 2 — Ingestion, attribution, reconciliation

```text
Execute Phase 2.

Implement backend/engine/ingest.py and backend/engine/attribution.py to build every mart in docs/data_schemas.md section 6, including the gateway cost model (section 4.2), CUR reconciliation, proportional drift allocation, shadow spend, and data-quality counters.

Constraints:
- query Parquet directly in DuckDB, no pandas materialization of raw rows,
- quarantine rows instead of dropping them,
- ingestion must be idempotent and finish in under 10 seconds.

Write tests/test_ingest.py and tests/test_attribution.py including the reconciliation identity:
sum(attributed_ai_spend) + shadow_ai_spend == cur_ai_spend within $0.01.

Run Gate 2 and report.
```

## Phase 3 — Detectors and scoring

```text
Execute Phase 3.

Order: engine/scoring.py, then infra_rightsizing, infra_family_migration, infra_schedule, infra_commitment, then ai_model_routing, ai_prompt_caching, ai_context_trimming, ai_retry_loop_waste. Add the three P1 detectors only if the P0 set passes its gate.

Implement exactly the eligibility, target selection, savings formula, thresholds, impact, confidence base, evidence keys, and rationale templates in docs/recommendation_rules.md. Thresholds come from config/rules.yaml, never hardcoded.

The reference set in docs/CLI_BUILD_PROMPT.md section 12 is the acceptance criterion: 12 recommendations, per-item savings within 5%, confidence within 3 points, total $18,450.00 within 0.5%, no spurious items, no double counting.

Write the detector and scoring tests, run Gate 3, and report. If the generator must be tuned to hit the numbers, tune the generator, not the formulas, and update docs/validation_plan.md.
```

## Phase 4 — Persistence and API

```text
Execute Phase 4.

Implement db/models.py, db/base.py, schemas/, engine/service.py, api/, and main.py exactly as docs/api_contract.md specifies, including error codes, decision transitions, idempotency, the 409 on resolved items, the run lock, and the single-transaction upsert.

Audit rows are append-only. Re-ingestion must preserve status and IDs.

Write tests/test_api_contract.py, tests/test_decisions.py, tests/test_reingest.py. Run Gate 4 (uvicorn + curl + pytest) and report.
```

## Phase 5 — Dashboard

```text
Execute Phase 5.

Build the Next.js app described in docs/ui_ux_specification.md: KPI strip, two charts, filterable ranked table, trade-off drawer with evidence and audit history, reconciliation chip and modal, toasts, skeletons, empty and error states.

Rules:
- strict TypeScript, no any,
- all numbers come from the API,
- no optimistic updates for decisions,
- every data-testid in the spec exists,
- npm run build passes with zero errors.

Then walk the five demo-critical details in the spec section 8 against the running app and report.
```

## Phase 6 — Hardening and deliverables

```text
Execute Phase 6.

Add the privacy, performance, timezone, and golden snapshot tests. Finalize the README, update docs/progress_tracker.md to reflect only verified work, and reconcile docs/one_page_solution.md and docs/demo_script.md with what was actually built.

Run: make lint, make test, frontend build, make demo, then execute the demo script end to end.

Report against the Definition of Done in docs/CLI_BUILD_PROMPT.md section 11, item by item, with evidence for each.
```

---

## Recovery prompt (when a session breaks)

```text
Resume TokenMinimizer. Do not restart.

Read docs/CLI_BUILD_PROMPT.md sections 4, 5, 7, 9 and docs/progress_tracker.md.

Then:
1. Run git status and git log --oneline -10.
2. Run the test suite and report failures.
3. Tell me the first unchecked Definition of Done item and the smallest change that advances it.

Do not rewrite working files. Do not mark anything complete without running its verification command.
```

## Review prompt (before recording)

```text
Act as a skeptical FinOps engineer reviewing TokenMinimizer.

Check, and show evidence for each:
1. Do the summary KPIs equal the sum of the underlying recommendations?
2. Does any pair of recommendations double count savings?
3. Does every rationale number appear in its evidence payload?
4. Does accepting a recommendation change accepted savings by exactly its saving?
5. Does re-ingestion preserve decisions and IDs?
6. Can any prompt or completion text be recovered from the database, logs, or API?
7. Does the UI show reconciliation drift and shadow spend honestly?
8. Is any recommendation's confidence higher than its evidence supports?

Report findings as a table with severity and file references. Fix only the critical and high items, then re-run the affected tests.
```
