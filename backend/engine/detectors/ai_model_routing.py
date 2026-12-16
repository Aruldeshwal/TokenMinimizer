"""R6: AI model routing detector for short, structured, low-variance tasks."""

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

RULE_TYPE = "ai_model_routing"


def detect(con: duckdb.DuckDBPyConnection, ctx: DetectionContext) -> list[RecommendationCreate]:
    """Return model routing recommendations for simple structured subsets on premium/balanced."""
    cfg = ctx.rules[RULE_TYPE]
    caps = get_confidence_caps(ctx)
    eligible_tiers = tuple(str(t) for t in cfg["eligible_tiers"])
    max_out = int(cfg["max_output_tokens"])
    max_unclass_in = int(cfg["max_unclassified_input_tokens"])
    max_cv = float(cfg["max_output_cv"])
    min_simple_share = float(cfg["min_simple_share"])
    min_savings = float(cfg["min_savings_usd"])
    min_spend_share = float(cfg["min_share_of_model_spend"])

    app_models = con.execute(
        """
        SELECT
            tag_app,
            model_id,
            SUM(cost_usd) AS total_cost,
            COUNT(*) AS total_reqs,
            COUNT(DISTINCT usage_date) AS obs_days
        FROM stg_ai_requests
        WHERE tier IN ?
        GROUP BY tag_app, model_id
        ORDER BY total_cost DESC, tag_app ASC, model_id ASC
        """,
        [eligible_tiers],
    ).fetchall()

    recs: list[RecommendationCreate] = []
    for tag_app, source_model, total_cost, total_reqs, obs_days in app_models:
        if not total_reqs or total_cost <= 0:
            continue

        pairs = [p for p in ctx.prices.routing_matrix if p.source_model_id == source_model]
        if not pairs:
            continue

        best_candidate: tuple[float, RecommendationCreate] | None = None
        for pair in pairs:
            target = ctx.prices.models.get(pair.target_model_id)
            if target is None:
                continue

            task_list = [c for c in pair.task_classes if c not in ("agent", "reasoning")]
            if not task_list:
                continue
            placeholders = ", ".join(["?"] * len(task_list))

            stats_row = con.execute(
                f"""
                WITH simple AS (
                    SELECT
                        request_id,
                        prompt_hash,
                        input_tokens,
                        output_tokens,
                        cost_usd,
                        task_class,
                        (
                            (input_tokens / 1000.0) * ?
                            + (output_tokens / 1000.0) * ?
                        ) AS target_cost
                    FROM stg_ai_requests
                    WHERE tag_app = ?
                      AND model_id = ?
                      AND status_code = 200
                      AND output_tokens > 0
                      AND output_tokens <= ?
                      AND COALESCE(task_class, '') NOT IN ('agent', 'reasoning')
                      AND (
                          task_class IN ({placeholders})
                          OR (
                              task_class IS NULL
                              AND input_tokens <= ?
                              AND agent_step_index = 1
                          )
                      )
                )
                SELECT
                    COUNT(*) AS simple_count,
                    quantile_cont(input_tokens, 0.95) AS p95_input,
                    quantile_cont(output_tokens, 0.95) AS p95_output,
                    STDDEV_SAMP(output_tokens) / NULLIF(AVG(output_tokens), 0.0) AS output_cv,
                    COALESCE(SUM(GREATEST(0.0, cost_usd - target_cost)), 0.0) AS raw_savings,
                    COALESCE(SUM(cost_usd), 0.0) AS simple_current_cost,
                    COUNT(*) FILTER (WHERE task_class IS NOT NULL) AS classified_count,
                    ANY_VALUE(task_class) FILTER (WHERE task_class IS NOT NULL) AS top_task
                FROM simple
                """,
                [
                    target.input_usd_per_1k,
                    target.output_usd_per_1k,
                    tag_app,
                    source_model,
                    max_out,
                    *task_list,
                    max_unclass_in,
                ],
            ).fetchone()

            if stats_row is None or not stats_row[0]:
                continue
            (
                simple_count,
                p95_input,
                p95_output,
                output_cv,
                raw_savings,
                _simple_cur_cost,
                classified_count,
                top_task,
            ) = stats_row

            if p95_input is None or target.context_window_tokens < p95_input:
                continue
            cv_val = float(output_cv or 0.0)
            if cv_val >= max_cv:
                continue

            simple_share = float(simple_count) / float(total_reqs)
            savings = round_half_up(float(raw_savings) * ctx.scale, 2)
            if simple_share < min_simple_share and savings < min_savings:
                continue
            if savings < min_savings or savings < (float(total_cost) * ctx.scale * min_spend_share):
                continue

            base_conf = int(cfg["confidence_base"])
            if classified_count and classified_count > 0:
                base_conf += int(cfg["task_class_bonus"])
            if cv_val > float(cfg["high_cv_penalty_threshold"]):
                base_conf -= int(cfg["high_cv_penalty"])

            drift_q = get_service_drift_quality(con, ctx, tag_app, model_id=source_model)
            confidence = compute_confidence(
                rule_base=base_conf,
                observation_days=int(obs_days),
                p95=1.0,
                p50=1.0,
                deterministic=True,
                caps=caps,
                drift_quality=drift_q,
            )

            sample_rows = con.execute(
                f"""
                SELECT DISTINCT prompt_hash
                FROM stg_ai_requests
                WHERE tag_app = ?
                  AND model_id = ?
                  AND status_code = 200
                  AND output_tokens > 0
                  AND output_tokens <= ?
                  AND (
                      task_class IN ({placeholders})
                      OR (task_class IS NULL AND input_tokens <= ? AND agent_step_index = 1)
                  )
                ORDER BY prompt_hash
                LIMIT 10
                """,
                [tag_app, source_model, max_out, *task_list, max_unclass_in],
            ).fetchall()
            sampled_hashes = [r[0] for r in sample_rows]

            cur_monthly = round_half_up(float(total_cost) * ctx.scale, 2)
            proj_monthly = round_half_up(cur_monthly - savings, 2)
            share_pct = round_half_up(simple_share * 100.0, 1)
            daily_simple = int(round_half_up(float(simple_count) / max(1, ctx.window_days), 0))
            p95_out_int = int(round_half_up(float(p95_output or 0.0), 0))
            cv_r = round_half_up(cv_val, 2)
            unit_cut_pct = round_half_up(
                (1.0 - (target.input_usd_per_1k / ctx.prices.models[source_model].input_usd_per_1k))
                * 100.0,
                1,
            )
            task_label = str(top_task or "short-output")
            sample_n = len(sampled_hashes)

            evidence = {
                "source_model": source_model,
                "target_model": target.model_id,
                "simple_request_share_pct": share_pct,
                "daily_simple_requests": daily_simple,
                "p95_completion_tokens": p95_out_int,
                "completion_cv": cv_r,
                "current_monthly_cost": cur_monthly,
                "projected_monthly_cost": proj_monthly,
                "task_class": task_label,
                "quality_risk": pair.quality_risk,
                "sampled_prompt_hashes": sampled_hashes,
                "unit_cost_reduction_pct": unit_cut_pct,
                "sample_count": sample_n,
            }

            rec = RecommendationCreate(
                id=compute_recommendation_id(RULE_TYPE, tag_app, source_model),
                rule_type=RULE_TYPE,
                category="ai",
                service_name=tag_app,
                resource_identifier=source_model,
                title=(
                    f"Route {share_pct}% of {tag_app} {source_model} traffic "
                    f"to {target.display_name}"
                ),
                rationale=(
                    f"{share_pct}% of {tag_app}'s {source_model} requests ({daily_simple}/day) "
                    f"return short structured outputs (p95 {p95_out_int} tokens, CV {cv_r}) "
                    f"typical of {task_label}. Routing them to {target.model_id} cuts unit cost "
                    f"by {unit_cut_pct}%."
                ),
                estimated_monthly_savings=savings,
                performance_impact="medium",
                impact_summary=(
                    f"Expected quality parity on short structured outputs; residual risk on edge "
                    f"cases. Validate with a shadow eval on {sample_n} sampled prompts before "
                    f"rollout."
                ),
                confidence_score=confidence,
                evidence=evidence,
                basis="standalone",
            )
            if best_candidate is None or savings > best_candidate[0]:
                best_candidate = (savings, rec)

        if best_candidate is not None:
            recs.append(best_candidate[1])

    return cap_recommendations(recs, RULE_TYPE, ctx)
