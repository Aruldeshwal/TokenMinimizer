"""Gateway request pricing, CUR reconciliation, drift allocation, and price books."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Literal

import duckdb
from pydantic import BaseModel


class IngestError(RuntimeError):
    """Raised when source files or price books cannot be read or normalized."""


class ModelPrice(BaseModel):
    """Model pricing row loaded from model_pricing.csv."""

    model_id: str
    display_name: str
    family: str
    tier: str
    input_usd_per_1k: float
    output_usd_per_1k: float
    cache_read_usd_per_1k: float
    cache_write_usd_per_1k: float
    supports_prompt_cache: bool
    supports_batch: bool
    context_window_tokens: int
    provisioned_mu_usd_month: float | None = None
    mu_tokens_per_min: int | None = None


class InstancePrice(BaseModel):
    """EC2/RDS instance pricing row loaded from instance_pricing.csv."""

    instance_type: str
    family: str
    arch: str
    vcpu: int
    memory_gib: float
    on_demand_hourly_usd: float
    graviton_equivalent: str | None = None
    sp_1yr_no_upfront_rate: float


class RoutingPair(BaseModel):
    """Model routing eligibility row loaded from routing_matrix.csv."""

    source_model_id: str
    target_model_id: str
    task_classes: list[str]
    quality_risk: str
    notes: str


class CommitmentTerm(BaseModel):
    """Savings Plan commitment term row loaded from commitment_terms.csv."""

    term_id: str
    plan_type: str
    term_months: int
    payment_option: str
    discount_rate: float


class PriceBooks(BaseModel):
    """In-memory bundle of all four reference price books."""

    models: dict[str, ModelPrice]
    instances: dict[str, InstancePrice]
    routing_matrix: list[RoutingPair]
    commitment_terms: dict[str, CommitmentTerm]


class ReconciliationModelSummary(BaseModel):
    """Window-level reconciliation metrics for a single Bedrock model."""

    model_id: str
    cur_cost: float
    gateway_cost: float
    drift_usd: float
    drift_pct: float
    quality: Literal["ok", "warning", "critical", "shadow"]
    shadow_spend: float


class ReconciliationWarning(BaseModel):
    """Model exceeding the 5% reconciliation drift threshold."""

    model_id: str
    drift_pct: float
    quality: Literal["warning", "critical"]


class ShadowSpendEntry(BaseModel):
    """Bedrock CUR spend with zero matching gateway traffic."""

    model_id: str
    cur_cost: float
    gateway_cost: float = 0.0
    reason: str = "no_gateway_traffic"


class ReconciliationSummary(BaseModel):
    """Account-wide AI reconciliation summary and model breakdown."""

    cur_ai_spend: float
    gateway_computed_spend: float
    attributed_ai_spend: float
    shadow_ai_spend: float
    drift_usd: float
    drift_pct: float
    quality: Literal["ok", "warning", "critical"]
    warning_count: int
    other_ai_spend: float = 0.0
    warnings: list[ReconciliationWarning]
    by_model: list[ReconciliationModelSummary]
    shadow_spend: list[ShadowSpendEntry]


def round_half_up(value: float | Decimal, decimals: int = 2) -> float:
    """Round a monetary or percentage value half-up to the requested decimal places."""
    quant = Decimal("1") if decimals == 0 else Decimal(f"1e-{decimals}")
    return float(Decimal(str(value)).quantize(quant, rounding=ROUND_HALF_UP))


def classify_drift_quality(drift_pct: float) -> Literal["ok", "warning", "critical"]:
    """Classify absolute drift percentage into ok (<=5%), warning (<=15%), or critical (>15%)."""
    abs_drift = abs(drift_pct)
    if abs_drift <= 5.0:
        return "ok"
    if abs_drift <= 15.0:
        return "warning"
    return "critical"


def load_reference_tables(con: duckdb.DuckDBPyConnection, data_dir: Path) -> PriceBooks:
    """Load the four reference CSVs into DuckDB tables and return typed PriceBooks."""
    ref_dir = data_dir / "reference"
    required = [
        "model_pricing.csv",
        "instance_pricing.csv",
        "routing_matrix.csv",
        "commitment_terms.csv",
    ]
    for name in required:
        if not (ref_dir / name).is_file():
            raise IngestError(f"Missing reference price book: {ref_dir / name}")

    con.execute(
        """
        CREATE OR REPLACE TABLE ref_model_pricing AS
        SELECT
            CAST(model_id AS VARCHAR) AS model_id,
            CAST(display_name AS VARCHAR) AS display_name,
            CAST(family AS VARCHAR) AS family,
            CAST(tier AS VARCHAR) AS tier,
            CAST(input_usd_per_1k AS DOUBLE) AS input_usd_per_1k,
            CAST(output_usd_per_1k AS DOUBLE) AS output_usd_per_1k,
            CAST(cache_read_usd_per_1k AS DOUBLE) AS cache_read_usd_per_1k,
            CAST(cache_write_usd_per_1k AS DOUBLE) AS cache_write_usd_per_1k,
            CAST(supports_prompt_cache AS BOOLEAN) AS supports_prompt_cache,
            CAST(supports_batch AS BOOLEAN) AS supports_batch,
            CAST(context_window_tokens AS INTEGER) AS context_window_tokens,
            TRY_CAST(provisioned_mu_usd_month AS DOUBLE) AS provisioned_mu_usd_month,
            TRY_CAST(mu_tokens_per_min AS INTEGER) AS mu_tokens_per_min
        FROM read_csv(?, header=true, auto_detect=true, nullstr=['', 'NULL', 'null'])
        """,
        [str(ref_dir / "model_pricing.csv")],
    )

    con.execute(
        """
        CREATE OR REPLACE TABLE ref_instance_pricing AS
        SELECT
            CAST(instance_type AS VARCHAR) AS instance_type,
            CAST(family AS VARCHAR) AS family,
            CAST(arch AS VARCHAR) AS arch,
            CAST(vcpu AS INTEGER) AS vcpu,
            CAST(memory_gib AS DOUBLE) AS memory_gib,
            CAST(on_demand_hourly_usd AS DOUBLE) AS on_demand_hourly_usd,
            NULLIF(CAST(graviton_equivalent AS VARCHAR), '') AS graviton_equivalent,
            CAST(sp_1yr_no_upfront_rate AS DOUBLE) AS sp_1yr_no_upfront_rate
        FROM read_csv(?, header=true, auto_detect=true, nullstr=['', 'NULL', 'null'])
        """,
        [str(ref_dir / "instance_pricing.csv")],
    )

    con.execute(
        """
        CREATE OR REPLACE TABLE ref_routing_matrix AS
        SELECT
            CAST(source_model_id AS VARCHAR) AS source_model_id,
            CAST(target_model_id AS VARCHAR) AS target_model_id,
            CAST(task_classes AS VARCHAR) AS task_classes,
            CAST(quality_risk AS VARCHAR) AS quality_risk,
            CAST(notes AS VARCHAR) AS notes
        FROM read_csv(?, header=true, auto_detect=true, nullstr=['', 'NULL', 'null'])
        """,
        [str(ref_dir / "routing_matrix.csv")],
    )

    con.execute(
        """
        CREATE OR REPLACE TABLE ref_commitment_terms AS
        SELECT
            CAST(term_id AS VARCHAR) AS term_id,
            CAST(plan_type AS VARCHAR) AS plan_type,
            CAST(term_months AS INTEGER) AS term_months,
            CAST(payment_option AS VARCHAR) AS payment_option,
            CAST(discount_rate AS DOUBLE) AS discount_rate
        FROM read_csv(?, header=true, auto_detect=true, nullstr=['', 'NULL', 'null'])
        """,
        [str(ref_dir / "commitment_terms.csv")],
    )

    models: dict[str, ModelPrice] = {}
    for row in con.execute(
        """
        SELECT
            model_id, display_name, family, tier,
            input_usd_per_1k, output_usd_per_1k,
            cache_read_usd_per_1k, cache_write_usd_per_1k,
            supports_prompt_cache, supports_batch, context_window_tokens,
            provisioned_mu_usd_month, mu_tokens_per_min
        FROM ref_model_pricing
        ORDER BY model_id
        """
    ).fetchall():
        models[row[0]] = ModelPrice(
            model_id=row[0],
            display_name=row[1],
            family=row[2],
            tier=row[3],
            input_usd_per_1k=row[4],
            output_usd_per_1k=row[5],
            cache_read_usd_per_1k=row[6],
            cache_write_usd_per_1k=row[7],
            supports_prompt_cache=bool(row[8]),
            supports_batch=bool(row[9]),
            context_window_tokens=int(row[10]),
            provisioned_mu_usd_month=row[11],
            mu_tokens_per_min=row[12],
        )

    instances: dict[str, InstancePrice] = {}
    for row in con.execute(
        """
        SELECT
            instance_type, family, arch, vcpu, memory_gib,
            on_demand_hourly_usd, graviton_equivalent, sp_1yr_no_upfront_rate
        FROM ref_instance_pricing
        ORDER BY instance_type
        """
    ).fetchall():
        instances[row[0]] = InstancePrice(
            instance_type=row[0],
            family=row[1],
            arch=row[2],
            vcpu=int(row[3]),
            memory_gib=float(row[4]),
            on_demand_hourly_usd=float(row[5]),
            graviton_equivalent=row[6],
            sp_1yr_no_upfront_rate=float(row[7]),
        )

    routing_matrix: list[RoutingPair] = []
    for row in con.execute(
        """
        SELECT source_model_id, target_model_id, task_classes, quality_risk, notes
        FROM ref_routing_matrix
        ORDER BY source_model_id, target_model_id
        """
    ).fetchall():
        classes = [c.strip() for c in (row[2] or "").split(",") if c.strip()]
        routing_matrix.append(
            RoutingPair(
                source_model_id=row[0],
                target_model_id=row[1],
                task_classes=classes,
                quality_risk=row[3],
                notes=row[4] or "",
            )
        )

    commitment_terms: dict[str, CommitmentTerm] = {}
    for row in con.execute(
        """
        SELECT term_id, plan_type, term_months, payment_option, discount_rate
        FROM ref_commitment_terms
        ORDER BY term_id
        """
    ).fetchall():
        commitment_terms[row[0]] = CommitmentTerm(
            term_id=row[0],
            plan_type=row[1],
            term_months=int(row[2]),
            payment_option=row[3],
            discount_rate=float(row[4]),
        )

    return PriceBooks(
        models=models,
        instances=instances,
        routing_matrix=routing_matrix,
        commitment_terms=commitment_terms,
    )


def price_requests(con: duckdb.DuckDBPyConnection) -> None:
    """Apply the authoritative gateway cost model to staged requests in DuckDB."""
    con.execute(
        """
        CREATE OR REPLACE TABLE stg_ai_requests AS
        SELECT
            raw.request_id,
            raw.trace_id,
            raw.session_id,
            raw.timestamp_utc,
            CAST(timezone('UTC', raw.timestamp_utc) AS DATE) AS usage_date,
            date_trunc('hour', timezone('UTC', raw.timestamp_utc)) AS usage_hour,
            COALESCE(raw.tag_app, 'unattributed') AS tag_app,
            raw.tag_app AS raw_tag_app,
            raw.tag_env,
            raw.team,
            raw.provider,
            raw.model_id,
            CAST(raw.input_tokens AS BIGINT) AS input_tokens,
            CAST(raw.prefix_tokens AS BIGINT) AS prefix_tokens,
            CAST(raw.context_tokens AS BIGINT) AS context_tokens,
            CAST(raw.output_tokens AS BIGINT) AS output_tokens,
            CAST(raw.cache_read_tokens AS BIGINT) AS cache_read_tokens,
            CAST(raw.cache_write_tokens AS BIGINT) AS cache_write_tokens,
            raw.prompt_hash,
            raw.prompt_prefix_hash,
            CAST(raw.latency_ms AS INTEGER) AS latency_ms,
            CAST(raw.ttft_ms AS INTEGER) AS ttft_ms,
            CAST(raw.status_code AS INTEGER) AS status_code,
            CAST(raw.retry_attempt AS INTEGER) AS retry_attempt,
            CAST(raw.agent_step_index AS INTEGER) AS agent_step_index,
            CAST(raw.is_stream AS BOOLEAN) AS is_stream,
            raw.traffic_class,
            raw.task_class,
            CAST(raw.max_tokens AS INTEGER) AS max_tokens,
            CAST(raw.temperature AS DOUBLE) AS temperature,
            (
                (raw.input_tokens - raw.cache_read_tokens - raw.cache_write_tokens) / 1000.0
                * mp.input_usd_per_1k
                + (raw.cache_read_tokens / 1000.0) * mp.cache_read_usd_per_1k
                + (raw.cache_write_tokens / 1000.0) * mp.cache_write_usd_per_1k
                + (raw.output_tokens / 1000.0) * mp.output_usd_per_1k
            ) AS cost_usd,
            mp.family,
            mp.tier,
            mp.input_usd_per_1k,
            mp.output_usd_per_1k,
            mp.cache_read_usd_per_1k,
            mp.cache_write_usd_per_1k,
            mp.supports_prompt_cache,
            mp.supports_batch,
            mp.context_window_tokens
        FROM stg_ai_requests_raw AS raw
        INNER JOIN ref_model_pricing AS mp
            ON raw.model_id = mp.model_id
        """
    )


def build_reconciliation_marts(con: duckdb.DuckDBPyConnection) -> None:
    """Build daily and model-level reconciliation marts from gateway and CUR Bedrock rollups."""
    con.execute(
        """
        CREATE OR REPLACE TABLE mart_reconciliation_daily AS
        WITH gw_daily AS (
            SELECT
                usage_date,
                model_id,
                SUM(gateway_cost_usd) AS gateway_cost_usd
            FROM mart_app_ai_daily
            GROUP BY usage_date, model_id
        ),
        joined AS (
            SELECT
                COALESCE(c.usage_date, g.usage_date) AS usage_date,
                COALESCE(c.model_id, g.model_id) AS model_id,
                COALESCE(c.cur_cost_usd, 0.0) AS cur_cost_usd,
                COALESCE(g.gateway_cost_usd, 0.0) AS gateway_cost_usd
            FROM mart_cur_bedrock_daily AS c
            FULL OUTER JOIN gw_daily AS g
                ON c.usage_date = g.usage_date
                AND c.model_id = g.model_id
        )
        SELECT
            usage_date,
            model_id,
            cur_cost_usd,
            gateway_cost_usd,
            (gateway_cost_usd = 0.0 AND cur_cost_usd > 0.0) AS is_shadow,
            CASE
                WHEN gateway_cost_usd = 0.0 AND cur_cost_usd > 0.0 THEN cur_cost_usd
                ELSE 0.0
            END AS shadow_spend_usd,
            CASE
                WHEN gateway_cost_usd = 0.0 AND cur_cost_usd > 0.0 THEN 0.0
                ELSE cur_cost_usd - gateway_cost_usd
            END AS drift_usd,
            CASE
                WHEN gateway_cost_usd = 0.0 AND cur_cost_usd > 0.0 THEN NULL
                ELSE (cur_cost_usd - gateway_cost_usd) / NULLIF(cur_cost_usd, 0.0) * 100.0
            END AS drift_pct,
            CASE
                WHEN gateway_cost_usd = 0.0 AND cur_cost_usd > 0.0 THEN 'shadow'
                WHEN ABS(
                    (cur_cost_usd - gateway_cost_usd) / NULLIF(cur_cost_usd, 0.0) * 100.0
                ) <= 5.0 THEN 'ok'
                WHEN ABS(
                    (cur_cost_usd - gateway_cost_usd) / NULLIF(cur_cost_usd, 0.0) * 100.0
                ) <= 15.0 THEN 'warning'
                ELSE 'critical'
            END AS quality
        FROM joined
        ORDER BY usage_date, model_id
        """
    )

    con.execute(
        """
        CREATE OR REPLACE TABLE mart_reconciliation_model AS
        WITH rolled AS (
            SELECT
                model_id,
                SUM(cur_cost_usd) AS cur_cost,
                SUM(gateway_cost_usd) AS gateway_cost,
                SUM(shadow_spend_usd) AS shadow_spend,
                SUM(drift_usd) AS drift_usd
            FROM mart_reconciliation_daily
            GROUP BY model_id
        )
        SELECT
            model_id,
            cur_cost,
            gateway_cost,
            shadow_spend,
            drift_usd,
            CASE
                WHEN gateway_cost = 0.0 AND shadow_spend > 0.0 THEN 0.0
                ELSE drift_usd / NULLIF(cur_cost - shadow_spend, 0.0) * 100.0
            END AS drift_pct,
            CASE
                WHEN gateway_cost = 0.0 AND shadow_spend > 0.0 THEN 'shadow'
                WHEN ABS(drift_usd / NULLIF(cur_cost - shadow_spend, 0.0) * 100.0) <= 5.0 THEN 'ok'
                WHEN ABS(drift_usd / NULLIF(cur_cost - shadow_spend, 0.0) * 100.0) <= 15.0
                    THEN 'warning'
                ELSE 'critical'
            END AS quality
        FROM rolled
        ORDER BY cur_cost DESC, model_id ASC
        """
    )


def allocate_drift(con: duckdb.DuckDBPyConnection) -> None:
    """Allocate daily model drift proportionally across apps into mart_attribution_daily."""
    con.execute(
        """
        CREATE OR REPLACE TABLE mart_attribution_daily AS
        SELECT
            a.usage_date,
            a.tag_app,
            a.model_id,
            a.gateway_cost_usd,
            COALESCE(
                r.drift_usd * (a.gateway_cost_usd / NULLIF(r.gateway_cost_usd, 0.0)),
                0.0
            ) AS drift_share_usd,
            a.gateway_cost_usd + COALESCE(
                r.drift_usd * (a.gateway_cost_usd / NULLIF(r.gateway_cost_usd, 0.0)),
                0.0
            ) AS attributed_cost_usd
        FROM mart_app_ai_daily AS a
        LEFT JOIN mart_reconciliation_daily AS r
            ON a.usage_date = r.usage_date
            AND a.model_id = r.model_id
        ORDER BY a.usage_date, a.tag_app, a.model_id
        """
    )


def reconcile(con: duckdb.DuckDBPyConnection) -> ReconciliationSummary:
    """Build reconciliation and attribution marts and return the typed summary."""
    build_reconciliation_marts(con)
    allocate_drift(con)

    totals_row = con.execute(
        """
        SELECT
            COALESCE(SUM(cur_cost), 0.0),
            COALESCE(SUM(gateway_cost), 0.0),
            COALESCE(SUM(shadow_spend), 0.0)
        FROM mart_reconciliation_model
        """
    ).fetchone()

    attributed_row = con.execute(
        "SELECT COALESCE(SUM(attributed_cost_usd), 0.0) FROM mart_attribution_daily"
    ).fetchone()

    other_ai_row = con.execute(
        """
        SELECT COALESCE(SUM(effective_cost), 0.0)
        FROM stg_cur
        WHERE line_item_product_code = 'AmazonSageMaker'
        """
    ).fetchone()

    cur_ai_dec = Decimal(str(totals_row[0]))
    gateway_dec = Decimal(str(totals_row[1]))
    shadow_dec = Decimal(str(totals_row[2]))
    attributed_dec = Decimal(str(attributed_row[0]))
    drift_dec = (cur_ai_dec - shadow_dec) - gateway_dec

    if shadow_dec == cur_ai_dec and cur_ai_dec == Decimal("0"):
        drift_pct_dec = Decimal("0")
    elif cur_ai_dec > Decimal("0"):
        drift_pct_dec = (drift_dec / cur_ai_dec) * Decimal("100")
    else:
        drift_pct_dec = Decimal("0")

    drift_pct_rounded = round_half_up(drift_pct_dec, 2)
    overall_quality = classify_drift_quality(drift_pct_rounded)

    by_model: list[ReconciliationModelSummary] = []
    warnings: list[ReconciliationWarning] = []
    shadow_entries: list[ShadowSpendEntry] = []

    model_rows = con.execute(
        """
        SELECT model_id, cur_cost, gateway_cost, shadow_spend, drift_usd, drift_pct, quality
        FROM mart_reconciliation_model
        ORDER BY cur_cost DESC, model_id ASC
        """
    ).fetchall()

    for model_id, cur_cost, gw_cost, shadow_spend, drift_usd, drift_pct, quality in model_rows:
        if quality == "shadow":
            shadow_entries.append(
                ShadowSpendEntry(
                    model_id=model_id,
                    cur_cost=round_half_up(shadow_spend, 2),
                    gateway_cost=0.0,
                    reason="no_gateway_traffic",
                )
            )
            continue

        model_drift_pct = round_half_up(drift_pct or 0.0, 2)
        model_quality = classify_drift_quality(model_drift_pct)
        by_model.append(
            ReconciliationModelSummary(
                model_id=model_id,
                cur_cost=round_half_up(cur_cost, 2),
                gateway_cost=round_half_up(gw_cost, 2),
                drift_usd=round_half_up(drift_usd, 2),
                drift_pct=model_drift_pct,
                quality=model_quality,
                shadow_spend=round_half_up(shadow_spend, 2),
            )
        )
        if model_quality in ("warning", "critical"):
            warnings.append(
                ReconciliationWarning(
                    model_id=model_id,
                    drift_pct=model_drift_pct,
                    quality=model_quality,
                )
            )

    warnings.sort(key=lambda w: abs(w.drift_pct), reverse=True)
    warnings = warnings[:20]

    return ReconciliationSummary(
        cur_ai_spend=round_half_up(cur_ai_dec, 2),
        gateway_computed_spend=round_half_up(gateway_dec, 2),
        attributed_ai_spend=round_half_up(attributed_dec, 2),
        shadow_ai_spend=round_half_up(shadow_dec, 2),
        drift_usd=round_half_up(drift_dec, 2),
        drift_pct=drift_pct_rounded,
        quality=overall_quality,
        warning_count=len(warnings),
        other_ai_spend=round_half_up(other_ai_row[0], 2),
        warnings=warnings,
        by_model=by_model,
        shadow_spend=shadow_entries,
    )
