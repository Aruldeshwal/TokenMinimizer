# Glossary

Terms used across the documentation and the product. Where a term has a specific meaning in this system, that meaning is stated rather than the general industry one.

## Billing and commitment

| Term | Meaning here |
|---|---|
| **CUR (Cost and Usage Report)** | AWS's most granular billing export. CUR 2.0 is the current column schema; the prototype consumes a documented subset. |
| **Line item** | One row of CUR: a resource or charge for a usage type in a period. |
| **Unblended cost** | The on-demand list cost of a line item before commitment discounts. |
| **Effective cost** | Amortized cost after Savings Plan or RI discounts: `COALESCE(savings_plan_effective_cost, unblended_cost)`. Used for all spend and savings math. |
| **Operating spend** | Effective cost excluding `Tax`, `Credit`, `Refund`, and `Discount` line items. |
| **Savings Plan (SP)** | A commitment to a $/hour spend in exchange for a discount. Compute SPs apply across EC2, Fargate, and Lambda. |
| **Reserved Instance (RI)** | A capacity commitment tied to an instance family/region. Out of scope for resizing recommendations in the prototype. |
| **Coverage ratio** | Covered spend ÷ eligible spend. The engine targets 80%. |
| **Plan utilization** | Used commitment ÷ total commitment. Below 85% indicates over-commitment. |
| **p10 floor** | The 10th-percentile hourly spend. Used to size commitments so autoscaling bursts are not locked in. |
| **Graviton** | AWS arm64 instance family (e.g. `m6g`). Typically ~20% cheaper than the x86 equivalent. |

## AI cost and usage

| Term | Meaning here |
|---|---|
| **Gateway** | The service all LLM calls route through. It logs one row per attempt and computes per-request cost. |
| **Attempt** | One call to a model. A retried call is a separate attempt with `retry_attempt >= 2`. |
| **Trace** | All attempts belonging to one user request, including agent steps. |
| **Prefix tokens** | The stable portion of a prompt (system instructions, policy text, few-shot examples) eligible for provider caching. |
| **Context tokens** | `input_tokens - prefix_tokens`: chat history, retrieved documents, tool output. |
| **Prompt caching** | Provider feature that stores a prefix and bills subsequent reads at a fraction (10% for Claude on Bedrock) of input price. Requires a minimum prefix length (1,024 tokens). |
| **Semantic caching** | Reusing a response for a *semantically equivalent* prompt. Not implemented; requires embeddings. |
| **Cache hit rate** | Share of requests served from cache. Zero here by construction in the demo. |
| **Model routing** | Sending a request to a cheaper model based on task complexity. |
| **Provisioned throughput** | Pre-purchased model capacity priced per Model Unit per month, cheaper at steady high volume, wasteful when idle. |
| **Model Unit (MU)** | The unit of provisioned throughput capacity; each MU has a tokens-per-minute rating. |
| **Batch inference** | Asynchronous Bedrock inference at roughly 50% lower price, with minutes-to-hours latency. |
| **Shadow AI spend** | Bedrock (or other AI) spend with no corresponding gateway traffic — direct SDK calls, notebooks, or uninstrumented services. |
| **Retry waste** | Spend on duplicate attempts that produced no new answer. |
| **Loop waste** | Repeated identical prompts within one trace at short intervals, typical of an agent stuck in a cycle. |
| **TTFT** | Time to first token. Prompt caching improves it; it is not a savings metric. |

## System concepts

| Term | Meaning here |
|---|---|
| **Attribution** | Assigning a cost to the service/resource that caused it. |
| **Reconciliation** | Comparing gateway-computed AI cost to CUR billed cost and publishing the difference. |
| **Drift** | `CUR - gateway` for a model-day (computed daily for allocation, rolled up per model for the published `by_model` rows and warnings). Positive drift means CUR billed more than the gateway model explains. |
| **Shadow spend** | CUR AI spend with no gateway rows at all. A subset of unattributed spend. |
| **Mart** | A derived DuckDB table with a documented grain (`mart_resource_profile`, `mart_app_ai_daily`, …). |
| **Detector** | A pure function that reads marts and emits recommendations for one rule. |
| **Rule ID** | `<domain>_<action>`, e.g. `ai_prompt_caching`. Stable; used in IDs and filters. |
| **Basis** | `standalone` or `incremental_to:<rec_id>`. Encodes the no-double-count relationship. |
| **Priority score** | `savings × confidence/100 × impact multiplier`. The ranking key. |
| **Confidence** | 0–100 likelihood that the saving is real and achievable without rework. Not a probability of the change succeeding operationally. |
| **Impact multiplier** | 1.0 / 0.8 / 0.6 for low / medium / high performance-quality risk. |
| **Resolved** | A recommendation that no longer passes its firing threshold. Excluded from totals; decision preserved for restoration. |
| **Deterministic ID** | `rec_` + first 10 hex of `sha256(rule_type\|service_name\|resource_identifier)`. |
| **Advisory only** | The system recommends; humans execute. Acceptance records approval, never mutates infrastructure. |
| **Audit row** | Append-only record of a decision, including a snapshot of the recommendation at that moment. |

## Metrics

| Term | Meaning here |
|---|---|
| **p50 / p95** | Percentile of an hourly metric over the observation window. p95 is the safety signal for rightsizing. |
| **p95/p50 ratio** | Spike indicator. Above 2.0 blocks rightsizing. |
| **Observation days** | Distinct days with telemetry for a resource. Below 14 blocks utilization rules. |
| **AI waste rate** | `(prompt caching savings + retry waste savings) ÷ AI spend`. Excludes routing, batching, trimming, provisioned throughput. |
| **Identified savings** | Sum of all active recommendations, including rejected ones. The engine's total opportunity. |
| **Accepted savings** | Sum of recommendations marked accepted. The governance outcome, not booked savings. |
| **Realized savings** | Savings actually observed in a later billing period. Not measured by the prototype; see `roadmap.md`. |

## AWS services referenced

| Service | Role |
|---|---|
| **Amazon Bedrock** | Managed model inference; the AI spend in CUR and the models in the gateway logs. |
| **EC2 / RDS** | Compute and database resources subject to rightsizing, migration, scheduling, consolidation. |
| **Savings Plans** | Commitment mechanism analysed by `infra_commitment`. |
| **S3** | CUR export location and production gateway log sink. |
| **Athena** | Production replacement for local DuckDB queries. |
