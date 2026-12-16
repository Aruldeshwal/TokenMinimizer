# Key Engineering & FinOps Learnings

Observations from designing and validating the system. These are the points worth defending in a review or interview; each is tied to something concrete in the build rather than a general statement.

## 1. AI FinOps Is About Unit Economics, Not Token Totals

Tracking total token consumption is misleading. High token usage on a high-throughput, revenue-generating endpoint can be healthy. Moderate usage caused by four retry attempts per request, or by re-sending a 2,410-token policy prefix on every call, is pure margin leakage.

The design consequence: every AI recommendation is expressed as a monthly dollar change on a specific application and model, and the evidence shows the per-request mechanics (prefix share, retry share, output length). A dashboard that only reports "tokens used" cannot tell an owner whether to act.

## 2. Confidence and Trade-Off Framing Drive Engineering Adoption

Engineers ignore pure cost-cutting alerts because they fear breaking latency SLAs or degrading model output. Pairing every dollar figure with an explicit impact rating, the expected effect on p95 latency or quality, and a confidence score turns a finance mandate into an engineering decision.

The design consequence: confidence is derived from evidence quality, not asserted. A spiky workload gets lower confidence rather than a silent recommendation. A model-routing candidate carries a "quality risk" impact and a shadow-eval recommendation. The rejected `doc-summarizer` routing item in the demo — $2,410/month declined for quality reasons — is the feature working, not a failure.

## 3. Attribution Is a Reconciliation Problem, Not a Join

The naive question "which app spent this Bedrock dollar?" has no exact answer from either source alone. CUR knows what was billed but not who called it; the gateway knows who called it but not what AWS charged. Pure proportional allocation hides a lot: it ignores the difference between input, output, cache-read, and cache-write tokens, so it cannot even evaluate a caching opportunity.

The design consequence: the gateway prices each attempt from a versioned price book, that cost is authoritative for unit economics, and CUR is reconciled against it per model-day. The difference is allocated and published as drift; spend with no gateway traffic is surfaced as shadow AI. Drift becomes a data-quality signal instead of an error to hide, and it caps confidence when it gets large. This also makes the "why not just use CUR?" question answerable in one sentence.

## 4. DuckDB Makes Local Analytical Prototyping Honest

Running real SQL over Parquet in-process removed the overhead of a warehouse while keeping window functions, percentile aggregates, and multi-file scans available. That matters because the logic that decides whether an instance is oversized should be the same logic in the prototype and in production. The marts are named, grained, and documented, so the production migration to Athena is a swap of execution engine, not a rewrite of rules.

The related lesson: do the heavy lifting in SQL, not in Python. Materializing raw rows in pandas would have hidden the memory characteristics and made the scale story unconvincing.

## 5. Tag Hygiene Is the Foundation of Cloud and AI Attribution

Both infrastructure and AI attribution depend on consistent `tag_app` and `tag_env` propagation — on AWS resources and in gateway headers. The untagged notebook that produces $1,220 of shadow AI spend and $1,200 of untagged infra spend is the most realistic part of the dataset. Building explicit visibility for untagged spend is not a nice-to-have; it is usually the first finding of a real engagement, and it is the one that gets finance and engineering into the same conversation.

## 6. Deterministic IDs Make Governance Possible

A recommendation that loses its identity when the data refreshes cannot carry a decision. Hashing `rule_type`, `service_name`, and `resource_identifier` into the ID lets ingestion upsert metrics while leaving status and audit untouched. It also makes re-runs comparable and tests exact.

The subtle part is the resolved lifecycle: a recommendation that stops firing must leave the savings total without deleting the decision history, and must restore its previous decision if it fires again. That is a small state machine, and getting it wrong is how FinOps tools silently nag owners who already said no.

## 7. No Double Counting Is a Design Constraint, Not an Arithmetic Check

Rightsizing and Graviton can target the same instance. Caching and context trimming both reduce input tokens. If the engine sums independent estimates, the headline savings number is a lie, and the first owner who notices stops trusting the rest.

The design consequence: overlapping rules must declare `basis = incremental_to:<id>` and compute on the post-change baseline, and tests assert the disjointness invariant. Deciding the split upfront — prefix tokens versus context tokens, rate versus hours — is easier than reconciling after the fact.

## 8. A Demo Needs Ground Truth, Not Just Running Code

A prototype that "runs" does not demonstrate correctness. Planting known inefficiencies in raw rows, publishing the expected recommendation set, and asserting the engine recovers it within tolerance is what turns a demo into evidence. Negative controls (spiky API, multi-step agent, production always-on) are the other half: proving the engine stays quiet when it should is harder and more valuable than proving it fires.
