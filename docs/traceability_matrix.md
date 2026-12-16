# Traceability Matrix

Maps every requirement in the assignment to the document that specifies it, the module that implements it, the test that proves it, and the moment in the demo where a reviewer can see it.

## 1. Assignment Requirements

| # | Requirement (from brief) | Specification | Implementation | Proof | Demo |
|---|---|---|---|---|---|
| R1 | Ingest CUR files | `data_schemas.md` §2 | `engine/ingest.py` | `test_ingest.py`, `test_generator.py` | 1:15 |
| R2 | Ingest telemetry (utilization, latency, errors) | `data_schemas.md` §3 | `engine/ingest.py` | `test_ingest.py` | 1:15 |
| R3 | Ingest AI usage records: tokens, model, latency, request metadata per app | `data_schemas.md` §4 | `engine/ingest.py`, `engine/attribution.py` | `test_attribution.py` | 1:15 |
| R4 | Evaluate each resource/service/workload against cost | `recommendation_rules.md`, `scoring_model.md` §5 | all detectors | `test_detectors_*.py` | 1:45 |
| R5 | Evaluate against performance | `recommendation_rules.md` (impact rules) | detectors + `scoring.py` | `test_scoring.py` | 2:45 |
| R6 | Evaluate against efficiency | `recommendation_rules.md` (utilization, cache, retry, throughput) | detectors | `test_detectors_*.py` | 1:45 |
| R7 | Produce a ranked list | `scoring_model.md` §1, §8 | `scoring.compute_priority`, API sort | `test_scoring.py`, `test_api_contract.py` | 1:45 |
| R8 | Infra: rightsizing | `recommendation_rules.md` R1 | `detectors/infra_rightsizing.py` | `test_detectors_infra.py` | 2:45 |
| R9 | Infra: change instance family | R2 | `infra_family_migration.py` | `test_detectors_infra.py` | 3:10 |
| R10 | Infra: scheduling | R3 | `infra_schedule.py` | `test_detectors_infra.py` | 3:25 (accepted row) |
| R11 | Infra: consolidation | R5 (P1) | `infra_consolidation.py` | `test_detectors_infra.py` | table row 12 |
| R12 | Infra: commitment coverage | R4 | `infra_commitment.py` | `test_detectors_infra.py` | table row 6 |
| R13 | AI: route simple tasks to smaller/cheaper models | R6 | `ai_model_routing.py` | `test_detectors_ai.py` | 3:50 (rejected row) |
| R14 | AI: prompt caching | R7 | `ai_prompt_caching.py` | `test_detectors_ai.py` | 1:45 |
| R15 | AI: semantic caching | `roadmap.md` Phase 2 | not implemented | — | 4:45 limitations |
| R16 | AI: reduce unnecessary context | R8 | `ai_context_trimming.py` | `test_detectors_ai.py` | table row 9 |
| R17 | AI: batch non-real-time requests | R10 (P1) | `ai_batch_offload.py` | `test_detectors_ai.py` | table row 7 |
| R18 | AI: eliminate retry and loop waste | R9 | `ai_retry_loop_waste.py` | `test_detectors_ai.py` | 3:25 (accepted row) |
| R19 | AI: on-demand vs provisioned throughput | R11 (P1) | `ai_provisioned_throughput.py` | `test_detectors_ai.py` | table row 11 |
| R20 | Estimated monthly saving per recommendation | `scoring_model.md` §3 | each detector | `test_detectors_*.py` | every row |
| R21 | Expected performance/quality impact | `recommendation_rules.md` impact sections | `impact_summary` per rule | `test_api_contract.py` | 2:45, 3:50 |
| R22 | Confidence score | `scoring_model.md` §2 | `scoring.compute_confidence` | `test_scoring.py` | 1:45 |
| R23 | Stated rationale | `recommendation_rules.md` templates | `rationale` per rule | INV-10 test | 1:45 |
| R24 | Owner can accept or reject with trade-off understanding | `ui_ux_specification.md` §2.5, `api_contract.md` §6 | drawer + decision endpoint | `test_decisions.py` | 3:25 |
| R25 | 1-page write-up | `one_page_solution.md` | — | one-page export check | deliverable |
| R26 | 5-minute recording | `demo_script.md` | — | recording checklist | deliverable |

## 2. Design Decisions to Evidence

| Decision | Document | Evidence |
|---|---|---|
| DuckDB over Spark/Athena | ADR-001 | ingestion < 10 s on reference data |
| Separate analytical and transactional stores | ADR-002 | re-ingestion preserves decisions |
| Heuristics over ML | ADR-003 | every rationale cites its evidence |
| Gateway-authoritative attribution + reconciliation | ADR-005 | drift and shadow spend surfaced |
| Advisory-only execution | ADR-006 | no AWS SDK dependency |
| Single-user local | ADR-008 | owner in request body |
| Synthetic data with planted truth | ADR-009 | `validation_plan.md` §3 |
| No double counting | `scoring_model.md` §4 | basis invariant test |
| Privacy by schema | `security_governance.md` §2 | `test_privacy.py` |

## 3. Failure Modes to Mitigations

| Failure mode | Mitigation | Where |
|---|---|---|
| False-positive rightsizing | p95 + headroom + spike guard | R1, `test_detectors_infra.py` |
| Unsafe arm64 migration | require compatibility tag | R2, negative control |
| Scheduling a production service | env allowlist | R3, INV-11 |
| Over-committing Savings Plans | p10 floor + lock-in warning | R4 |
| Routing degrading quality | output constraints + shadow-eval handoff | R6 |
| Cache recommendation below minimum | 1,024-token floor | R7 |
| Double-counting tokens | prefix vs context split | R7/R8, INV-9 |
| Agent flagged as retry loop | prompt-hash distinction | R9 |
| Misclassifying slow interactive calls as async | require `traffic_class` | R10 |
| Provisioned throughput on bursty load | CV ≤ 0.30 + p90 sizing | R11 |
| Stale price book | version recorded, drift warnings | `data_schemas.md` §6 |
| Prompt leakage | no text columns, salted hashes | `security_governance.md` §2 |
| Decision history rewritten | append-only snapshot audit | `security_governance.md` §6 |

## 4. Document Map by Audience

| Audience | Read first | Then |
|---|---|---|
| Reviewer / grader | `README.md` | `one_page_solution.md`, `system_architecture.md`, `validation_plan.md` |
| Engineer picking up the code | `repo_layout.md` | `data_schemas.md`, `recommendation_rules.md`, `code_standards.md` |
| Person building with a CLI agent | `CLI_BUILD_PROMPT.md` | `CLI_PHASE_PROMPTS.md`, `CLI_AGENT_ADAPTERS.md`, `definition_of_done.md` |
| FinOps analyst | `system_overview.md` | `scoring_model.md`, `glossary.md` |
| Security reviewer | `security_governance.md` | `data_schemas.md` §4.1, `api_contract.md` §10 |
| Interviewer | `interview_demo_prep.md` | `architectural_trade_offs.md`, `difficulties_mitigations.md` |

## 5. Coverage Check

| Assignment area | Covered | Notes |
|---|---|---|
| CUR ingestion | Yes | Subset with real column names |
| Telemetry ingestion | Yes | Hourly long format |
| AI usage ingestion | Yes | Per-attempt, no prompt text |
| Cost / performance / efficiency evaluation | Yes | All three axes in every rule |
| Ranked recommendations | Yes | Priority score with tie-breakers |
| All infrastructure actions | Yes | Consolidation is P1 |
| All AI actions | Mostly | Semantic caching deferred and documented |
| Saving + impact + confidence + rationale | Yes | Schema-enforced |
| Accept/reject with trade-off | Yes | Drawer + audit |
| 1-page document | Yes | `one_page_solution.md` |
| Prototype + recording | Yes | `demo_script.md` |
