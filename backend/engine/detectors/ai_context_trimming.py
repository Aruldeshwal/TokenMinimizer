"""R8: AI non-prefix context trimming detector for long contexts with short completions."""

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

RULE_TYPE = "ai_context_trimming"


def detect(con: duckdb.DuckDBPyConnection, ctx: DetectionContext) -> list[RecommendationCreate]:
    """Return context trimming recommendations for excess non-prefix tokens on short answers."""
    cfg = ctx.rules[RULE_TYPE]
    caps = get_confidence_caps(ctx)
    trim_target = int(cfg["trim_target_tokens"])
    max_output = int(cfg["max_output_tokens"])
    recovery_factor = float(cfg["recovery_factor"])
    min_requests = int(cfg["min_requests"])
    min_savings = float(cfg["min_savings_usd"])
    critical_apps = {str(a) for a in cfg.get("context_critical_apps", [])}

    rows = con.execute(
        """
        WITH totals AS (
            SELECT
                tag_app,
                model_id,
                COUNT(*) AS total_reqs,
                SUM(cost_usd) AS total_cost,
                COUNT(DISTINCT usage_date) AS obs_days
            FROM stg_ai_requests
            GROUP BY tag_app, model_id
        ),
        excess AS (
            SELECT
                tag_app,
                model_id,
                COUNT(*) AS reqs_above,
                quantile_cont(context_tokens, 0.50) AS p50_ctx,
                quantile_cont(context_tokens, 0.95) AS p95_ctx,
                quantile_cont(output_tokens, 0.95) AS p95_out,
                SUM(GREATEST(0, context_tokens - ?)) AS excess_tokens_total,
                SUM(CASE WHEN prefix_tokens > 0 THEN 1 ELSE 0 END) AS segmented_count,
                ANY_VALUE(input_usd_per_1k) AS input_price
            FROM stg_ai_requests
            WHERE context_tokens > ?
              AND output_tokens > 0
              AND output_tokens <= ?
            GROUP BY tag_app, model_id
        )
        SELECT
            e.tag_app,
            e.model_id,
            e.reqs_above,
            e.p50_ctx,
            e.p95_ctx,
            e.p95_out,
            e.excess_tokens_total,
            e.segmented_count,
            e.input_price,
            t.total_reqs,
            t.total_cost,
            t.obs_days
        FROM excess AS e
        JOIN totals AS t
          ON e.tag_app = t.tag_app AND e.model_id = t.model_id
        ORDER BY t.total_cost DESC, e.tag_app ASC, e.model_id ASC
        """,
        [trim_target, trim_target, max_output],
    ).fetchall()

    recs: list[RecommendationCreate] = []
    for row in rows:
        (
            tag_app,
            model_id,
            reqs_above,
            p50_ctx,
            p95_ctx,
            p95_out,
            excess_total,
            segmented_count,
            input_price,
            total_reqs,
            total_cost,
            obs_days,
        ) = row

        if tag_app in critical_apps:
            continue
        if reqs_above < min_requests:
            continue

        trimmable_total = int(round_half_up(float(excess_total) * recovery_factor, 0))
        raw_savings = (float(excess_total) * recovery_factor / 1000.0) * float(input_price)
        savings = round_half_up(raw_savings * ctx.scale, 2)
        if savings < min_savings:
            continue

        prefix_segmented = bool(segmented_count and segmented_count > 0)
        base_conf = int(cfg["confidence_base"])
        if not prefix_segmented:
            base_conf = base_conf // 2

        drift_q = get_service_drift_quality(con, ctx, tag_app, model_id=model_id)
        confidence = compute_confidence(
            rule_base=base_conf,
            observation_days=int(obs_days),
            p95=1.0,
            p50=1.0,
            deterministic=True,
            caps=caps,
            drift_quality=drift_q,
        )

        cur_monthly = round_half_up(float(total_cost) * ctx.scale, 2)
        proj_monthly = round_half_up(cur_monthly - savings, 2)
        share_pct = round_half_up((reqs_above / total_reqs) * 100.0, 1) if total_reqs > 0 else 0.0
        recovery_pct = int(round_half_up(recovery_factor * 100.0, 0))

        evidence = {
            "p50_context_tokens": int(round_half_up(float(p50_ctx or 0.0), 0)),
            "p95_context_tokens": int(round_half_up(float(p95_ctx or 0.0), 0)),
            "p95_output_tokens": int(round_half_up(float(p95_out or 0.0), 0)),
            "requests_above_threshold": int(reqs_above),
            "excess_tokens_total": int(excess_total),
            "trimmable_tokens_total": trimmable_total,
            "recovery_factor": recovery_factor,
            "current_monthly_cost": cur_monthly,
            "projected_monthly_cost": proj_monthly,
            "context_critical": False,
            "prefix_segmented": prefix_segmented,
            "share_pct": share_pct,
            "trim_target_tokens": trim_target,
            "max_output_tokens": max_output,
        }

        recs.append(
            RecommendationCreate(
                id=compute_recommendation_id(RULE_TYPE, tag_app, model_id),
                rule_type=RULE_TYPE,
                category="ai",
                service_name=tag_app,
                resource_identifier=model_id,
                title=f"Trim excess non-prefix context on {tag_app} ({share_pct}% of requests)",
                rationale=(
                    f"{share_pct}% of {tag_app} requests send more than {trim_target:,} "
                    f"non-prefix context tokens for outputs under {max_output} tokens. "
                    f"Roughly {recovery_pct}% of that excess is typically redundant retrieval "
                    f"or stale chat history."
                ),
                estimated_monthly_savings=savings,
                performance_impact="medium",
                impact_summary=(
                    "Risk of answer degradation if retrieved context or chat history is "
                    "truncated. Recommend top-k retrieval reduction or rolling summarization, "
                    "validated on a sampled eval set."
                ),
                confidence_score=confidence,
                evidence=evidence,
                basis="standalone",
            )
        )

    return cap_recommendations(recs, RULE_TYPE, ctx)
