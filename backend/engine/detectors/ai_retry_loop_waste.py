"""R9: AI retry and identical-prompt loop waste detector."""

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

RULE_TYPE = "ai_retry_loop_waste"


def detect(con: duckdb.DuckDBPyConnection, ctx: DetectionContext) -> list[RecommendationCreate]:
    """Return recommendations for explicit retry attempts and identical-prompt loops."""
    cfg = ctx.rules[RULE_TYPE]
    caps = get_confidence_caps(ctx)
    retry_thresh = int(cfg["retry_attempt_threshold"])
    loop_gap_sec = float(cfg["loop_gap_seconds"])
    min_savings = float(cfg["min_savings_usd"])
    min_share = float(cfg["min_share_of_spend"])

    rows = con.execute(
        """
        WITH sequenced AS (
            SELECT
                request_id,
                trace_id,
                usage_date,
                tag_app,
                model_id,
                retry_attempt,
                agent_step_index,
                status_code,
                timestamp_utc,
                cost_usd,
                LAG(timestamp_utc) OVER (
                    PARTITION BY trace_id, prompt_hash
                    ORDER BY agent_step_index, timestamp_utc, request_id
                ) AS prev_ts,
                LAG(agent_step_index) OVER (
                    PARTITION BY trace_id, prompt_hash
                    ORDER BY agent_step_index, timestamp_utc, request_id
                ) AS prev_step
            FROM stg_ai_requests
        ),
        trace_counts AS (
            SELECT tag_app, model_id, trace_id, COUNT(*) AS attempts
            FROM stg_ai_requests
            GROUP BY tag_app, model_id, trace_id
        ),
        trace_p95 AS (
            SELECT
                tag_app,
                model_id,
                quantile_cont(attempts, 0.95) AS p95_attempts_per_trace
            FROM trace_counts
            GROUP BY tag_app, model_id
        ),
        agg AS (
            SELECT
                tag_app,
                model_id,
                SUM(cost_usd) AS total_cost,
                COUNT(DISTINCT usage_date) AS obs_days,
                SUM(CASE WHEN retry_attempt >= ? THEN 1 ELSE 0 END) AS retry_attempts,
                SUM(CASE WHEN retry_attempt >= ? THEN cost_usd ELSE 0.0 END) AS retry_cost,
                SUM(
                    CASE
                        WHEN retry_attempt < ?
                         AND prev_ts IS NOT NULL
                         AND agent_step_index > prev_step
                         AND epoch(timestamp_utc - prev_ts) < ?
                        THEN 1
                        ELSE 0
                    END
                ) AS loop_repeats,
                SUM(
                    CASE
                        WHEN retry_attempt < ?
                         AND prev_ts IS NOT NULL
                         AND agent_step_index > prev_step
                         AND epoch(timestamp_utc - prev_ts) < ?
                        THEN cost_usd
                        ELSE 0.0
                    END
                ) AS loop_cost
            FROM sequenced
            GROUP BY tag_app, model_id
        )
        SELECT
            a.tag_app,
            a.model_id,
            a.total_cost,
            a.obs_days,
            a.retry_attempts,
            a.retry_cost,
            a.loop_repeats,
            a.loop_cost,
            p.p95_attempts_per_trace
        FROM agg AS a
        JOIN trace_p95 AS p
          ON a.tag_app = p.tag_app AND a.model_id = p.model_id
        ORDER BY (a.retry_cost + a.loop_cost) DESC, a.tag_app ASC, a.model_id ASC
        """,
        [retry_thresh, retry_thresh, retry_thresh, loop_gap_sec, retry_thresh, loop_gap_sec],
    ).fetchall()

    recs: list[RecommendationCreate] = []
    for row in rows:
        (
            tag_app,
            model_id,
            total_cost,
            obs_days,
            retry_attempts,
            retry_cost,
            loop_repeats,
            loop_cost,
            p95_attempts,
        ) = row

        waste_raw = float(retry_cost or 0.0) + float(loop_cost or 0.0)
        if waste_raw <= 0 or total_cost <= 0:
            continue

        savings = round_half_up(waste_raw * ctx.scale, 2)
        waste_share = waste_raw / float(total_cost)
        if savings < min_savings and waste_share < min_share:
            continue

        err_rows = con.execute(
            """
            SELECT status_code, COUNT(*) AS cnt
            FROM stg_ai_requests
            WHERE tag_app = ? AND model_id = ? AND status_code >= 400
            GROUP BY status_code
            ORDER BY cnt DESC, status_code ASC
            LIMIT 5
            """,
            [tag_app, model_id],
        ).fetchall()
        top_error_codes = [{"status_code": int(c), "count": int(cnt)} for c, cnt in err_rows]
        top_code = top_error_codes[0]["status_code"] if top_error_codes else 200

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
        retry_r = round_half_up(float(retry_cost) * ctx.scale, 2)
        loop_r = round_half_up(float(loop_cost) * ctx.scale, 2)
        waste_pct = round_half_up(waste_share * 100.0, 1)
        retry_pct = round_half_up((float(retry_cost) / float(total_cost)) * 100.0, 1)
        loop_pct = round_half_up((float(loop_cost) / float(total_cost)) * 100.0, 1)

        evidence = {
            "retry_attempts": int(retry_attempts),
            "loop_repeats": int(loop_repeats),
            "retry_cost_usd": retry_r,
            "loop_cost_usd": loop_r,
            "waste_share_of_spend_pct": waste_pct,
            "retry_share_pct": retry_pct,
            "loop_share_pct": loop_pct,
            "p95_attempts_per_trace": round_half_up(float(p95_attempts or 1.0), 1),
            "top_error_codes": top_error_codes,
            "top_error_code": top_code,
            "current_monthly_cost": cur_monthly,
            "projected_monthly_cost": proj_monthly,
        }

        recs.append(
            RecommendationCreate(
                id=compute_recommendation_id(RULE_TYPE, tag_app, model_id),
                rule_type=RULE_TYPE,
                category="ai",
                service_name=tag_app,
                resource_identifier=model_id,
                title=f"Eliminate {waste_pct}% retry and loop waste on {tag_app}",
                rationale=(
                    f"{waste_pct}% of {tag_app}'s {model_id} spend (${cur_monthly:,.2f}/mo) is "
                    f"duplicate attempts: {retry_pct}% explicit retries (top code {top_code}) "
                    f"and {loop_pct}% identical prompts repeated within {int(loop_gap_sec)}s "
                    f"in the same trace."
                ),
                estimated_monthly_savings=savings,
                performance_impact="low",
                impact_summary=(
                    "Eliminates duplicate attempts; expect lower p95 latency and unchanged "
                    "output quality. Requires a retry-policy and loop-guard fix in the caller."
                ),
                confidence_score=confidence,
                evidence=evidence,
                basis="standalone",
            )
        )

    return cap_recommendations(recs, RULE_TYPE, ctx)
