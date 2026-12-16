"""Pure scoring, confidence calibration, basis resolution, and KPI aggregation."""

from __future__ import annotations

from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal, Protocol

from pydantic import BaseModel

IMPACT_MULTIPLIER: dict[str, float] = {
    "low": 1.0,
    "medium": 0.8,
    "high": 0.6,
}

IMPACT_ORDER: dict[str, int] = {
    "low": 0,
    "medium": 1,
    "high": 2,
}


class ConfidenceCaps(BaseModel):
    """Bounds and reconciliation drift caps for confidence scoring."""

    min: int = 25
    max: int = 97
    drift_warning_cap: int = 85
    drift_critical_cap: int = 70


class RecommendationCounts(BaseModel):
    """Recommendation status counts for the summary KPI block."""

    pending: int = 0
    accepted: int = 0
    rejected: int = 0
    resolved: int = 0


class SpendTotals(BaseModel):
    """Account-wide monthly spend totals passed into KPI aggregation."""

    infra_spend: float
    ai_spend: float
    total_monthly_spend: float


class SummaryKpis(BaseModel):
    """Computed KPI slice matching GET /summary definitions."""

    total_monthly_spend: float
    infra_spend: float
    ai_spend: float
    potential_monthly_savings: float
    accepted_monthly_savings: float
    savings_pct_of_spend: float
    ai_waste_usd: float
    ai_waste_percentage: float
    recommendation_counts: RecommendationCounts


class ScorableRecommendation(Protocol):
    """Structural protocol satisfied by RecommendationCreate and ORM Recommendation."""

    id: str
    rule_type: str
    category: str
    service_name: str
    resource_identifier: str
    estimated_monthly_savings: float
    performance_impact: str
    confidence_score: int
    basis: str


def round_half_up(value: float | Decimal, decimals: int = 2) -> float:
    """Round a numeric value using half-up semantics."""
    quant = Decimal("1") if decimals == 0 else Decimal(f"1e-{decimals}")
    return float(Decimal(str(value)).quantize(quant, rounding=ROUND_HALF_UP))


def compute_priority(savings: float, confidence: int, impact: str) -> float:
    """Compute priority_score = savings * (confidence / 100) * impact_multiplier."""
    if impact not in IMPACT_MULTIPLIER:
        raise ValueError(f"Unknown performance_impact: {impact}")
    rounded_savings = round_half_up(savings, 2)
    multiplier = IMPACT_MULTIPLIER[impact]
    return round_half_up(rounded_savings * (confidence / 100.0) * multiplier, 2)


def compute_confidence(
    rule_base: int,
    observation_days: int,
    p95: float,
    p50: float,
    deterministic: bool,
    caps: ConfidenceCaps,
    drift_quality: Literal["ok", "warning", "critical"] = "ok",
) -> int:
    """Compute calibrated confidence score with window, stability, clamp, and drift caps."""
    window_factor = 0.6 + 0.4 * min(1.0, max(0, observation_days) / 14.0)
    if deterministic or p50 <= 0.0:
        stability_factor = 1.0
    else:
        spike = max(0.0, (p95 / p50) - 1.0)
        stability_factor = 1.0 - 0.25 * min(1.0, spike / 1.5)

    raw_score = int(round_half_up(rule_base * window_factor * stability_factor, 0))
    clamped = max(caps.min, min(caps.max, raw_score))

    if drift_quality == "critical":
        clamped = min(clamped, caps.drift_critical_cap)
    elif drift_quality == "warning":
        clamped = min(clamped, caps.drift_warning_cap)
    return clamped


def resolve_basis[T: ScorableRecommendation](recommendations: list[T]) -> list[T]:
    """Enforce no-double-counting incremental_to basis for overlapping infra recommendations."""
    by_resource: dict[tuple[str, str], dict[str, T]] = {}
    for rec in recommendations:
        key = (rec.service_name, rec.resource_identifier)
        by_resource.setdefault(key, {})[rec.rule_type] = rec

    for group in by_resource.values():
        rs = group.get("infra_rightsizing")
        if rs is None:
            continue

        # Family migration on top of rightsizing uses projected post-rightsizing monthly cost
        fm = group.get("infra_family_migration")
        if fm is not None:
            rs_ev = getattr(rs, "evidence", {})
            fm_ev = getattr(fm, "evidence", {})
            proj_after_rs = rs_ev.get("projected_monthly_cost")
            cur_cost = rs_ev.get("current_monthly_cost")
            if (
                fm.basis == "standalone"
                and isinstance(proj_after_rs, (int, float))
                and isinstance(cur_cost, (int, float))
                and cur_cost > 0
            ):
                scale_ratio = float(proj_after_rs) / float(cur_cost)
                new_savings = round_half_up(fm.estimated_monthly_savings * scale_ratio, 2)
                fm.estimated_monthly_savings = new_savings
                fm.basis = f"incremental_to:{rs.id}"
                if isinstance(fm_ev, dict):
                    fm_ev["current_monthly_cost"] = round_half_up(float(proj_after_rs), 2)
                    fm_ev["projected_monthly_cost"] = round_half_up(
                        float(proj_after_rs) - new_savings, 2
                    )
                    fm_ev["basis_rec_id"] = rs.id

        # Schedule on top of rightsizing also uses projected post-rightsizing monthly cost
        sched = group.get("infra_schedule")
        if sched is not None and sched.basis == "standalone":
            rs_ev = getattr(rs, "evidence", {})
            sched_ev = getattr(sched, "evidence", {})
            proj_after_rs = rs_ev.get("projected_monthly_cost")
            cur_cost = rs_ev.get("current_monthly_cost")
            if (
                isinstance(proj_after_rs, (int, float))
                and isinstance(cur_cost, (int, float))
                and cur_cost > 0
            ):
                scale_ratio = float(proj_after_rs) / float(cur_cost)
                new_savings = round_half_up(sched.estimated_monthly_savings * scale_ratio, 2)
                sched.estimated_monthly_savings = new_savings
                sched.basis = f"incremental_to:{rs.id}"
                if isinstance(sched_ev, dict):
                    sched_ev["current_monthly_cost"] = round_half_up(float(proj_after_rs), 2)
                    sched_ev["projected_monthly_cost"] = round_half_up(
                        float(proj_after_rs) - new_savings, 2
                    )

    return recommendations


def sort_recommendations[T: ScorableRecommendation](
    recommendations: Sequence[T],
    sort_by: str = "priority",
) -> list[T]:
    """Return deterministically sorted recommendations for the requested sort mode."""

    def _priority(rec: T) -> float:
        return compute_priority(
            rec.estimated_monthly_savings,
            rec.confidence_score,
            rec.performance_impact,
        )

    if sort_by == "savings":
        return sorted(
            recommendations,
            key=lambda r: (-float(r.estimated_monthly_savings), -r.confidence_score, r.id),
        )
    if sort_by == "confidence":
        return sorted(
            recommendations,
            key=lambda r: (-r.confidence_score, -float(r.estimated_monthly_savings), r.id),
        )
    if sort_by == "impact":
        return sorted(
            recommendations,
            key=lambda r: (
                IMPACT_ORDER.get(r.performance_impact, 99),
                -_priority(r),
                r.id,
            ),
        )
    return sorted(
        recommendations,
        key=lambda r: (
            -_priority(r),
            -float(r.estimated_monthly_savings),
            -r.confidence_score,
            r.id,
        ),
    )


def aggregate_kpis(recommendations: Sequence[object], spend: SpendTotals) -> SummaryKpis:
    """Compute executive summary KPIs from persisted recommendations and spend totals."""
    counts = RecommendationCounts()
    potential = 0.0
    accepted = 0.0
    ai_waste = 0.0

    for rec in recommendations:
        status = getattr(rec, "status", "pending")
        savings = float(getattr(rec, "estimated_monthly_savings", 0.0))
        rule_type = getattr(rec, "rule_type", "")

        if status == "pending":
            counts.pending += 1
        elif status == "accepted":
            counts.accepted += 1
            accepted += savings
        elif status == "rejected":
            counts.rejected += 1
        elif status == "resolved":
            counts.resolved += 1

        if status != "resolved":
            potential += savings
            if rule_type in ("ai_prompt_caching", "ai_retry_loop_waste"):
                ai_waste += savings

    potential_r = round_half_up(potential, 2)
    accepted_r = round_half_up(accepted, 2)
    ai_waste_r = round_half_up(ai_waste, 2)

    savings_pct = (
        round_half_up(potential_r / spend.total_monthly_spend * 100.0, 1)
        if spend.total_monthly_spend > 0
        else 0.0
    )
    ai_waste_pct = (
        round_half_up(ai_waste_r / spend.ai_spend * 100.0, 1) if spend.ai_spend > 0 else 0.0
    )

    return SummaryKpis(
        total_monthly_spend=round_half_up(spend.total_monthly_spend, 2),
        infra_spend=round_half_up(spend.infra_spend, 2),
        ai_spend=round_half_up(spend.ai_spend, 2),
        potential_monthly_savings=potential_r,
        accepted_monthly_savings=accepted_r,
        savings_pct_of_spend=savings_pct,
        ai_waste_usd=ai_waste_r,
        ai_waste_percentage=ai_waste_pct,
        recommendation_counts=counts,
    )
