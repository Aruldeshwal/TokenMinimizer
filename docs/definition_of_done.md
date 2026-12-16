# Definition of Done

A checklist that a reviewer can verify without reading the code. Each item states how to prove it. Nothing here is marked complete on the strength of "it looks right".

## 1. Assignment Requirements

| Requirement | Proof |
|---|---|
| Ingests CUR files | `data/cur/*.parquet` loaded into `stg_cur`; row count and total spend shown in `/ingest/run` response |
| Ingests telemetry | `stg_telemetry` → `mart_resource_profile`; p95 CPU/memory present per resource |
| Ingests AI usage records (tokens, model, latency, request metadata per app) | `stg_ai_requests` with `tag_app`, `model_id`, `input_tokens`, `output_tokens`, `latency_ms`, `retry_attempt` |
| Evaluates each resource/service/workload against cost, performance, efficiency | Every recommendation carries cost evidence plus a performance or efficiency metric |
| Produces a ranked list | `GET /recommendations` sorted by `priority_score`; UI default sort matches |
| Infra actions: rightsizing, family change, scheduling, consolidation, commitment coverage | Rules `infra_rightsizing`, `infra_family_migration`, `infra_schedule`, `infra_consolidation`, `infra_commitment` exist and fire on the reference dataset (consolidation is P1) |
| AI actions: routing, prompt/semantic caching, context reduction, batching, retry/loop elimination, on-demand vs provisioned | Rules `ai_model_routing`, `ai_prompt_caching`, `ai_context_trimming`, `ai_batch_offload`, `ai_retry_loop_waste`, `ai_provisioned_throughput` exist; semantic caching is explicitly documented as out of scope |
| Every recommendation has monthly saving, performance/quality impact, confidence, rationale | Response schema requires all four; contract test asserts non-empty |
| Owner can accept or reject with trade-off understanding | Drawer shows before/after, impact, confidence, rationale, evidence; decision endpoint + audit |
| 1-page write-up | `docs/one_page_solution.md`, exportable to PDF at one page |
| 5-minute recording | `docs/demo_script.md` executed end to end |

## 2. Functional Acceptance

- [ ] `make demo` from a clean clone generates data, starts both servers, seeds the demo decisions, and prints both URLs.
- [ ] `/summary` returns exactly: total 64,200.00; infra 41,000.00; AI 23,200.00; identified 18,450.00; accepted 4,200.00; AI waste 31.4%.
- [ ] 12 recommendations exist with the rule/service/resource triples in `validation_plan.md` §3.
- [ ] Per-item savings are within ±5% of the truth table; the total is within ±0.5%.
- [ ] The top row is `ai_prompt_caching` for `rag-support-bot` at $4,820.50, 92% confidence, low impact.
- [ ] The rejected `ai_model_routing` row for `doc-summarizer` is visible under `Status = All` with its rejection note.
- [ ] Opening any row shows a non-empty rationale, before/after metrics, full evidence, and audit history.
- [ ] Accepting the top row changes accepted savings from $4,200.00 to $9,020.50 and appends exactly one audit row.
- [ ] Rejecting a previously accepted row appends a second audit row and recalculates the KPI.
- [ ] Re-running ingestion preserves IDs and statuses and refreshes savings.
- [ ] Reconciliation shows CUR $23,200.00, gateway $20,830.00, attributed $21,980.00, shadow $1,220.00, drift 4.96%, quality `ok`.
- [ ] The reconciliation modal lists the Haiku model warning (9.31%, `warning_count = 1`).

## 3. Correctness Invariants

- [ ] `infra_spend + ai_spend == total_monthly_spend` (to the cent).
- [ ] `attributed_ai_spend + shadow_ai_spend == cur_ai_spend` (to the cent).
- [ ] `potential_monthly_savings` equals the sum of non-resolved savings.
- [ ] `accepted_monthly_savings` equals the sum of accepted savings.
- [ ] No pair of active recommendations double counts (basis invariant test passes).
- [ ] Every priority score recomputes from its savings, confidence, and impact.
- [ ] Every rationale number appears in its evidence.
- [ ] `infra_schedule` never fires on `prod`.
- [ ] `infra_family_migration` never fires without the architecture tag.
- [ ] `infra_rightsizing` never fires on a resource with `p95/p50 > 2.0`.

## 4. Privacy and Security

- [ ] No table, model, log, or response contains prompt or completion text (`test_privacy.py` passes).
- [ ] Hashes are salted and truncated; changing the salt changes the hash.
- [ ] `.env` is gitignored; `.env.example` contains no real secrets.
- [ ] No code path calls an AWS API (`grep -r "boto3\|aws " backend/` returns nothing).
- [ ] Audit rows are append-only; no update or delete path exists.
- [ ] All user input is validated by Pydantic enums and length limits.
- [ ] SQL filters are bound parameters, never string-interpolated.

## 5. Engineering Quality

- [ ] `ruff check backend` clean.
- [ ] `pytest backend/tests -q` green, at least 45 tests.
- [ ] `cd frontend && npm run build` green with zero TypeScript errors.
- [ ] No `any` in frontend source (`grep -rn ": any" frontend --include=*.ts*` returns nothing).
- [ ] No hardcoded KPI literals in components.
- [ ] Detectors contain no network, clock, or DB-write calls.
- [ ] Thresholds live only in `rules.yaml` (grep detectors for numeric thresholds such as `0.55`, `1024`).
- [ ] Import direction matches `repo_layout.md` §2; no cycles.
- [ ] Every phase commit is conventional and scoped.

## 6. Documentation Consistency

- [ ] `README.md` quick start works verbatim on a clean machine.
- [ ] `progress_tracker.md` reflects verified work only.
- [ ] `one_page_solution.md` matches the built system (numbers, rules, scope).
- [ ] `demo_script.md` matches the current UI labels and numbers.
- [ ] `validation_plan.md` truth table matches the golden snapshot.
- [ ] Any deviation from the original docs has an ADR entry.
- [ ] Document index links resolve to real files (no broken relative links).

## 7. Demo Readiness

- [ ] The five-minute script runs without touching a terminal.
- [ ] The recording resolution (1280×720 or 1920×1080) is readable; no horizontal scroll in the table.
- [ ] No console errors during the walkthrough.
- [ ] A fallback path exists if ingestion fails on camera (`demo_script.md` §7).
- [ ] The one-page document exports to exactly one page in PDF.

## 8. Known Gaps (must be stated, not hidden)

- [ ] README limitations list: synthetic data, heuristic confidence, no semantic cache detection, advisory only, single-user, no live CUR loader.
- [ ] The demo script acknowledges the production path rather than implying it exists.

## 9. Sign-off

| Area | Owner | Evidence |
|---|---|---|
| Data & attribution | | `pytest tests/test_attribution.py` output |
| Detectors & scoring | | golden snapshot diff |
| API & persistence | | contract test output |
| UI | | build output + walkthrough notes |
| Documentation | | link check + diff against built system |
