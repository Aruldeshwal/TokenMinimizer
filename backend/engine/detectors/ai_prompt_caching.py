"""R7: AI prompt caching detector for repeated uncached stable prompt prefixes."""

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

RULE_TYPE = "ai_prompt_caching"


def detect(con: duckdb.DuckDBPyConnection, ctx: DetectionContext) -> list[RecommendationCreate]:
    """Return prompt caching recommendations for repeated >=1024-token uncached prefixes."""
    cfg = ctx.rules[RULE_TYPE]
    caps = get_confidence_caps(ctx)
    min_prefix = int(cfg["min_prefix_tokens"])
    max_cached_share = float(cfg["max_already_cached_share"])
    min_reqs = int(cfg["min_requests"])
    min_repeat_rate = float(cfg["min_repeat_rate"])
    min_days = int(cfg["min_distinct_days"])
    ttl_seconds = int(cfg["ttl_seconds"])
    min_savings = float(cfg["min_savings_usd"])

    rows = con.execute(
        """
        WITH app_model_totals AS (
            SELECT
                tag_app,
                model_id,
                COUNT(*) AS total_reqs,
                SUM(cost_usd) AS total_model_cost,
                COUNT(DISTINCT usage_date) AS obs_days
            FROM stg_ai_requests
            WHERE supports_prompt_cache
            GROUP BY tag_app, model_id
        ),
        prefix_groups AS (
            SELECT
                tag_app,
                model_id,
                prompt_prefix_hash,
                COUNT(*) AS n_reqs,
                COUNT(DISTINCT usage_date) AS distinct_days,
                COUNT(DISTINCT CAST(floor(epoch(timestamp_utc) / ?) AS BIGINT)) AS writes,
                AVG(prefix_tokens) AS avg_prefix_tokens,
                AVG(input_tokens) AS avg_input_tokens,
                SUM(CASE WHEN cache_read_tokens > 0 THEN 1 ELSE 0 END) AS already_cached,
                ANY_VALUE(input_usd_per_1k) AS input_price,
                ANY_VALUE(cache_read_usd_per_1k) AS cache_read_price,
                ANY_VALUE(cache_write_usd_per_1k) AS cache_write_price,
                quantile_cont(latency_ms, 0.95) AS p95_latency_ms,
                quantile_cont(ttft_ms, 0.50) FILTER (WHERE ttft_ms IS NOT NULL) AS ttft_p50_ms
            FROM stg_ai_requests
            WHERE supports_prompt_cache
              AND prefix_tokens >= ?
              AND prompt_prefix_hash IS NOT NULL
            GROUP BY tag_app, model_id, prompt_prefix_hash
        )
        SELECT
            p.tag_app,
            p.model_id,
            p.prompt_prefix_hash,
            p.n_reqs,
            p.distinct_days,
            p.writes,
            p.avg_prefix_tokens,
            p.avg_input_tokens,
            p.already_cached,
            p.input_price,
            p.cache_read_price,
            p.cache_write_price,
            p.p95_latency_ms,
            p.ttft_p50_ms,
            t.total_reqs,
            t.total_model_cost,
            t.obs_days
        FROM prefix_groups AS p
        JOIN app_model_totals AS t
          ON p.tag_app = t.tag_app AND p.model_id = t.model_id
        ORDER BY p.tag_app ASC, p.model_id ASC, p.n_reqs DESC
        """,
        [ttl_seconds, min_prefix],
    ).fetchall()

    # Keep the highest-savings qualifying prefix per (tag_app, model_id) so IDs are unique
    best_by_app_model: dict[tuple[str, str], tuple[float, RecommendationCreate]] = {}
    for row in rows:
        (
            tag_app,
            model_id,
            prefix_hash,
            n_reqs,
            distinct_days,
            writes,
            avg_prefix_tokens,
            avg_input_tokens,
            already_cached,
            input_price,
            cache_read_price,
            cache_write_price,
            p95_latency,
            ttft_p50,
            total_reqs,
            total_model_cost,
            obs_days,
        ) = row

        if (already_cached / n_reqs) > max_cached_share:
            continue
        repeat_rate = n_reqs / total_reqs if total_reqs > 0 else 0.0
        if n_reqs < min_reqs and repeat_rate < min_repeat_rate:
            continue
        if distinct_days < min_days:
            continue

        cacheable_reads = max(0, int(n_reqs) - int(writes))
        prefix_k = float(avg_prefix_tokens) / 1000.0
        savings_per_read = prefix_k * (float(input_price) - float(cache_read_price))
        write_overhead = float(writes) * prefix_k * (float(cache_write_price) - float(input_price))
        raw_savings = cacheable_reads * savings_per_read - write_overhead
        savings = round_half_up(raw_savings * ctx.scale, 2)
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

        cur_monthly = round_half_up(float(total_model_cost) * ctx.scale, 2)
        proj_monthly = round_half_up(cur_monthly - savings, 2)
        repeat_pct = round_half_up(repeat_rate * 100.0, 1)
        daily_reqs = int(round_half_up(float(total_reqs) / max(1, ctx.window_days), 0))
        prefix_tok_int = int(round_half_up(float(avg_prefix_tokens), 0))

        evidence = {
            "prefix_hash": prefix_hash,
            "prefix_tokens": prefix_tok_int,
            "daily_requests": daily_reqs,
            "repeat_prefix_rate_pct": repeat_pct,
            "avg_input_tokens": int(round_half_up(float(avg_input_tokens), 0)),
            "cacheable_reads": cacheable_reads,
            "cache_writes": int(writes),
            "write_overhead_usd": round_half_up(write_overhead * ctx.scale, 2),
            "current_monthly_cost": cur_monthly,
            "projected_monthly_cost": proj_monthly,
            "p95_latency_ms": int(round_half_up(float(p95_latency or 0.0), 0)),
            "ttft_p50_ms": int(round_half_up(float(ttft_p50 or 0.0), 0)),
            "ttl_seconds": ttl_seconds,
        }

        rec = RecommendationCreate(
            id=compute_recommendation_id(RULE_TYPE, tag_app, model_id),
            rule_type=RULE_TYPE,
            category="ai",
            service_name=tag_app,
            resource_identifier=model_id,
            title=f"Enable prompt caching for {prefix_tok_int:,}-token prefix on {tag_app}",
            rationale=(
                f"{repeat_pct}% of {tag_app}'s {daily_reqs:,} daily requests on {model_id} "
                f"share an identical {prefix_tok_int:,}-token prefix (hash {prefix_hash}...) "
                f"with no cache reads. Cached reads bill at 10% of input price."
            ),
            estimated_monthly_savings=savings,
            performance_impact="low",
            impact_summary=(
                "Reduces time-to-first-token by roughly 30-40% for cache hits; "
                "no change to output quality."
            ),
            confidence_score=confidence,
            evidence=evidence,
            basis="standalone",
        )
        key = (tag_app, model_id)
        if key not in best_by_app_model or savings > best_by_app_model[key][0]:
            best_by_app_model[key] = (savings, rec)

    recs = [pair[1] for pair in best_by_app_model.values()]
    return cap_recommendations(recs, RULE_TYPE, ctx)
