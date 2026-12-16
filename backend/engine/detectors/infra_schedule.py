"""R3: Non-production off-hours scheduling detector using configured timezone and active window."""

from __future__ import annotations

import re
from datetime import timedelta
from zoneinfo import ZoneInfo

import duckdb

from backend.engine.detectors.base import (
    DetectionContext,
    RecommendationCreate,
    RuleConfigError,
    cap_recommendations,
    compute_recommendation_id,
    get_confidence_caps,
    get_service_drift_quality,
)
from backend.engine.scoring import compute_confidence, round_half_up

RULE_TYPE = "infra_schedule"

_DAY_MAP = {"Mon": 1, "Tue": 2, "Wed": 3, "Thu": 4, "Fri": 5, "Sat": 6, "Sun": 7}
_WINDOW_RE = re.compile(r"^([A-Za-z]{3})-([A-Za-z]{3})\s+(\d{2}):(\d{2})-(\d{2}):(\d{2})$")


def _parse_active_window(spec: str) -> tuple[int, int, int, int, float]:
    """Parse 'Mon-Fri 08:00-20:00' into (start_dow, end_dow, start_hr, end_hr, off_hours/wk)."""
    match = _WINDOW_RE.match(spec.strip())
    if not match:
        raise RuleConfigError(f"Invalid schedule active_window format: {spec}")
    d1_str, d2_str, h1_str, m1_str, h2_str, m2_str = match.groups()
    if d1_str not in _DAY_MAP or d2_str not in _DAY_MAP:
        raise RuleConfigError(f"Invalid weekday name in active_window: {spec}")
    d1, d2 = _DAY_MAP[d1_str], _DAY_MAP[d2_str]
    h1, m1, h2, m2 = int(h1_str), int(m1_str), int(h2_str), int(m2_str)
    if m1 != 0 or m2 != 0 or h2 <= h1 or d2 < d1:
        raise RuleConfigError(f"Unsupported active_window hours/days: {spec}")
    active_days = (d2 - d1) + 1
    active_hours_per_week = active_days * (h2 - h1)
    off_hours_per_week = 168.0 - float(active_hours_per_week)
    return d1, d2, h1, h2, off_hours_per_week


def detect(con: duckdb.DuckDBPyConnection, ctx: DetectionContext) -> list[RecommendationCreate]:
    """Return off-hours shutdown recommendations for idle non-prod compute/DB resources."""
    cfg = ctx.rules[RULE_TYPE]
    min_days = int(ctx.rules["min_observation_days"])
    caps = get_confidence_caps(ctx)

    tz_name = str(cfg["timezone"])
    try:
        ZoneInfo(tz_name)
    except Exception as exc:
        raise RuleConfigError(f"Invalid schedule timezone: {tz_name}") from exc

    active_window_str = str(cfg["active_window"])
    d1, d2, h1, h2, off_hours_per_week = _parse_active_window(active_window_str)
    off_fraction = off_hours_per_week / 168.0
    non_prod_envs = [str(e).lower() for e in cfg["non_prod_envs"]]
    analysis_start = ctx.window_end - timedelta(days=14)

    profiles = con.execute(
        """
        SELECT
            resource_id,
            service_name,
            env,
            pricing_term,
            monthly_cost,
            observation_days
        FROM mart_resource_profile
        WHERE line_item_product_code IN ('AmazonEC2', 'AmazonRDS')
          AND env IS NOT NULL
        ORDER BY monthly_cost DESC, resource_id ASC
        """
    ).fetchall()

    # Pre-aggregate off-window vs total telemetry over the last 14 days in DuckDB
    tel_stats_rows = con.execute(
        """
        WITH tagged AS (
            SELECT
                resource_id,
                usage_hour,
                metric,
                value,
                NOT (
                    isodow(timezone(?, timestamp_utc)) BETWEEN ? AND ?
                    AND hour(timezone(?, timestamp_utc)) >= ?
                    AND hour(timezone(?, timestamp_utc)) < ?
                ) AS is_offwindow
            FROM stg_telemetry
            WHERE timestamp_utc > ?
        )
        SELECT
            resource_id,
            COUNT(DISTINCT usage_hour) FILTER (WHERE is_offwindow) AS off_hours_obs,
            COUNT(DISTINCT usage_hour) AS total_hours_obs,
            quantile_cont(value, 0.95)
                FILTER (WHERE is_offwindow AND metric = 'cpu_utilization_pct') AS off_p95_cpu,
            COALESCE(SUM(value) FILTER (WHERE is_offwindow AND metric = 'request_count'), 0.0)
                AS off_requests,
            COALESCE(SUM(value) FILTER (WHERE metric = 'request_count'), 0.0) AS total_requests,
            COALESCE(SUM(value) FILTER (WHERE is_offwindow AND metric = 'error_count'), 0.0)
                AS off_errors
        FROM tagged
        GROUP BY resource_id
        """,
        [tz_name, d1, d2, tz_name, h1, tz_name, h2, analysis_start],
    ).fetchall()
    tel_stats = {row[0]: row[1:] for row in tel_stats_rows}

    recs: list[RecommendationCreate] = []
    for resource_id, service_name, env, pricing_term, monthly_cost, obs_days in profiles:
        if not resource_id.startswith(("i-", "db-")):
            continue
        if env.lower() not in non_prod_envs:
            continue
        if obs_days < min_days:
            continue

        stats = tel_stats.get(resource_id)
        if stats is None:
            continue
        off_hours_obs, total_hours_obs, off_p95_cpu, off_reqs, total_reqs, off_errs = stats
        if off_p95_cpu is None or total_hours_obs <= 0:
            continue

        expected_off_hours = max(1.0, total_hours_obs * off_fraction)
        if (off_hours_obs / expected_off_hours) < float(cfg["min_running_ratio"]):
            continue

        off_req_share_pct = (off_reqs / total_reqs * 100.0) if total_reqs > 0 else 0.0
        if off_p95_cpu > float(cfg["offwindow_cpu_p95_max"]):
            continue
        if off_req_share_pct > float(cfg["offwindow_request_share_max"]):
            continue
        if off_errs > 0:
            continue

        cur_monthly = round_half_up(float(monthly_cost) * ctx.scale, 2)
        savings = round_half_up(float(monthly_cost) * off_fraction * ctx.scale, 2)
        if savings < float(cfg["min_savings_usd"]):
            continue

        proj_monthly = round_half_up(cur_monthly - savings, 2)
        commitment_covered = pricing_term in ("SavingsPlan", "Reserved")
        base_conf = (
            int(cfg["confidence_base_zero_traffic"])
            if off_reqs == 0.0
            else int(cfg["confidence_base_low_traffic"])
        )
        drift_q = get_service_drift_quality(con, ctx, service_name)
        confidence = compute_confidence(
            rule_base=base_conf,
            observation_days=int(obs_days),
            p95=1.0,
            p50=1.0,
            deterministic=True,
            caps=caps,
            drift_quality=drift_q,
        )

        off_cpu_r = round_half_up(float(off_p95_cpu), 1)
        off_share_r = round_half_up(off_req_share_pct, 1)
        off_frac_r = round_half_up(off_fraction, 4)
        pct_saved = round_half_up(off_fraction * 100.0, 1)
        off_hrs_int = int(round_half_up(off_hours_per_week, 0))

        impact_summary = (
            f"Zero observed off-hours traffic; expected effect is no user-facing change. "
            f"Developers lose 24/7 availability of {env} resources."
        )
        if commitment_covered:
            impact_summary += (
                " Note: resource is commitment-covered; unused plan commitment is not "
                "recovered unless reallocated or expired."
            )

        evidence = {
            "env": env,
            "current_monthly_cost": cur_monthly,
            "projected_monthly_cost": proj_monthly,
            "off_hours_per_week": off_hrs_int,
            "off_fraction": off_frac_r,
            "p95_cpu_pct_offwindow": off_cpu_r,
            "offwindow_request_share_pct": off_share_r,
            "active_window": active_window_str,
            "commitment_covered": commitment_covered,
            "savings_pct": pct_saved,
        }

        recs.append(
            RecommendationCreate(
                id=compute_recommendation_id(RULE_TYPE, service_name, resource_id),
                rule_type=RULE_TYPE,
                category="infra",
                service_name=service_name,
                resource_identifier=resource_id,
                title=f"Schedule {resource_id} ({env}) off outside {active_window_str}",
                rationale=(
                    f"{resource_id} in {env} shows p95 CPU {off_cpu_r}% and {off_share_r}% of "
                    f"requests outside {active_window_str}. Stopping it for {off_hrs_int}h/week "
                    f"saves {pct_saved}% of its ${cur_monthly:,.2f}/mo run-rate."
                ),
                estimated_monthly_savings=savings,
                performance_impact="low",
                impact_summary=impact_summary,
                confidence_score=confidence,
                evidence=evidence,
                basis="standalone",
            )
        )

    return cap_recommendations(recs, RULE_TYPE, ctx)
