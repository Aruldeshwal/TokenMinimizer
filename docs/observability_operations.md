# Observability & Operations

The prototype runs on one machine, so "operations" means: know when a run failed, why, and how to recover without corrupting state.

## 1. What Must Be Observable

| Question | Signal |
|---|---|
| Did the last run succeed? | `ingestion_runs` row + `last_run_at` in `/summary` |
| What did it process? | `records_processed_json` per run |
| Did data quality degrade? | `data_quality` counters in the run response |
| Is attribution drifting? | `reconciliation.drift_pct` and `quality` |
| Did a detector silently stop firing? | `recommendations_generated` per rule in the run log |
| Is the API healthy? | `GET /healthz` |
| Did someone decide something? | `decision_audit` |

## 2. Structured Logging

One JSON object per line to stdout. No request bodies, no prompt text, no PII.

```json
{
  "ts": "2026-12-15T10:00:00Z",
  "level": "info",
  "event": "ingest.completed",
  "run_id": "3f1c9a52-7d4e-4c1b-9a3e-6b2f0c8d1e77",
  "duration_ms": 4120,
  "cur_rows": 14400,
  "telemetry_rows": 28800,
  "gateway_rows": 52000,
  "recommendations": 12,
  "rules": { "ai_prompt_caching": 1, "infra_rightsizing": 1, "infra_schedule": 1 },
  "drift_pct": 4.96,
  "quarantined_rows": 0
}
```

### Event names

| Event | Level | When |
|---|---|---|
| `ingest.started` | info | Run begins |
| `ingest.completed` | info | Run succeeds |
| `ingest.failed` | error | Exception, with `error_type` and a stack hash |
| `detector.completed` | debug | Per-rule count and duration |
| `detector.truncated` | warn | Rule hit the 25-item cap |
| `data_quality.flag` | warn | Any non-zero quarantine counter |
| `reconciliation.warning` | warn | Model drift > 5% |
| `reconciliation.critical` | error | Model drift > 15% |
| `decision.recorded` | info | Accept/reject, with `recommendation_id`, `owner`, `decision` |
| `api.error` | error | Unhandled exception, with path and status |

Do not log: request bodies, query strings containing free text, prompt hashes (they are low-risk but unnecessary), database URLs, or the hash salt.

## 3. Run Record

Every run writes one `ingestion_runs` row (`data_schemas.md` §7.3). This is the operational history and the first place to look after a failure.

```sql
SELECT run_id, started_at, status, recommendations_generated, error_message
FROM ingestion_runs
ORDER BY started_at DESC
LIMIT 5;
```

## 4. Metrics (prototype: logs; production: counters)

| Metric | Type | Expected | Alert |
|---|---|---|---|
| `ingest.duration_ms` | histogram | ~4,000 | > 30,000 |
| `ingest.failures_total` | counter | 0 | any increase |
| `ingest.quarantined_rows` | gauge | 0 | > 1% of rows |
| `reconciliation.drift_pct` | gauge | 4.96 | > 15 |
| `reconciliation.shadow_spend_usd` | gauge | 1,220 | increase > 20% week over week |
| `recommendations.active` | gauge | 12 | drop to 0 (detectors broken) |
| `recommendations.by_rule` | gauge | 1–2 per rule | a rule at 0 for two runs |
| `api.request_duration_ms` | histogram | p95 < 200 | p95 > 1,000 |
| `api.errors_total` | counter | 0 | any 5xx |

## 5. Health Check

`GET /healthz` returns:

```json
{ "status": "ok", "version": "0.1.0", "database": "ok", "data_dir_present": true }
```

- `database`: opens a connection and runs `SELECT 1`.
- `data_dir_present`: the configured `DATA_DIR` exists and contains at least one Parquet file per source.
- Returns `503` if the database is unavailable. A missing dataset is not a 503 — the UI should still load and offer `Run analysis`.

## 6. Runbook

| Symptom | Likely cause | Action |
|---|---|---|
| `/ingest/run` returns 409 `run_in_progress` | Previous run crashed before releasing the lock | Wait 15 minutes for stale-lock reclaim, or restart the API process |
| Run completes but 0 recommendations | Empty or mis-windowed data | Check `records_processed`; verify the window overlaps the Parquet dates; check `data_quality` |
| Run fails with a DuckDB error | Corrupt or partially written Parquet | Regenerate with `make data`; the generator writes atomically |
| `/summary` totals are zero but recommendations exist | Summary read before a run committed | Re-run; check `ingestion_runs.status` |
| `drift_pct` above 15% | Price book stale, gateway gap, or untagged models | Inspect `/reconciliation` by model; refresh the price book; check for direct SDK callers |
| Recommendations disappear after a re-run | Rule thresholds or data changed | Check `resolved` count in the response; inspect the last run's `rules` counts |
| UI shows stale numbers | API restarted with a different DB path | Check `DATABASE_URL`; confirm the file in `state/` |
| Port 8000 or 3000 in use | Another process | `netstat -ano | findstr :8000` (Windows), stop it or set a different port in `make api` |
| `npm run build` fails on types | API response shape changed | Regenerate `types/finops.ts` from `api_contract.md`; do not cast to `any` |
| Accept returns 409 | Recommendation is `resolved` | Refresh; a resolved item cannot be decided |

## 7. Recovery Procedures

### Reset state only (keep data)

```bash
make reset CONFIRM=1     # deletes state/*.db
make api                 # recreates tables on startup
# then re-run ingestion to repopulate recommendations
```

### Reset data (keep state)

```bash
rm -rf data/ && make data
# re-run ingestion; IDs stay stable, decisions are preserved
```

### Full reset (demo clean slate)

```bash
make reset CONFIRM=1 && rm -rf data/ && make demo
```

### Stuck lock

Restart the API. Locks are in-process plus a DB check; a restart clears the in-process half and the 15-minute stale rule clears the rest.

## 8. Performance Budgets

| Operation | Budget | Measured on |
|---|---|---|
| Full ingestion + 11 detectors | 10 s | Reference dataset, laptop-class CPU |
| `/summary` (warm) | 200 ms | SQLite, 12 recommendations |
| `/recommendations` (warm) | 150 ms | 12 rows |
| `/recommendations/{id}/decision` | 100 ms | Single row update + audit insert |
| Frontend first paint | 1.5 s | Local dev server |
| Memory during ingestion | 512 MB | `tracemalloc` peak |

Exceeding a budget is a defect, not a tuning opportunity, because the demo must run on an unfamiliar machine.

## 9. Backup and Portability

- The entire demo state is `data/` plus `state/finops.db`. Copy both to reproduce a session.
- `data/` is regenerable from `seed=42`; the DB is not, because it holds decisions. Back up `state/` before experimenting.
- Never commit either directory.

## 10. Production Additions (not built)

| Need | Approach |
|---|---|
| Alerting | CloudWatch alarms on the metrics in §4; PagerDuty for `ingest.failed` and drift > 15% |
| Tracing | OpenTelemetry spans per run and per detector |
| Audit export | Nightly export of `decision_audit` to immutable S3 with object lock |
| Cost of the tool | Tag the engine's own resources and include them in the dashboard |
| Retention | 13 months of marts, forever for audit (`security_governance.md` §8) |
