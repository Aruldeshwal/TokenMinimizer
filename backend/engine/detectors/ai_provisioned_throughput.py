"""R11: AI provisioned throughput detector for steady high-volume model workloads."""

from __future__ import annotations

import math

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

RULE_TYPE = "ai_provisioned_throughput"


def detect(con: duckdb.DuckDBPyConnection, ctx: DetectionContext) -> list[RecommendationCreate]:
    """Return provisioned throughput buy recommendations for steady high-volume AI workloads."""
    cfg = ctx.rules[RULE_TYPE]
    caps = get_confidence_caps(ctx)
    min_hours = int(cfg["min_hours"])
    max_cv = float(cfg["max_hourly_cv"])
    min_p10_ratio = float(cfg["min_p10_to_mean"])
    max_cost_ratio = float(cfg["max_cost_ratio"])
    min_savings = float(cfg["min_savings_usd"])

    rows = con.execute(
        """
        WITH hourly AS (
            SELECT
                tag_app,
                model_id,
                usage_hour,
                SUM(input_tokens + output_tokens) AS hourly_tokens,
                SUM(cost_usd) AS hourly_cost
            FROM stg_ai_requests
            GROUP BY tag_app, model_id, usage_hour
        ),
        obs_days AS (
            SELECT tag_app, model_id, COUNT(DISTINCT usage_date) AS days
            FROM stg_ai_requests
            GROUP BY tag_app, model_id
        )
        SELECT
            h.tag_app,
            h.model_id,
            COUNT(*) AS obs_hours,
            AVG(h.hourly_tokens) AS mean_hourly_tokens,
            STDDEV_SAMP(h.hourly_tokens) / NULLIF(AVG(h.hourly_tokens), 0.0) AS hourly_cv,
            quantile_cont(h.hourly_tokens, 0.10) AS p10_hourly_tokens,
            quantile_cont(h.hourly_tokens, 0.90) AS p90_hourly_tokens,
            SUM(h.hourly_cost) AS total_cost,
            d.days
        FROM hourly AS h
        JOIN obs_days AS d
          ON h.tag_app = d.tag_app AND h.model_id = d.model_id
        GROUP BY h.tag_app, h.model_id, d.days
        ORDER BY total_cost DESC, h.tag_app ASC, h.model_id ASC
        """
    ).fetchall()

    recs: list[RecommendationCreate] = []
    for (
        tag_app,
        model_id,
        obs_hours,
        mean_tok,
        hourly_cv,
        p10_tok,
        p90_tok,
        total_cost,
        obs_days,
    ) in rows:
        model_price = ctx.prices.models.get(model_id)
        if (
            model_price is None
            or model_price.provisioned_mu_usd_month is None
            or model_price.mu_tokens_per_min is None
        ):
            continue
        if not obs_hours or obs_hours < min_hours or not mean_tok or mean_tok <= 0:
            continue

        cv_val = float(hourly_cv or 0.0)
        if cv_val > max_cv:
            continue
        if float(p10_tok) < min_p10_ratio * float(mean_tok):
            continue

        tokens_per_hr_per_mu = float(model_price.mu_tokens_per_min) * 60.0
        required_mu = math.ceil(float(p90_tok) / tokens_per_hr_per_mu)
        prov_monthly = round_half_up(required_mu * model_price.provisioned_mu_usd_month, 2)
        ondemand_monthly = round_half_up(float(total_cost) * ctx.scale, 2)
        if prov_monthly > ondemand_monthly * max_cost_ratio:
            continue

        savings = round_half_up(ondemand_monthly - prov_monthly, 2)
        if savings < min_savings:
            continue

        drift_q = get_service_drift_quality(con, ctx, tag_app, model_id=model_id)
        confidence = compute_confidence(
            rule_base=int(cfg["confidence_base_buy"]),
            observation_days=int(obs_days),
            p95=1.0,
            p50=1.0,
            deterministic=True,
            caps=caps,
            drift_quality=drift_q,
        )

        cv_r = round_half_up(cv_val, 2)
        mean_r = int(round_half_up(float(mean_tok), 0))
        p10_r = int(round_half_up(float(p10_tok), 0))
        p90_r = int(round_half_up(float(p90_tok), 0))

        evidence = {
            "direction": "buy",
            "mean_hourly_tokens": mean_r,
            "p10_hourly_tokens": p10_r,
            "p90_hourly_tokens": p90_r,
            "hourly_cv": cv_r,
            "required_mu": required_mu,
            "provisioned_monthly_cost": prov_monthly,
            "ondemand_monthly_cost": ondemand_monthly,
            "throughput_mode": "on_demand",
            "commitment_months": 1,
        }

        recs.append(
            RecommendationCreate(
                id=compute_recommendation_id(RULE_TYPE, tag_app, model_id),
                rule_type=RULE_TYPE,
                category="ai",
                service_name=tag_app,
                resource_identifier=model_id,
                title=f"Reserve {required_mu} Model Units of {model_id} for {tag_app}",
                rationale=(
                    f"{tag_app} sustains steady {model_id} throughput ({mean_r:,} tokens/hr mean, "
                    f"CV {cv_r}, p90 {p90_r:,}/hr) costing ${ondemand_monthly:,.2f}/mo on-demand. "
                    f"Reserving {required_mu} Model Units for 1 month lowers cost to "
                    f"${prov_monthly:,.2f}/mo."
                ),
                estimated_monthly_savings=savings,
                performance_impact="medium",
                impact_summary=(
                    f"Sized to p90 headroom ({p90_r:,} tokens/hr) under a 1-month commitment; "
                    f"bursts above {required_mu} MUs risk throttling."
                ),
                confidence_score=confidence,
                evidence=evidence,
                basis="standalone",
            )
        )

    return cap_recommendations(recs, RULE_TYPE, ctx)
