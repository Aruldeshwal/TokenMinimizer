"""R10: AI batch offload detector for async traffic running on on-demand pricing."""

from __future__ import annotations

import duckdb

from backend.engine.detectors.base import (
    DetectionContext,
    RecommendationCreate,
    cap_recommendations,
    compute_recommendation_id,
    get_confidence_caps,
    get_service_drift_quality,
)
from backend.engine.scoring import compute_confidence, round_half_up

RULE_TYPE = "ai_batch_offload"


def detect(con: duckdb.DuckDBPyConnection, ctx: DetectionContext) -> list[RecommendationCreate]:
    """Return batch offload recommendations when async traffic exceeds the share threshold."""
    cfg = ctx.rules[RULE_TYPE]
    caps = get_confidence_caps(ctx)
    batch_discount = float(cfg["batch_discount"])
    min_async_share = float(cfg["min_async_share"])
    min_savings = float(cfg["min_savings_usd"])

    rows = con.execute(
        """
        SELECT
            tag_app,
            model_id,
            SUM(cost_usd) AS total_cost,
            SUM(CASE WHEN traffic_class = 'async' THEN cost_usd ELSE 0.0 END) AS async_cost,
            SUM(CASE WHEN traffic_class = 'async' THEN 1 ELSE 0 END) AS async_reqs,
            COUNT(*) AS total_reqs,
            COUNT(DISTINCT usage_date) AS obs_days,
            quantile_cont(latency_ms, 0.95) AS p95_latency_ms
        FROM stg_ai_requests
        WHERE supports_batch
          AND traffic_class IS NOT NULL
        GROUP BY tag_app, model_id
        ORDER BY async_cost DESC, tag_app ASC, model_id ASC
        """
    ).fetchall()

    recs: list[RecommendationCreate] = []
    for (
        tag_app,
        model_id,
        total_cost,
        async_cost,
        async_reqs,
        total_reqs,
        obs_days,
        p95_lat,
    ) in rows:
        if not total_cost or total_cost <= 0 or not async_cost or async_cost <= 0:
            continue
        async_cost_share = float(async_cost) / float(total_cost)
        if async_cost_share < min_async_share:
            continue

        savings = round_half_up(float(async_cost) * batch_discount * ctx.scale, 2)
        if savings < min_savings:
            continue

        drift_q = get_service_drift_quality(con, ctx, tag_app, model_id=model_id)
        confidence = compute_confidence(
            rule_base=int(cfg["confidence_base"]),
            observation_days=int(obs_days),
            p95=1.0,
            p50=1.0,
            deterministic=True,
            caps=caps,
            drift_quality=drift_q,
        )

        cur_monthly = round_half_up(float(total_cost) * ctx.scale, 2)
        proj_monthly = round_half_up(cur_monthly - savings, 2)
        async_cost_r = round_half_up(float(async_cost) * ctx.scale, 2)
        async_req_share = round_half_up((async_reqs / total_reqs) * 100.0, 1) if total_reqs else 0.0
        async_daily = int(round_half_up(float(async_reqs) / max(1, ctx.window_days), 0))
        disc_pct = int(round_half_up(batch_discount * 100.0, 0))
        slo_ms = int(round_half_up(float(p95_lat or 0.0), 0))

        evidence = {
            "async_request_share_pct": async_req_share,
            "async_daily_requests": async_daily,
            "async_cost_usd": async_cost_r,
            "batch_discount_pct": disc_pct,
            "current_monthly_cost": cur_monthly,
            "projected_monthly_cost": proj_monthly,
            "app_latency_slo_ms": slo_ms,
        }

        recs.append(
            RecommendationCreate(
                id=compute_recommendation_id(RULE_TYPE, tag_app, model_id),
                rule_type=RULE_TYPE,
                category="ai",
                service_name=tag_app,
                resource_identifier=model_id,
                title=(
                    f"Move {async_req_share}% async {tag_app} traffic to "
                    f"Bedrock Batch ({disc_pct}% off)"
                ),
                rationale=(
                    f"{async_req_share}% of {tag_app}'s {model_id} requests ({async_daily}/day, "
                    f"${async_cost_r:,.2f}/mo) are tagged async. Moving them to Bedrock Batch "
                    f"inference applies a {disc_pct}% discount, reducing monthly spend from "
                    f"${cur_monthly:,.2f} to ${proj_monthly:,.2f}."
                ),
                estimated_monthly_savings=savings,
                performance_impact="medium",
                impact_summary=(
                    "Async callers move from seconds to minutes/hours; interactive callers "
                    "are unaffected."
                ),
                confidence_score=confidence,
                evidence=evidence,
                basis="standalone",
            )
        )

    return cap_recommendations(recs, RULE_TYPE, ctx)
