# Roadmap

What exists, what is deliberately deferred, and what would have to be true to ship each next step. Scope discipline is part of the deliverable: the prototype is judged on doing eight things correctly, not eleven things approximately.

## Phase 0 — Prototype (current)

**Goal:** a deterministic, explainable, governable recommendation engine over synthetic data.

| Included | Status |
|---|---|
| CUR 2.0 subset, hourly telemetry, gateway logs | Required |
| Gateway-authoritative pricing + CUR reconciliation + shadow spend | Required |
| 8 P0 detectors (4 infra, 4 AI) | Required |
| 3 P1 detectors (consolidation, batch offload, provisioned throughput) | Stretch |
| Priority, confidence, impact scoring with no double counting | Required |
| FastAPI + SQLite + audit trail | Required |
| Next.js dashboard with trade-off drawer | Required |
| Deterministic dataset, tests, validation plan | Required |
| One-page write-up and five-minute recording | Required |

**Exit criteria:** `definition_of_done.md` fully checked.

## Phase 1 — Real data, same shape

**Goal:** run against one real AWS account without changing the architecture.

| Work | Notes |
|---|---|
| S3 CUR 2.0 loader | Replace the local reader with `s3://` reads; DuckDB `read_parquet` handles it directly. Add bucket/prefix config and read-only credentials. |
| Real telemetry adapter | Datadog API or OTEL collector export to hourly Parquet. Map provider metric names to the documented metric catalog. |
| Gateway log sink | Firehose → S3 Parquet, partitioned by day. The schema must already match `data_schemas.md` §4. |
| Price book refresh | Scheduled job pulls Bedrock and EC2 pricing; version the file and record the version per run. |
| Tag governance report | Weekly list of untagged spend by account and service, ranked by dollars. This is usually the fastest real saving. |
| Backfill and replay | Ability to run a historical month and compare to the current one. |

**Risks:** tag hygiene, gateway coverage gaps, price-book drift, and timezone alignment between sources. All four have mitigations documented in `difficulties_mitigations.md`; none are solved by more code alone.

## Phase 2 — Better detection

**Goal:** find the savings that exact-match heuristics miss, without losing explainability.

| Work | Why it matters | Guardrail |
|---|---|---|
| Semantic cache detection | Paraphrased prompts with identical intent are invisible to hash matching | Embedding similarity with a threshold and a sampled human review before recommending |
| Threshold learning from decisions | Static thresholds will not fit every workload tier | Per-workload priors updated from accept/reject history; keep the rationale showing the effective threshold |
| Quality evaluation harness | Model routing needs evidence, not a hunch | Sampled shadow evaluation on stored prompt hashes, scored by a rubric or a stronger model |
| Anomaly detection on spend | Catch new cost patterns the rules do not cover | Surface as an investigation item, never as a savings recommendation |
| Realized-savings tracking | Distinguish identified, accepted, and actually realized | Compare the post-change billing period to the pre-change baseline with the same window and traffic normalization |

**Explicitly not planned:** an opaque ML ranker. If a model ever enters the loop, it must produce a rationale a human can audit, and it must not replace the rule-level evidence.

## Phase 3 — Closed loop

**Goal:** reduce the time between "accepted" and "changed", safely.

| Work | Notes |
|---|---|
| Terraform PR generation | Acceptance opens a PR against the owning service repo with the instance type or schedule change. Normal review and CI apply. |
| Change tracking | Link recommendation → PR → merge → next billing period; show realized vs estimated. |
| Slack/Teams notifications | Weekly digest to service owners with top three recommendations and a one-click link to the drawer. |
| Policy guardrails | Block scheduling recommendations for resources tagged `compliance_hold`; block routing for tagged `quality_critical`. |
| SSO and RBAC | OIDC with `finops_admin`, `finops_analyst`, `service_owner`, `auditor` roles (`security_governance.md` §5.1). |

**Precondition:** the advisory phase must have a track record. Automating a recommendation nobody has validated is how FinOps tools lose engineering trust.

## Phase 4 — Scale

**Goal:** many accounts, many teams, near-real-time.

| Work | Notes |
|---|---|
| Athena/Snowflake marts | dbt models mirroring `mart_*` definitions; detectors become scheduled SQL + Python tasks. |
| Orchestration | Step Functions or Airflow, one task per detector, retries and alerting. |
| Multi-account | Payer-account CUR with per-account attribution; tenant isolation in the API. |
| Streaming | Kinesis/Firehose for gateway logs with hourly micro-batches. |
| Cost of the tool itself | Track the engine's own compute and storage cost; a FinOps tool that ignores its own bill is a bad joke. |

## Sequencing Rule

Do not start a phase until the previous phase's exit criteria are met in production, not in a demo. The most common failure mode for this kind of product is shipping three half-built phases: real data with heuristic thresholds, or automation with no validation history.

## What Would Make This a Product, Not a Prototype

1. A track record of accepted recommendations that produced measured savings.
2. Tag coverage above 90% of spend.
3. Gateway coverage of essentially all AI traffic, so shadow spend is an exception rather than a bucket.
4. A quality-evaluation loop for model routing that owners trust.
5. An audit trail that survives an actual finance review.
