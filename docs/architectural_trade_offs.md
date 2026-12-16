# Architectural Trade-Offs

Every choice below costs something. This document states what was chosen, what was given up, why the trade was worth it for this assignment, and what would make us revisit it. The ADRs in `architecture_decision_records.md` record the formal decisions; this is the reasoning behind them and the alternatives that were considered.

## Summary

| # | Decision | Chosen | Given up | Revisit when |
|---|---|---|---|---|
| 1 | Analytical engine | Local Parquet + DuckDB | Live S3/Athena demonstration | Real account data is available (Phase 1) |
| 2 | Detection method | Statistical rules + confidence | Pattern discovery beyond the catalog | Decision history is large enough to learn from |
| 3 | AI cost attribution | Gateway-authoritative + CUR reconciliation | Simplicity of a single source | Never — drift visibility is the point |
| 4 | Caching detection | Exact prefix hash | Semantic duplicates | Phase 2 with an evaluation harness |
| 5 | Execution model | Advisory only | Closed-loop automation | A track record of validated savings exists |
| 6 | State store | SQLite via SQLAlchemy | Concurrent writers, HA | Multi-user or scheduled concurrent jobs |
| 7 | Identity | Owner in request body | Real access control | Before any multi-team deployment |
| 8 | Demo data | Synthetic, deterministic, planted truth | Realistic noise and seasonality | Phase 1 |
| 9 | Frontend | Next.js + TS + Tailwind + Recharts | Build time, two processes | Never for this product |
| 10 | Rule coverage | 11 rules, 8 required / 3 stretch | Depth per rule | Time allows deeper P1 logic |
| 11 | Ranking | Savings × confidence × impact | Simple "sort by dollars" intuition | Never — it is the product's core judgement |
| 12 | Confidence | Calibrated heuristic | Statistical guarantees | Backtest against realized savings (Phase 2) |
| 13 | Pricing | Versioned static price book | Live AWS Price List API | Phase 1 scheduled refresh |
| 14 | Time window | 30 days, fixed | Seasonality, month-to-date views | Phase 2 |

---

## 1. Local Parquet + DuckDB vs Live S3 + Athena

**Choice.** Local Parquet queried by DuckDB.

**Benefit.** Zero cloud spend, deterministic behaviour, no credentials, sub-second joins, instant reproducibility for an evaluator on any laptop.

**Cost.** The prototype does not demonstrate IAM role assumption, S3 event notifications, or Athena partition management. A reviewer must take the production mapping on trust — so it is documented in `system_architecture.md` §6 and `roadmap.md` Phase 1.

**Why.** The evaluation asks whether the recommendation logic is sound, not whether the candidate can configure Athena. A demo that fails because of an expired AWS credential proves nothing about the product.

**Revisit.** First thing in Phase 1. DuckDB can read `s3://` directly, so the loader change is configuration plus credentials, not a rewrite.

---

## 2. Rule-Based Detectors vs Machine Learning

**Choice.** Explicit statistical rules with documented thresholds and a confidence formula.

**Benefit.** Explainability on day one; no labelled training data required; every recommendation has a rationale the owner can verify; deterministic tests.

**Cost.** Thresholds are priors. A workload tier that behaves unusually may be missed or over-flagged until thresholds are tuned. The system cannot discover an inefficiency pattern not in the catalog.

**Why.** There is no history of accepted recommendations to learn from, and an opaque model would defeat the product's purpose. Engineers reject recommendations they cannot reason about.

**Revisit.** When there are hundreds of decisions with outcomes. Even then, the learned component should adjust thresholds or rank candidates, not replace the rule-level evidence.

---

## 3. Gateway-Authoritative Attribution + Reconciliation vs Proportional Allocation

**Choice.** Price every gateway request; reconcile against CUR; allocate drift; isolate shadow spend.

**Benefit.** Per-application cost reflects real token economics (input, output, cache read, cache write). Recommendations are computed on the same basis the gateway can explain. Drift is a visible data-quality signal.

**Cost.** A price book must be maintained, and the arithmetic is more involved than multiplying by a token share. Untagged gateway rows and shadow spend are separate buckets the UI must explain.

**Why.** Proportional allocation can tell you which app uses more tokens; it cannot tell you what caching would save, because it does not distinguish cache-read tokens from input tokens. Since prompt caching is the flagship AI recommendation, proportional allocation cannot support the product's core value.

**Revisit.** Never. Drift visibility is worth the complexity; if anything, production should add per-account and per-region reconciliation.

---

## 4. Exact Prompt Hash vs Semantic Cache Detection

**Choice.** Exact prefix hash (salted SHA-256, truncated) for caching candidates.

**Benefit.** Deterministic, fast, and privacy-preserving. No embedding model in the ingestion path.

**Cost.** Underestimates caching opportunities where prompts are paraphrased but semantically identical. The demo cannot claim semantic caching.

**Why.** Semantic caching needs an embedding model, a similarity threshold, and a quality evaluation to avoid false cache hits. That is a Phase 2 feature with its own validation plan.

**Revisit.** Phase 2, with a sampled human review before recommending.

---

## 5. Advisory-Only vs Automated Remediation

**Choice.** Acceptance creates an approved change record and an audit row; no AWS mutation.

**Benefit.** Zero risk of an automated outage; minimal IAM surface; the demo is safe to run; the governance story is stronger.

**Cost.** The loop is not closed automatically. Time-to-savings depends on a human executing the change. A reviewer could ask "where is the automation?" — the answer is in `roadmap.md` Phase 3.

**Why.** The assignment explicitly asks for owners to accept or reject with a clear understanding of the trade-off. That framing is advisory by nature. A tool that can terminate instances without review is a liability, and engineering teams will not grant it credentials.

**Revisit.** After the advisory phase produces accepted recommendations with measured follow-through.

---

## 6. SQLite vs PostgreSQL

**Choice.** SQLite by default through SQLAlchemy, keeping everything PostgreSQL-compatible.

**Benefit.** Zero-configuration demo on any laptop. No container runtime required.

**Cost.** Single writer, no network concurrency, no built-in backup tooling. Acceptable because ingestion is serialized by a run lock and decisions are rare.

**Why.** Evaluation friction is real. A demo that starts with `docker compose up` has one more way to fail.

**Revisit.** When scheduled ingestion runs concurrently with the API, or when more than one user writes decisions.

---

## 7. Single-User Local vs Authentication and RBAC

**Choice.** No auth; owner supplied in the decision body; RBAC documented for production.

**Benefit.** Saves build time and removes a class of demo failures.

**Cost.** The audit trail records an unverified actor. A reviewer must accept that the production RBAC table in `security_governance.md` §5.1 is a design, not running code.

**Why.** The assignment evaluates the recommendation system and governance loop, not identity plumbing. Auth without an identity provider is security theatre.

**Revisit.** Before any multi-team deployment or any integration with a real ticketing system.

---

## 8. Synthetic Data vs Real CUR Sample

**Choice.** Deterministic synthetic dataset with planted inefficiencies, documented truth table, fixed seed.

**Benefit.** Ground truth exists for tests and demos; no sensitive billing data; reproducible anywhere; specific edge cases (spiky workloads, retry storms, shadow AI) can be planted deliberately.

**Cost.** Results are illustrative, not evidence of real-world accuracy. A reviewer could reasonably ask how the engine behaves on real data with poor tagging and gateway gaps.

**Why.** Real CUR and gateway logs cannot be shared, and without ground truth the tests would only prove the engine runs, not that it is right. `difficulties_mitigations.md` and `validation_plan.md` state the limitations plainly.

**Revisit.** Phase 1, starting with a single real account and a tuning period for thresholds.

---

## 9. Next.js + TypeScript vs a Simpler Frontend

**Choice.** Next.js App Router, TypeScript strict, Tailwind, Recharts.

**Benefit.** The dashboard looks credible, the drawer interaction is clean, and typed API contracts catch drift.

**Cost.** Two processes, a `node_modules` install, and more build time than a static page.

**Why.** The five-minute recording is a graded deliverable. A single-page analytical workspace with a proper drawer is what makes the governance story legible.

**Revisit.** Never for this product. If build time were a problem, a Vite SPA would be the fallback, not a template library.

---

## 10. Eleven Rules vs Fewer, Deeper Rules

**Choice.** Eleven rules: eight required for the demo, three that complete the assignment's action list.

**Benefit.** Full coverage of every action named in the brief. A reviewer cannot say "you missed consolidation" or "you missed provisioned throughput".

**Cost.** Three rules are stretch and may ship with simpler target selection than the P0 set. Consolidation in particular assumes homogeneous groups and does not consider data gravity.

**Why.** The brief lists the actions explicitly. Missing actions look like missing understanding. Marking them P1 keeps the demo safe if time runs short.

**Revisit.** After the demo; add depth to consolidation (network/data gravity) and provisioned throughput (multi-model sharing of Model Units).

---

## 11. Priority Score vs Sorting by Savings

**Choice.** `savings × confidence/100 × impact multiplier`.

**Benefit.** Pushes risky or weakly evidenced savings down the list. Surfaces quick wins like scheduling and caching first.

**Cost.** A large, high-impact saving can rank below a smaller, safe one. Someone who wants the biggest number first can sort by savings.

**Why.** Raw savings ordering puts "downsize this spiky production database based on ten days of data" at the top, which erodes trust after one bad recommendation. The weights are simple and visible, and the UI offers alternative sorts.

**Revisit.** Never without user research; the formula is the product's judgement made explicit.

---

## 12. Heuristic Confidence vs Statistical Guarantees

**Choice.** Base confidence per rule, scaled by observation window and stability, capped by attribution drift.

**Benefit.** Transparent, tunable, works with no outcome history.

**Cost.** A 92% confidence is a calibrated judgement, not "92% of the time this works". The one-page document and demo script say so explicitly.

**Why.** The alternative — no confidence score — is worse: it hides uncertainty. A true statistical calibration requires realized outcomes.

**Revisit.** Phase 2 realized-savings tracking, which allows backtesting confidence against outcomes.

---

## 13. Static Price Book vs Live AWS Price List API

**Choice.** Versioned CSV price books generated with the dataset.

**Benefit.** Deterministic costs and tests; no network dependency; the price book is reviewable in git.

**Cost.** Prices can go stale; staleness shows up as reconciliation drift, which is at least visible.

**Why.** A live pricing API adds credentials and non-determinism to every test.

**Revisit.** Phase 1 scheduled refresh with the version recorded per run.

---

## 14. Fixed 30-Day Window vs Flexible Windows

**Choice.** One 30-day window, normalizing shorter data via `scale = 30 / observed_days`.

**Benefit.** Simple, comparable numbers across runs and services.

**Cost.** No seasonality, no month-to-date view, no before/after comparison in the prototype.

**Why.** The assignment is about the recommendation logic, not reporting flexibility. `window_days` is already a parameter on `/ingest/run`, so the door is open.

**Revisit.** Phase 2 with realized-savings tracking.
