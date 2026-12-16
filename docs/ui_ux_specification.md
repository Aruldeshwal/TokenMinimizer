# UI & UX Specification

## 1. Design Philosophy

- **Three-second scan.** A FinOps lead must read dollar impact, latency/quality risk, and confidence from a single table row without opening anything.
- **Evidence-first governance.** Accept is never a blind click. Opening a row reveals the before/after numbers, the rationale, the confidence derivation, and the audit history.
- **One workspace, no navigation maze.** A single analytical page. Filters and a drawer do the work that tabs would otherwise do.
- **Honest numbers.** Rejected items stay visible. Reconciliation drift and shadow spend are shown, not hidden.

## 2. Layout — Single-Page Analytical Workspace

```
+----------------------------------------------------------------------------------+
| TokenMinimizer   [Billing window: Nov 1-30, 2026 · CUR 2.0 + OTEL + Gateway]      |
|                                        [Reconciliation: OK · 4.96% drift] [Re-run]|
+----------------------------------------------------------------------------------+
| Total monthly spend | Identified savings | AI waste rate | Accepted savings       |
| $64,200.00          | $18,450.00         | 31.4%        | $4,200.00              |
| 64% infra / 36% AI  | 28.7% of spend     | $7,284.80/mo | 9 pending · 1 rejected |
+----------------------------------------------------------------------------------+
| Spend vs projected by service (stacked bar)  | Savings by rule (horizontal bar)    |
+----------------------------------------------------------------------------------+
| [All] [AI workloads] [Infrastructure]   Status: [All v]   Search: [__________]    |
+----------------------------------------------------------------------------------+
| Service / Resource | Recommendation | Savings | Impact | Confidence | Status       |
| ... 12 rows, sorted by priority score ...                                         |
+----------------------------------------------------------------------------------+
```

### 2.1 Header Bar

| Element | Behaviour |
|---|---|
| Product mark | `TokenMinimizer` + subtitle `Cloud & AI FinOps` |
| Window pill | Shows the actual window returned by `/summary`, not a hardcoded string |
| Reconciliation chip | `OK` (green, drift ≤ 5%), `Warning` (amber, 5–15%), `Critical` (red, > 15%). Tooltip shows CUR vs gateway totals and shadow spend. Click opens `/reconciliation` detail in a modal. |
| `Re-run analysis` | Calls `POST /ingest/run`. Button enters a spinner state and is disabled while running. On success, all queries refetch and a toast reports `12 recommendations · $18,450 identified`. On failure, a red toast shows the error `detail`. |
| Last run | Relative timestamp (`Last run 3 min ago`) with absolute time on hover |

### 2.2 Executive KPI Strip

Four cards, each with a value, a unit-aware sub-label, and a tooltip defining the metric exactly as in `scoring_model.md` §5.

| Card | Value | Sub-label | Tooltip |
|---|---|---|---|
| Total monthly spend | `$64,200.00` | `64% infra · 36% AI` | Sum of CUR operating spend over the window, normalized to 30 days |
| Identified monthly savings | `$18,450.00` | `28.7% of spend · 9 pending · 2 accepted · 1 rejected` | Sum of every active recommendation, including rejected items |
| AI token waste rate | `31.4%` | `$7,284.80/mo in retries + uncached repeats` | Waste-only rules; excludes routing, batching, context trimming |
| Accepted savings | `$4,200.00` | `2 accepted` | Sum of accepted recommendations |

Cards must be driven by `/summary`; no hardcoded values. Loading state: skeleton blocks. Error state: card shows `—` with a retry link.

### 2.3 Visualization Row

**Left — Spend vs projected by service (stacked or grouped bar).**

- X axis: service (`checkout-api`, `rag-support-bot`, `doc-summarizer`, `nightly-etl`, `unattributed`).
- Two series per service: current spend, projected spend after all *pending + accepted* recommendations.
- Projected = `current − savings` per service, floored at 0.
- Tooltip: current, projected, delta, recommendation count.
- `unattributed` is visually distinct (hatched/grey) and labelled `Untagged / shadow AI`.

**Right — Savings by rule (horizontal bar).**

- Y axis: rule display names, sorted by savings descending.
- Bar colour: AI rules in the AI accent colour, infra rules in the infra accent colour.
- Tooltip: savings, count, and the rule's one-line purpose.
- Empty state: `No recommendations in this window.`

Both charts must be responsive and render without layout shift (fixed min-height).

### 2.4 Ranked Recommendations Table

**Filter controls**

| Control | Values | Behaviour |
|---|---|---|
| Category pills | `All`, `AI workloads`, `Infrastructure` | Maps to `category=ai|infra` |
| Status dropdown | `All`, `Pending`, `Accepted`, `Rejected`, `Resolved` | Maps to `status` |
| Impact dropdown | `All`, `Low`, `Medium`, `High` | Maps to `impact` |
| Search | free text | Debounced 250 ms, filters on `service_name` client-side over the fetched page |
| Sort | `Priority` (default), `Savings`, `Confidence`, `Impact` | Maps to `sort` |

Filters combine with AND. A filter state is reflected in the URL query string so a demo link reproduces the view.

**Columns**

| Column | Content | Rules |
|---|---|---|
| Service / Resource | Service badge + truncated `resource_identifier` (full value on hover) | Clicking the badge filters to that service |
| Recommendation | Title + rule tag chip (e.g. `ai_prompt_caching`) | Title max 2 lines, ellipsis |
| Est. monthly savings | `$4,820.50` in bold, success colour | Right-aligned, tabular numerals |
| Perf / quality impact | Badge `Low risk` / `Medium risk` / `High risk` | Green / amber / red; tooltip shows `impact_summary` |
| Confidence | Progress bar + `92%` | Bar colour follows impact-independent scale: ≥85 green, 70–84 amber, <70 red |
| Status | Pill `Pending` / `Accepted` / `Rejected` / `Resolved` | Neutral / green / grey / muted |

Row states:

- Hover: subtle background, cursor pointer.
- Focus: visible focus ring (keyboard accessible).
- `resolved`: 60% opacity, excluded from totals.
- Sorted by `priority_score` descending by default; the savings column header shows the active sort direction.

### 2.5 Trade-Off & Evidence Drawer

Right-hand slide-over, 480–560 px, opened by clicking a row. Closes on `Esc`, backdrop click, or the close button. Focus is trapped while open and returned to the row on close.

**Sections**

1. **Header** — title, rule tag, service badge, priority score, status pill.
2. **Trade-off summary** — three compact blocks: `Saves $X/mo`, `Impact: Medium`, `Confidence: 84%`.
3. **Before vs after table**

   | Metric | Current | After change |
   |---|---|---|
   | Monthly cost | `$3,240.00` | `$1,620.00` |
   | p95 CPU | `14%` | `28%` |
   | p95 memory | `30%` | `60%` |
   | p95 latency | `—` | `—` |
   | Confidence | — | `84%` |

   The rows rendered depend on the rule; the mapping lives in `frontend/lib/evidenceRows.ts` and is driven by `rule_type` plus `evidence` keys. Unknown keys are ignored; missing keys render `—`.

4. **Rationale** — the plain-English `rationale` string in a callout.
5. **Evidence** — the full `evidence` object as a definition list, with currency and percentage formatting by key suffix (`_usd`, `_cost`, `_pct`).
6. **Confidence breakdown** — base, window factor, stability factor, caps applied (from `evidence.confidence_breakdown` when present).
7. **Audit history** — chronological decisions with owner, note, and timestamp. Empty state: `No decisions yet.`
8. **Decision footer** — sticky at the bottom:
   - Text input `Owner note (optional)`, max 500 chars, character counter.
   - Primary button `Accept recommendation`.
   - Secondary outline button `Reject`.
   - Both disabled while the request is in flight; on success the drawer stays open, the status pill updates, the KPI strip refetches, and a toast confirms `Accepted · $4,820.50/mo added to accepted savings`.
   - On `409 recommendation_resolved`, the drawer shows an inline error and refreshes the recommendation.

### 2.6 Empty, Loading, and Error States

| State | Behaviour |
|---|---|
| No data ingested yet | Full-page empty state: `No analysis yet` + `Run analysis` button + short explanation of the three inputs |
| No recommendations match filters | Table area shows `No recommendations match these filters` + `Clear filters` |
| Ingestion in progress | Header button spinner; KPI and table keep previous data with a `Refreshing…` pill |
| API unreachable | Banner `Cannot reach the analysis API` with the base URL and a retry button |
| Partial data quality warnings | Amber banner listing counts (`1 model with >5% drift`, `$310 untagged CUR spend`) with a link to reconciliation detail |

## 3. Interaction Details

- **Optimistic update is not used.** Decisions wait for the server response so the audit trail and KPI cannot disagree.
- **Refetch policy:** `/summary` and `/recommendations` refetch after any decision and after a successful ingestion run. No polling.
- **Numbers:** currency `$12,450.00`; percentages one decimal; confidence integer with `%`; large numbers always grouped with commas.
- **Dates:** window shown as `Nov 1–30, 2026`; audit timestamps as `15 Dec 2026, 10:15 UTC`.
- **Keyboard:** `j`/`k` move row focus, `Enter` opens the drawer, `Esc` closes it, `a`/`r` accept/reject when the drawer is open and focus is not in the note field.

## 4. Visual System

| Token | Value |
|---|---|
| Background | `#0B0F14` (dark) with `#F7F8FA` light variant |
| Surface | `#111823` / white |
| Border | `rgba(255,255,255,0.08)` / `#E5E7EB` |
| Text primary | `#E6EDF5` / `#0F172A` |
| Text muted | `#8B9BB0` / `#64748B` |
| Success / savings | `#2FBF71` |
| Warning | `#E0A100` |
| Danger | `#E5484D` |
| AI accent | `#7C5CFF` |
| Infra accent | `#2AA1AF` |
| Font | Inter (UI), JetBrains Mono (IDs, hashes, token counts) |
| Radius | 10 px cards, 6 px badges |
| Spacing scale | 4 / 8 / 12 / 16 / 24 / 32 |

The dashboard ships dark-first (a demo reads better on video) with a light variant behind a toggle. Both must pass WCAG AA contrast for text.

## 5. Component Inventory

| Component | File | Responsibility |
|---|---|---|
| `KpiStrip` | `components/KpiStrip.tsx` | Four KPI cards from `/summary` |
| `SpendChart` | `components/SpendChart.tsx` | Current vs projected by service |
| `SavingsByRuleChart` | `components/SavingsByRuleChart.tsx` | Horizontal bars per rule |
| `RecommendationTable` | `components/RecommendationTable.tsx` | Sorting, rows, badges |
| `FilterBar` | `components/FilterBar.tsx` | Category pills, status, impact, search |
| `TradeoffDrawer` | `components/TradeoffDrawer.tsx` | Evidence, decision footer, audit |
| `ConfidenceBar` | `components/ConfidenceBar.tsx` | Shared confidence visual |
| `ImpactBadge` | `components/ImpactBadge.tsx` | Shared risk badge |
| `StatusPill` | `components/StatusPill.tsx` | Shared status pill |
| `ReconciliationChip` | `components/ReconciliationChip.tsx` | Drift indicator + modal |
| `Toast` | `components/Toast.tsx` | Success/error notifications |

All components receive typed props from `src/types/finops.ts`. No component fetches directly except the page-level server component and the drawer's decision mutation.

## 6. Accessibility

- Every interactive element reachable by keyboard; visible focus ring; drawer focus trap.
- Colour is never the only signal: impact and status badges carry text.
- Charts have accessible summaries (`aria-label` with totals) and a data table fallback behind a "View as table" toggle.
- Motion respects `prefers-reduced-motion`.

## 7. Test Hooks

Stable `data-testid` attributes for the demo and E2E tests:

| Test ID | Element |
|---|---|
| `kpi-total-spend` | Total spend value |
| `kpi-identified-savings` | Identified savings value |
| `kpi-ai-waste` | AI waste rate value |
| `kpi-accepted-savings` | Accepted savings value |
| `filter-category-ai` / `filter-category-infra` | Category pills |
| `filter-status` | Status dropdown |
| `table-row-{id}` | Recommendation row |
| `drawer` | Drawer container |
| `drawer-accept` / `drawer-reject` | Decision buttons |
| `drawer-note` | Owner note input |
| `toast` | Toast container |
| `reconciliation-chip` | Header drift chip |
| `run-analysis` | Re-run button |

## 8. Demo-Critical Details

These are the details that make a five-minute recording look finished:

1. The first row is the $4,820.50 prompt-caching recommendation with a green `92%` confidence bar.
2. Opening it shows `current $11,200 → projected $6,379.50`, the 2,410-token prefix, and the 89.1% repeat rate.
3. Accepting it changes `Accepted savings` from `$4,200.00` to `$9,020.50` and the status pill without a page reload.
4. The rejected model-routing row is still visible with a note explaining the quality concern — this is the governance story.
5. The reconciliation chip reads `OK · 4.96% drift` and the modal explains the $1,220 shadow spend.
