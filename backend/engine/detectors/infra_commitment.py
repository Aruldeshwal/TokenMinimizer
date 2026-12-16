"""R4: Account-level Savings Plan coverage and utilization detector."""

from __future__ import annotations

import duckdb

from backend.engine.detectors.base import (
    DetectionContext,
    RecommendationCreate,
    cap_recommendations,
    compute_recommendation_id,
    get_confidence_caps,
)
from backend.engine.scoring import compute_confidence, round_half_up

RULE_TYPE = "infra_commitment"


def detect(con: duckdb.DuckDBPyConnection, ctx: DetectionContext) -> list[RecommendationCreate]:
    """Return account-level Savings Plan buy or over-commitment warnings."""
    cfg = ctx.rules[RULE_TYPE]
    min_days = int(cfg["min_days"])
    caps = get_confidence_caps(ctx)
    eligible_codes = [str(c) for c in cfg["eligible_product_codes"]]
    placeholders = ", ".join(["?"] * len(eligible_codes))

    summary_row = con.execute(
        f"""
        SELECT
            COALESCE(SUM(effective_cost), 0.0) AS eligible_spend,
            COALESCE(SUM(effective_cost) FILTER (WHERE is_covered), 0.0) AS covered_spend,
            COUNT(DISTINCT usage_date) AS obs_days,
            COUNT(DISTINCT usage_hour) AS obs_hours,
            MAX(savings_plan_total_commitment_to_date) AS total_commit,
            MAX(savings_plan_used_commitment) AS used_commit
        FROM stg_cur
        WHERE line_item_product_code IN ({placeholders})
        """,
        eligible_codes,
    ).fetchone()

    if summary_row is None:
        return []
    eligible_raw, covered_raw, obs_days, obs_hours, total_commit, used_commit = summary_row
    if not obs_days or obs_days < min_days or not obs_hours or eligible_raw <= 0:
        return []

    hourly_row = con.execute(
        f"""
        WITH hourly AS (
            SELECT usage_hour, SUM(effective_cost) AS hourly_spend
            FROM stg_cur
            WHERE line_item_product_code IN ({placeholders})
            GROUP BY usage_hour
        )
        SELECT
            quantile_cont(hourly_spend, 0.10) AS p10_hourly,
            quantile_cont(hourly_spend, 0.50) AS p50_hourly
        FROM hourly
        """,
        eligible_codes,
    ).fetchone()
    if hourly_row is None or hourly_row[0] is None:
        return []
    baseline_hourly, p50_hourly = float(hourly_row[0]), float(hourly_row[1] or 0.0)

    eligible_monthly = round_half_up(float(eligible_raw) * ctx.scale, 2)
    covered_monthly = round_half_up(float(covered_raw) * ctx.scale, 2)
    coverage_ratio = float(covered_raw) / float(eligible_raw)
    covered_hourly_avg = float(covered_raw) / float(obs_hours)
    plan_util = (
        float(used_commit) / float(total_commit)
        if total_commit is not None and float(total_commit) > 0 and used_commit is not None
        else None
    )

    term_id = str(cfg["term_id"])
    term = ctx.prices.commitment_terms.get(term_id)
    if term is None:
        return []

    recs: list[RecommendationCreate] = []
    min_savings = float(cfg["min_savings_usd"])

    # Direction 1: under-covered
    if (
        coverage_ratio < float(cfg["undercovered_threshold"])
        and (baseline_hourly * 8760.0 / 12.0) >= min_savings
    ):
        proposed_hourly = max(
            0.0, float(cfg["target_coverage"]) * baseline_hourly - covered_hourly_avg
        )
        savings = round_half_up(
            (proposed_hourly * 8760.0 * term.discount_rate / 12.0) * ctx.scale, 2
        )
        if savings >= min_savings:
            confidence = compute_confidence(
                rule_base=int(cfg["confidence_base_undercovered"]),
                observation_days=int(obs_days),
                p95=1.0,
                p50=1.0,
                deterministic=True,
                caps=caps,
            )
            cov_pct = round_half_up(coverage_ratio * 100.0, 1)
            disc_pct = round_half_up(term.discount_rate * 100.0, 1)
            baseline_r = round_half_up(baseline_hourly, 2)
            proposed_r = round_half_up(proposed_hourly, 2)

            evidence = {
                "eligible_monthly_spend": eligible_monthly,
                "covered_monthly_spend": covered_monthly,
                "coverage_ratio": round_half_up(coverage_ratio, 4),
                "coverage_pct": cov_pct,
                "baseline_hourly_usd": baseline_r,
                "p50_hourly_usd": round_half_up(p50_hourly, 2),
                "proposed_hourly_commitment": proposed_r,
                "term_id": term.term_id,
                "discount_rate": term.discount_rate,
                "discount_pct": disc_pct,
                "direction": "under_covered",
                "plan_utilization": round_half_up(plan_util, 4) if plan_util is not None else None,
            }
            recs.append(
                RecommendationCreate(
                    id=compute_recommendation_id(RULE_TYPE, "account", "account:under_covered"),
                    rule_type=RULE_TYPE,
                    category="infra",
                    service_name="account",
                    resource_identifier="account:under_covered",
                    title=(
                        f"Purchase ${proposed_r:,.2f}/hr 1-yr Compute Savings Plan "
                        f"({cov_pct}% current coverage)"
                    ),
                    rationale=(
                        f"Only {cov_pct}% of steady-state eligible compute "
                        f"(${eligible_monthly:,.2f}/mo) is covered. The p10 hourly spend of "
                        f"${baseline_r:,.2f} supports a 1-yr no-upfront Compute Savings Plan "
                        f"saving ~{disc_pct}% on the uncovered floor."
                    ),
                    estimated_monthly_savings=savings,
                    performance_impact="low",
                    impact_summary=(
                        "1-year commitment; if steady-state spend drops more than 20%, the "
                        "commitment becomes a loss. No performance change."
                    ),
                    confidence_score=confidence,
                    evidence=evidence,
                    basis="standalone",
                )
            )

    # Direction 2: over-committed
    if (
        coverage_ratio >= float(cfg["overcommitted_threshold"])
        and plan_util is not None
        and plan_util < float(cfg["min_plan_utilization"])
    ):
        unused_hourly = max(0.0, covered_hourly_avg * (1.0 - plan_util))
        savings = round_half_up((unused_hourly * 8760.0 * term.discount_rate / 12.0) * ctx.scale, 2)
        if savings >= min_savings:
            confidence = compute_confidence(
                rule_base=int(cfg["confidence_base_overcommitted"]),
                observation_days=int(obs_days),
                p95=1.0,
                p50=1.0,
                deterministic=True,
                caps=caps,
            )
            util_pct = round_half_up(plan_util * 100.0, 1)
            cov_pct = round_half_up(coverage_ratio * 100.0, 1)
            unused_r = round_half_up(unused_hourly, 2)
            evidence = {
                "eligible_monthly_spend": eligible_monthly,
                "covered_monthly_spend": covered_monthly,
                "coverage_ratio": round_half_up(coverage_ratio, 4),
                "coverage_pct": cov_pct,
                "baseline_hourly_usd": round_half_up(baseline_hourly, 2),
                "p50_hourly_usd": round_half_up(p50_hourly, 2),
                "proposed_hourly_commitment": round_half_up(-unused_hourly, 2),
                "term_id": term.term_id,
                "discount_rate": term.discount_rate,
                "direction": "over_committed",
                "plan_utilization": round_half_up(plan_util, 4),
                "plan_utilization_pct": util_pct,
                "unused_hourly_usd": unused_r,
            }
            recs.append(
                RecommendationCreate(
                    id=compute_recommendation_id(RULE_TYPE, "account", "account:over_committed"),
                    rule_type=RULE_TYPE,
                    category="infra",
                    service_name="account",
                    resource_identifier="account:over_committed",
                    title=(
                        f"Reduce unused Savings Plan commitment (${unused_r:,.2f}/hr idle at "
                        f"{util_pct}% utilization)"
                    ),
                    rationale=(
                        f"Savings Plan coverage is {cov_pct}% of eligible compute "
                        f"(${eligible_monthly:,.2f}/mo), but commitment utilization is only "
                        f"{util_pct}%. Avoid renewing ${unused_r:,.2f}/hr of unused commitment."
                    ),
                    estimated_monthly_savings=savings,
                    performance_impact="low",
                    impact_summary=(
                        "1-year commitment; existing lock-in cannot be canceled early, so "
                        "savings apply at renewal. No performance change."
                    ),
                    confidence_score=confidence,
                    evidence=evidence,
                    basis="standalone",
                )
            )

    return cap_recommendations(recs, RULE_TYPE, ctx)
