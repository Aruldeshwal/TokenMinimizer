"""DuckDB warehouse ingestion, normalization, quarantine, and mart construction."""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import duckdb
from pydantic import BaseModel

from backend.engine.attribution import (
    IngestError,
    PriceBooks,
    ReconciliationSummary,
    load_reference_tables,
    price_requests,
    reconcile,
    round_half_up,
)

logger = logging.getLogger(__name__)

OPERATING_LINE_ITEM_TYPES = (
    "Usage",
    "SavingsPlanCoveredUsage",
    "SavingsPlanRecurringFee",
    "RIFee",
    "DiscountedUsage",
    "Fee",
)


class RecordsProcessed(BaseModel):
    """Row counts ingested from each source Parquet file."""

    cur_rows: int
    telemetry_rows: int
    ai_gateway_rows: int


class DataQualityFlags(BaseModel):
    """Quarantine and data-quality counters emitted by an ingestion run."""

    quarantined_cur_rows: int
    unpriced_requests: int
    unattributed_gateway_rows: int
    insufficient_history_resources: int
    reconciliation_warnings: int
    orphan_telemetry_resources: int
    untagged_cur_spend_usd: float


class IngestResult(BaseModel):
    """Typed output of building the analytical warehouse from Parquet sources."""

    window_start: datetime
    window_end: datetime
    window_days: int
    observed_days: int
    duration_ms: int
    records_processed: RecordsProcessed
    infra_spend: float
    ai_spend: float
    total_spend: float
    reconciliation: ReconciliationSummary
    data_quality: DataQualityFlags
    price_books: PriceBooks


def _resolve_window(
    con: duckdb.DuckDBPyConnection,
    cur_path: Path,
    window_days: int,
    window_start: datetime | None,
    window_end: datetime | None,
) -> tuple[datetime, datetime]:
    """Determine UTC window bounds from explicit args or the latest CUR timestamp."""
    if window_start is not None and window_end is not None:
        return window_start.astimezone(UTC), window_end.astimezone(UTC)

    row = con.execute(
        "SELECT MAX(TRY_CAST(line_item_usage_start_date AS TIMESTAMPTZ)) FROM read_parquet(?)",
        [str(cur_path)],
    ).fetchone()
    if row is None or row[0] is None:
        raise IngestError("CUR Parquet contains no valid usage timestamps.")

    max_ts = row[0]
    if max_ts.tzinfo is None:
        max_ts = max_ts.replace(tzinfo=UTC)
    max_date = max_ts.astimezone(UTC).date()
    end_dt = (
        window_end.astimezone(UTC)
        if window_end is not None
        else datetime(max_date.year, max_date.month, max_date.day, 23, 59, 59, tzinfo=UTC)
    )
    start_date = end_dt.date() - timedelta(days=window_days - 1)
    start_dt = (
        window_start.astimezone(UTC)
        if window_start is not None
        else datetime(start_date.year, start_date.month, start_date.day, 0, 0, 0, tzinfo=UTC)
    )
    return start_dt, end_dt


def build_warehouse(
    con: duckdb.DuckDBPyConnection,
    data_dir: Path,
    window_days: int = 30,
    window_start: datetime | None = None,
    window_end: datetime | None = None,
) -> IngestResult:
    """Read Parquet and CSV sources in DuckDB and replace all staging and mart tables."""
    t0 = time.perf_counter()
    if window_days < 1:
        raise IngestError(f"window_days must be >= 1, got {window_days}")

    cur_path = data_dir / "cur" / "cur_export.parquet"
    tel_path = data_dir / "telemetry" / "telemetry_hourly.parquet"
    gw_path = data_dir / "ai_gateway" / "gateway_requests.parquet"
    for path in (cur_path, tel_path, gw_path):
        if not path.is_file():
            raise IngestError(f"Missing source Parquet file: {path}")

    try:
        price_books = load_reference_tables(con, data_dir)
        win_start, win_end = _resolve_window(con, cur_path, window_days, window_start, window_end)

        # Stage raw CUR and compute quarantine counters without materializing in pandas
        con.execute(
            """
            CREATE OR REPLACE TEMP TABLE _cur_inspected AS
            SELECT
                bill_payer_account_id,
                line_item_usage_account_id,
                line_item_line_item_type,
                TRY_CAST(line_item_usage_start_date AS TIMESTAMPTZ) AS start_ts,
                TRY_CAST(line_item_usage_end_date AS TIMESTAMPTZ) AS end_ts,
                line_item_product_code,
                line_item_usage_type,
                line_item_operation,
                line_item_resource_id,
                CAST(line_item_usage_amount AS DOUBLE) AS line_item_usage_amount,
                pricing_unit,
                CAST(line_item_unblended_cost AS DOUBLE) AS line_item_unblended_cost,
                line_item_currency_code,
                CAST(savings_plan_savings_plan_effective_cost AS DOUBLE)
                    AS savings_plan_savings_plan_effective_cost,
                savings_plan_savings_plan_arn,
                CAST(savings_plan_total_commitment_to_date AS DOUBLE)
                    AS savings_plan_total_commitment_to_date,
                CAST(savings_plan_used_commitment AS DOUBLE) AS savings_plan_used_commitment,
                pricing_term,
                product_instance_type,
                product_region,
                product_operating_system,
                resource_tags_user_app,
                resource_tags_user_env,
                resource_tags_user_team,
                resource_tags_user_cost_center,
                resource_tags_user_arch_compatible,
                COALESCE(
                    CAST(savings_plan_savings_plan_effective_cost AS DOUBLE),
                    CAST(line_item_unblended_cost AS DOUBLE)
                ) AS effective_cost,
                (
                    TRY_CAST(line_item_usage_start_date AS TIMESTAMPTZ) IS NULL
                    OR TRY_CAST(line_item_usage_end_date AS TIMESTAMPTZ) IS NULL
                    OR (
                        line_item_line_item_type IN (
                            'Usage', 'SavingsPlanCoveredUsage', 'SavingsPlanRecurringFee',
                            'RIFee', 'DiscountedUsage', 'Fee'
                        )
                        AND (
                            (
                                line_item_resource_id IS NULL
                                AND line_item_product_code IN ('AmazonEC2', 'AmazonRDS')
                            )
                            OR COALESCE(
                                CAST(savings_plan_savings_plan_effective_cost AS DOUBLE),
                                CAST(line_item_unblended_cost AS DOUBLE)
                            ) < 0.0
                            OR CAST(line_item_unblended_cost AS DOUBLE) < 0.0
                        )
                    )
                ) AS is_quarantined
            FROM read_parquet(?)
            """,
            [str(cur_path)],
        )

        quarantined_cur_rows = int(
            con.execute(
                """
                SELECT COUNT(*)
                FROM _cur_inspected
                WHERE is_quarantined
                  AND (start_ts IS NULL OR (start_ts >= ? AND start_ts <= ?))
                """,
                [win_start, win_end],
            ).fetchone()[0]
        )

        con.execute(
            """
            CREATE OR REPLACE TABLE stg_cur AS
            SELECT
                bill_payer_account_id,
                line_item_usage_account_id,
                line_item_line_item_type,
                start_ts AS line_item_usage_start_date,
                end_ts AS line_item_usage_end_date,
                CAST(timezone('UTC', start_ts) AS DATE) AS usage_date,
                date_trunc('hour', timezone('UTC', start_ts)) AS usage_hour,
                line_item_product_code,
                line_item_usage_type,
                line_item_operation,
                line_item_resource_id,
                line_item_usage_amount,
                pricing_unit,
                line_item_unblended_cost,
                line_item_currency_code,
                savings_plan_savings_plan_effective_cost,
                savings_plan_savings_plan_arn,
                savings_plan_total_commitment_to_date,
                savings_plan_used_commitment,
                effective_cost,
                pricing_term,
                product_instance_type,
                product_region,
                product_operating_system,
                COALESCE(resource_tags_user_app, 'unattributed') AS tag_app,
                resource_tags_user_app AS raw_tag_app,
                resource_tags_user_env AS tag_env,
                resource_tags_user_team AS tag_team,
                resource_tags_user_cost_center AS tag_cost_center,
                resource_tags_user_arch_compatible AS arch_compatible,
                (line_item_product_code = 'AmazonBedrock') AS is_ai,
                (line_item_line_item_type = 'Usage') AS is_uncovered,
                (
                    line_item_line_item_type IN (
                        'SavingsPlanCoveredUsage',
                        'SavingsPlanRecurringFee',
                        'DiscountedUsage',
                        'RIFee'
                    )
                ) AS is_covered,
                CASE
                    WHEN line_item_product_code = 'AmazonBedrock'
                        THEN regexp_replace(line_item_usage_type, '^[A-Z0-9]+-[A-Za-z]+-', '')
                    ELSE NULL
                END AS bedrock_model_id
            FROM _cur_inspected
            WHERE NOT is_quarantined
              AND line_item_line_item_type IN (
                  'Usage', 'SavingsPlanCoveredUsage', 'SavingsPlanRecurringFee',
                  'RIFee', 'DiscountedUsage', 'Fee'
              )
              AND start_ts >= ?
              AND start_ts <= ?
            """,
            [win_start, win_end],
        )

        # Stage telemetry
        con.execute(
            """
            CREATE OR REPLACE TABLE stg_telemetry AS
            SELECT
                TRY_CAST(timestamp_utc AS TIMESTAMPTZ) AS timestamp_utc,
                CAST(timezone('UTC', TRY_CAST(timestamp_utc AS TIMESTAMPTZ)) AS DATE) AS usage_date,
                date_trunc('hour', timezone('UTC', TRY_CAST(timestamp_utc AS TIMESTAMPTZ)))
                    AS usage_hour,
                resource_id,
                COALESCE(service_name, 'unattributed') AS service_name,
                service_name AS raw_service_name,
                env,
                metric,
                CAST(value AS DOUBLE) AS value,
                unit
            FROM read_parquet(?)
            WHERE TRY_CAST(timestamp_utc AS TIMESTAMPTZ) >= ?
              AND TRY_CAST(timestamp_utc AS TIMESTAMPTZ) <= ?
            """,
            [str(tel_path), win_start, win_end],
        )

        # Stage gateway requests and price them via attribution.price_requests
        con.execute(
            """
            CREATE OR REPLACE TEMP TABLE stg_ai_requests_raw AS
            SELECT
                request_id,
                trace_id,
                session_id,
                TRY_CAST(timestamp_utc AS TIMESTAMPTZ) AS timestamp_utc,
                tag_app,
                tag_env,
                team,
                provider,
                model_id,
                input_tokens,
                prefix_tokens,
                context_tokens,
                output_tokens,
                cache_read_tokens,
                cache_write_tokens,
                prompt_hash,
                prompt_prefix_hash,
                latency_ms,
                ttft_ms,
                status_code,
                retry_attempt,
                agent_step_index,
                is_stream,
                traffic_class,
                task_class,
                max_tokens,
                temperature
            FROM read_parquet(?)
            WHERE TRY_CAST(timestamp_utc AS TIMESTAMPTZ) >= ?
              AND TRY_CAST(timestamp_utc AS TIMESTAMPTZ) <= ?
            """,
            [str(gw_path), win_start, win_end],
        )

        unpriced_requests = int(
            con.execute(
                """
                SELECT COUNT(*)
                FROM stg_ai_requests_raw AS raw
                LEFT JOIN ref_model_pricing AS mp
                    ON raw.model_id = mp.model_id
                WHERE mp.model_id IS NULL
                """
            ).fetchone()[0]
        )

        price_requests(con)

        # Build mart_resource_daily
        con.execute(
            """
            CREATE OR REPLACE TABLE mart_resource_daily AS
            WITH cur_daily AS (
                SELECT
                    usage_date,
                    line_item_resource_id AS resource_id,
                    ANY_VALUE(tag_app) AS service_name,
                    ANY_VALUE(tag_env) AS env,
                    ANY_VALUE(line_item_product_code) AS line_item_product_code,
                    ANY_VALUE(product_instance_type) AS product_instance_type,
                    ANY_VALUE(pricing_term) AS pricing_term,
                    ANY_VALUE(arch_compatible) AS arch_compatible,
                    SUM(effective_cost) AS daily_cost
                FROM stg_cur
                WHERE NOT is_ai
                  AND line_item_resource_id IS NOT NULL
                GROUP BY usage_date, line_item_resource_id
            ),
            tel_daily AS (
                SELECT
                    usage_date,
                    resource_id,
                    quantile_cont(value, 0.50)
                        FILTER (WHERE metric = 'cpu_utilization_pct') AS p50_cpu_pct,
                    quantile_cont(value, 0.95)
                        FILTER (WHERE metric = 'cpu_utilization_pct') AS p95_cpu_pct,
                    AVG(value) FILTER (WHERE metric = 'cpu_utilization_pct') AS avg_cpu_pct,
                    quantile_cont(value, 0.95)
                        FILTER (WHERE metric = 'memory_utilization_pct') AS p95_mem_pct,
                    AVG(value) FILTER (WHERE metric = 'memory_utilization_pct') AS avg_mem_pct,
                    COALESCE(SUM(value) FILTER (WHERE metric = 'request_count'), 0.0)
                        AS total_requests,
                    COALESCE(SUM(value) FILTER (WHERE metric = 'error_count'), 0.0)
                        AS total_errors,
                    quantile_cont(value, 0.95)
                        FILTER (WHERE metric = 'latency_p95_ms') AS p95_latency_ms,
                    AVG(value) FILTER (WHERE metric = 'db_connections_avg') AS db_connections_avg,
                    COUNT(DISTINCT usage_hour) AS observation_hours
                FROM stg_telemetry
                GROUP BY usage_date, resource_id
            )
            SELECT
                c.usage_date,
                c.resource_id,
                c.service_name,
                c.env,
                c.line_item_product_code,
                c.product_instance_type,
                c.pricing_term,
                c.arch_compatible,
                c.daily_cost,
                t.p50_cpu_pct,
                t.p95_cpu_pct,
                t.avg_cpu_pct,
                t.p95_mem_pct,
                t.avg_mem_pct,
                COALESCE(t.total_requests, 0.0) AS total_requests,
                COALESCE(t.total_errors, 0.0) AS total_errors,
                t.p95_latency_ms,
                t.db_connections_avg,
                COALESCE(t.observation_hours, 0) AS observation_hours,
                t.p95_cpu_pct / NULLIF(t.p50_cpu_pct, 0.0) AS p95_p50_cpu_ratio
            FROM cur_daily AS c
            LEFT JOIN tel_daily AS t
                ON c.usage_date = t.usage_date
                AND c.resource_id = t.resource_id
            ORDER BY c.usage_date, c.resource_id
            """
        )

        # Build mart_resource_profile directly from hourly telemetry and CUR window spend
        con.execute(
            """
            CREATE OR REPLACE TABLE mart_resource_profile AS
            WITH cur_profile AS (
                SELECT
                    line_item_resource_id AS resource_id,
                    ANY_VALUE(tag_app) AS service_name,
                    ANY_VALUE(tag_env) AS env,
                    ANY_VALUE(line_item_product_code) AS line_item_product_code,
                    ANY_VALUE(product_instance_type) AS product_instance_type,
                    ANY_VALUE(pricing_term) AS pricing_term,
                    ANY_VALUE(product_operating_system) AS product_operating_system,
                    ANY_VALUE(arch_compatible) AS arch_compatible,
                    SUM(effective_cost) AS monthly_cost
                FROM stg_cur
                WHERE NOT is_ai
                  AND line_item_resource_id IS NOT NULL
                GROUP BY line_item_resource_id
            ),
            tel_profile AS (
                SELECT
                    resource_id,
                    COUNT(DISTINCT usage_date) AS observation_days,
                    COUNT(DISTINCT usage_hour) AS observation_hours,
                    quantile_cont(value, 0.50)
                        FILTER (WHERE metric = 'cpu_utilization_pct') AS p50_cpu_pct,
                    quantile_cont(value, 0.95)
                        FILTER (WHERE metric = 'cpu_utilization_pct') AS p95_cpu_pct,
                    AVG(value) FILTER (WHERE metric = 'cpu_utilization_pct') AS avg_cpu_pct,
                    quantile_cont(value, 0.95)
                        FILTER (WHERE metric = 'memory_utilization_pct') AS p95_mem_pct,
                    AVG(value) FILTER (WHERE metric = 'memory_utilization_pct') AS avg_mem_pct,
                    COALESCE(SUM(value) FILTER (WHERE metric = 'request_count'), 0.0)
                        AS total_requests,
                    COALESCE(SUM(value) FILTER (WHERE metric = 'error_count'), 0.0)
                        AS total_errors,
                    quantile_cont(value, 0.95)
                        FILTER (WHERE metric = 'latency_p95_ms') AS p95_latency_ms,
                    AVG(value) FILTER (WHERE metric = 'db_connections_avg') AS db_connections_avg
                FROM stg_telemetry
                GROUP BY resource_id
            )
            SELECT
                c.resource_id,
                c.service_name,
                c.env,
                c.line_item_product_code,
                c.product_instance_type,
                c.pricing_term,
                c.product_operating_system,
                c.arch_compatible,
                c.monthly_cost,
                COALESCE(t.observation_days, 0) AS observation_days,
                COALESCE(t.observation_hours, 0) AS observation_hours,
                (
                    c.line_item_product_code IN ('AmazonEC2', 'AmazonRDS')
                    AND COALESCE(t.observation_days, 0) < 14
                ) AS insufficient_history,
                t.p50_cpu_pct,
                t.p95_cpu_pct,
                t.avg_cpu_pct,
                t.p95_mem_pct,
                t.avg_mem_pct,
                COALESCE(t.total_requests, 0.0) AS total_requests,
                COALESCE(t.total_errors, 0.0) AS total_errors,
                t.p95_latency_ms,
                t.db_connections_avg,
                t.p95_cpu_pct / NULLIF(t.p50_cpu_pct, 0.0) AS p95_p50_cpu_ratio
            FROM cur_profile AS c
            LEFT JOIN tel_profile AS t
                ON c.resource_id = t.resource_id
            ORDER BY c.monthly_cost DESC, c.resource_id ASC
            """
        )

        # Build mart_app_ai_daily
        con.execute(
            """
            CREATE OR REPLACE TABLE mart_app_ai_daily AS
            SELECT
                usage_date,
                tag_app,
                model_id,
                SUM(cost_usd) AS gateway_cost_usd,
                SUM(input_tokens) AS input_tokens,
                SUM(prefix_tokens) AS prefix_tokens,
                SUM(context_tokens) AS context_tokens,
                SUM(output_tokens) AS output_tokens,
                SUM(cache_read_tokens) AS cache_read_tokens,
                SUM(cache_write_tokens) AS cache_write_tokens,
                COUNT(*) AS request_count,
                SUM(CASE WHEN retry_attempt >= 2 THEN 1 ELSE 0 END) AS retry_count,
                SUM(CASE WHEN traffic_class = 'async' THEN 1 ELSE 0 END) AS async_request_count,
                SUM(CASE WHEN traffic_class = 'async' THEN cost_usd ELSE 0.0 END)
                    AS async_cost_usd
            FROM stg_ai_requests
            GROUP BY usage_date, tag_app, model_id
            ORDER BY usage_date, tag_app, model_id
            """
        )

        # Build mart_cur_bedrock_daily
        con.execute(
            """
            CREATE OR REPLACE TABLE mart_cur_bedrock_daily AS
            SELECT
                usage_date,
                bedrock_model_id AS model_id,
                SUM(effective_cost) AS cur_cost_usd,
                SUM(line_item_usage_amount) AS cur_usage_amount
            FROM stg_cur
            WHERE is_ai
              AND bedrock_model_id IS NOT NULL
            GROUP BY usage_date, bedrock_model_id
            ORDER BY usage_date, bedrock_model_id
            """
        )

        # Build reconciliation and attribution marts
        reconciliation = reconcile(con)

        # Build mart_waste_daily
        con.execute(
            """
            CREATE OR REPLACE TABLE mart_waste_daily AS
            WITH sequenced AS (
                SELECT
                    usage_date,
                    tag_app,
                    model_id,
                    retry_attempt,
                    agent_step_index,
                    timestamp_utc,
                    cost_usd,
                    prefix_tokens,
                    context_tokens,
                    output_tokens,
                    cache_read_tokens,
                    supports_prompt_cache,
                    input_usd_per_1k,
                    LAG(timestamp_utc) OVER (
                        PARTITION BY trace_id, prompt_hash
                        ORDER BY agent_step_index, timestamp_utc, request_id
                    ) AS prev_ts,
                    LAG(agent_step_index) OVER (
                        PARTITION BY trace_id, prompt_hash
                        ORDER BY agent_step_index, timestamp_utc, request_id
                    ) AS prev_step
                FROM stg_ai_requests
            )
            SELECT
                usage_date,
                tag_app,
                model_id,
                SUM(CASE WHEN retry_attempt >= 2 THEN cost_usd ELSE 0.0 END) AS retry_cost_usd,
                SUM(
                    CASE
                        WHEN retry_attempt < 2
                         AND prev_ts IS NOT NULL
                         AND agent_step_index > prev_step
                         AND epoch(timestamp_utc - prev_ts) < 10.0
                        THEN cost_usd
                        ELSE 0.0
                    END
                ) AS loop_cost_usd,
                SUM(
                    CASE
                        WHEN supports_prompt_cache
                         AND prefix_tokens >= 1024
                         AND cache_read_tokens = 0
                        THEN (prefix_tokens / 1000.0) * input_usd_per_1k
                        ELSE 0.0
                    END
                ) AS uncached_prefix_cost_usd,
                SUM(
                    CASE
                        WHEN context_tokens > 2000 AND output_tokens > 0 AND output_tokens <= 300
                        THEN context_tokens - 2000
                        ELSE 0
                    END
                ) AS excess_context_tokens
            FROM sequenced
            GROUP BY usage_date, tag_app, model_id
            ORDER BY usage_date, tag_app, model_id
            """
        )

        counts_row = con.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM stg_cur),
                (SELECT COUNT(*) FROM stg_telemetry),
                (SELECT COUNT(*) FROM stg_ai_requests)
            """
        ).fetchone()

        spend_row = con.execute(
            """
            SELECT
                COALESCE(SUM(effective_cost) FILTER (WHERE NOT is_ai), 0.0),
                COALESCE(SUM(effective_cost) FILTER (WHERE is_ai), 0.0),
                COALESCE(SUM(effective_cost) FILTER (WHERE raw_tag_app IS NULL), 0.0),
                COUNT(DISTINCT usage_date)
            FROM stg_cur
            """
        ).fetchone()

        unattributed_gateway_rows = int(
            con.execute(
                "SELECT COUNT(*) FROM stg_ai_requests WHERE raw_tag_app IS NULL"
            ).fetchone()[0]
        )

        insufficient_history_resources = int(
            con.execute(
                "SELECT COUNT(*) FROM mart_resource_profile WHERE insufficient_history"
            ).fetchone()[0]
        )

        orphan_telemetry_resources = int(
            con.execute(
                """
                SELECT COUNT(DISTINCT t.resource_id)
                FROM stg_telemetry AS t
                LEFT JOIN (
                    SELECT DISTINCT line_item_resource_id AS resource_id
                    FROM stg_cur
                    WHERE line_item_resource_id IS NOT NULL
                ) AS c
                    ON t.resource_id = c.resource_id
                WHERE c.resource_id IS NULL
                """
            ).fetchone()[0]
        )

        data_quality = DataQualityFlags(
            quarantined_cur_rows=quarantined_cur_rows,
            unpriced_requests=unpriced_requests,
            unattributed_gateway_rows=unattributed_gateway_rows,
            insufficient_history_resources=insufficient_history_resources,
            reconciliation_warnings=reconciliation.warning_count,
            orphan_telemetry_resources=orphan_telemetry_resources,
            untagged_cur_spend_usd=round_half_up(spend_row[2], 2),
        )

        if any(
            [
                data_quality.quarantined_cur_rows,
                data_quality.unpriced_requests,
                data_quality.unattributed_gateway_rows,
                data_quality.insufficient_history_resources,
                data_quality.reconciliation_warnings,
                data_quality.orphan_telemetry_resources,
            ]
        ):
            logger.info("ingest.data_quality", extra=data_quality.model_dump())

        infra_spend = round_half_up(spend_row[0], 2)
        ai_spend = round_half_up(spend_row[1], 2)
        observed_days = int(spend_row[3] or 0)
        duration_ms = int((time.perf_counter() - t0) * 1000)

        return IngestResult(
            window_start=win_start,
            window_end=win_end,
            window_days=window_days,
            observed_days=observed_days,
            duration_ms=duration_ms,
            records_processed=RecordsProcessed(
                cur_rows=int(counts_row[0]),
                telemetry_rows=int(counts_row[1]),
                ai_gateway_rows=int(counts_row[2]),
            ),
            infra_spend=infra_spend,
            ai_spend=ai_spend,
            total_spend=round_half_up(infra_spend + ai_spend, 2),
            reconciliation=reconciliation,
            data_quality=data_quality,
            price_books=price_books,
        )
    except IngestError:
        raise
    except Exception as exc:
        raise IngestError(f"Warehouse ingestion failed: {exc}") from exc
