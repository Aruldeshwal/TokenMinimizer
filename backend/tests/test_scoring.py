"""Unit tests for priority scoring, confidence calibration, basis resolution, and KPIs."""

from __future__ import annotations

from dataclasses import dataclass

from backend.engine.detectors.base import RecommendationCreate, compute_recommendation_id
from backend.engine.scoring import (
    ConfidenceCaps,
    SpendTotals,
    aggregate_kpis,
    compute_confidence,
    compute_priority,
    resolve_basis,
    round_half_up,
    sort_recommendations,
)


@dataclass
class _FakeRec:
    id: str
    rule_type: str
    category: str
    service_name: str
    resource_identifier: str
    estimated_monthly_savings: float
    performance_impact: str
    confidence_score: int
    basis: str = "standalone"
    status: str = "pending"


def test_priority_formula_impact_multipliers_and_half_up_rounding() -> None:
    """Priority score applies 1.0/0.8/0.6 multipliers and rounds half-up to 2 decimals."""
    assert compute_priority(4820.50, 92, "low") == 4434.86
    assert compute_priority(1620.00, 84, "medium") == 1088.64
    assert compute_priority(1000.00, 80, "high") == 480.00
    # 1735.70 * 0.95 * 1.0 = 1648.915 -> rounds half-up to 1648.92
    assert compute_priority(1735.70, 95, "low") == 1648.92
    assert round_half_up(2.345, 2) == 2.35


def test_confidence_window_stability_clamps_and_drift_caps() -> None:
    """Confidence handles window days, p95/p50 spread, clamps (25..97), and drift caps."""
    caps = ConfidenceCaps()

    # Reference rightsizing: base 90, 30 days, p95/p50 = 1.4 -> 84
    assert compute_confidence(90, 30, 14.0, 10.0, False, caps) == 84

    # Window factor: 7 days -> 0.6 + 0.4 * 0.5 = 0.8 -> 90 * 0.8 = 72
    assert compute_confidence(90, 7, 10.0, 10.0, False, caps) == 72
    # 14 days == 30 days (window_factor saturates at 1.0)
    assert compute_confidence(90, 14, 10.0, 10.0, False, caps) == 90
    assert compute_confidence(90, 30, 10.0, 10.0, False, caps) == 90

    # Stability factor floor 0.75 at p95/p50 >= 2.5 -> 90 * 0.75 = 67.5 -> 68
    assert compute_confidence(90, 30, 30.0, 10.0, False, caps) == 68
    # Deterministic rules ignore p95/p50 stability spread
    assert compute_confidence(92, 30, 30.0, 10.0, True, caps) == 92

    # Clamps at 25 and 97
    assert compute_confidence(30, 0, 30.0, 10.0, False, caps) == 25
    assert compute_confidence(99, 30, 10.0, 10.0, True, caps) == 97

    # Drift caps apply after clamp
    assert compute_confidence(92, 30, 10.0, 10.0, True, caps, drift_quality="warning") == 85
    assert compute_confidence(92, 30, 10.0, 10.0, True, caps, drift_quality="critical") == 70
    assert compute_confidence(60, 30, 10.0, 10.0, True, caps, drift_quality="critical") == 60


def test_deterministic_tie_breakers_and_id_hashing() -> None:
    """Sorting breaks ties deterministically by savings desc, confidence desc, id asc."""
    r1 = _FakeRec("rec_b", "r", "infra", "svc", "res1", 200.0, "low", 80)
    r2 = _FakeRec("rec_a", "r", "infra", "svc", "res2", 200.0, "low", 80)
    # Same priority (160.0), higher savings wins: 200*0.8=160 vs 160*1.0=160
    r3 = _FakeRec("rec_c", "r", "infra", "svc", "res3", 160.0, "low", 100)
    ordered = sort_recommendations([r3, r1, r2], sort_by="priority")
    assert [r.id for r in ordered] == ["rec_a", "rec_b", "rec_c"]

    id1 = compute_recommendation_id("ai_prompt_caching", "rag-support-bot", "model-x")
    id2 = compute_recommendation_id("ai_prompt_caching", "rag-support-bot", "model-x")
    assert id1 == id2
    assert id1.startswith("rec_") and len(id1) == 14


def test_resolve_basis_enforces_incremental_to_on_overlapping_resource() -> None:
    """Overlapping Graviton or schedule on a rightsized instance becomes incremental_to."""
    rs = RecommendationCreate(
        id="rec_rs001",
        rule_type="infra_rightsizing",
        category="infra",
        service_name="checkout-api",
        resource_identifier="i-shared",
        title="Rightsize",
        rationale="r",
        estimated_monthly_savings=500.0,
        performance_impact="low",
        impact_summary="i",
        confidence_score=90,
        evidence={"current_monthly_cost": 1000.0, "projected_monthly_cost": 500.0},
    )
    fm = RecommendationCreate(
        id="rec_fm001",
        rule_type="infra_family_migration",
        category="infra",
        service_name="checkout-api",
        resource_identifier="i-shared",
        title="Migrate to Graviton",
        rationale="r",
        estimated_monthly_savings=200.0,
        performance_impact="low",
        impact_summary="i",
        confidence_score=82,
        evidence={"current_monthly_cost": 1000.0, "projected_monthly_cost": 800.0},
    )
    resolved = resolve_basis([rs, fm])
    assert resolved[0].basis == "standalone"
    assert resolved[1].basis == "incremental_to:rec_rs001"
    assert resolved[1].estimated_monthly_savings == 100.00
    assert resolved[1].evidence["current_monthly_cost"] == 500.00
    assert resolved[1].evidence["projected_monthly_cost"] == 400.00


def test_aggregate_kpis_matches_reference_truth_table_arithmetic() -> None:
    """KPI aggregation matches scoring_model.md section 5 on the 12-item reference totals."""
    items = [
        _FakeRec(
            "r01", "ai_prompt_caching", "ai", "rag", "m", 4820.50, "low", 92, status="pending"
        ),
        _FakeRec(
            "r02", "ai_retry_loop_waste", "ai", "rag", "m", 2464.30, "low", 88, status="accepted"
        ),
        _FakeRec(
            "r03", "infra_schedule", "infra", "etl", "i", 1735.70, "low", 95, status="accepted"
        ),
        _FakeRec(
            "r04", "ai_model_routing", "ai", "doc", "m", 2410.00, "medium", 80, status="rejected"
        ),
        _FakeRec(
            "r05", "infra_rightsizing", "infra", "api", "i", 1620.00, "medium", 84, status="pending"
        ),
        _FakeRec(
            "r06", "infra_commitment", "infra", "acct", "a", 1240.00, "low", 78, status="pending"
        ),
        _FakeRec(
            "r07", "ai_batch_offload", "ai", "doc", "m", 1270.00, "medium", 76, status="pending"
        ),
        _FakeRec(
            "r08",
            "infra_family_migration",
            "infra",
            "api",
            "i",
            760.00,
            "low",
            82,
            status="pending",
        ),
        _FakeRec(
            "r09", "ai_context_trimming", "ai", "rag", "m", 790.00, "medium", 68, status="pending"
        ),
        _FakeRec(
            "r10", "ai_model_routing", "ai", "rag", "m", 610.00, "medium", 81, status="pending"
        ),
        _FakeRec(
            "r11",
            "ai_provisioned_throughput",
            "ai",
            "rag",
            "m",
            480.00,
            "medium",
            70,
            status="pending",
        ),
        _FakeRec(
            "r12",
            "infra_consolidation",
            "infra",
            "etl",
            "g",
            249.50,
            "medium",
            74,
            status="pending",
        ),
        _FakeRec(
            "r13", "infra_rightsizing", "infra", "old", "x", 999.00, "low", 90, status="resolved"
        ),
    ]
    spend = SpendTotals(infra_spend=41000.00, ai_spend=23200.00, total_monthly_spend=64200.00)
    kpis = aggregate_kpis(items, spend)

    assert kpis.potential_monthly_savings == 18450.00
    assert kpis.accepted_monthly_savings == 4200.00
    assert kpis.savings_pct_of_spend == 28.7
    assert kpis.ai_waste_usd == 7284.80
    assert kpis.ai_waste_percentage == 31.4
    assert kpis.recommendation_counts.pending == 9
    assert kpis.recommendation_counts.accepted == 2
    assert kpis.recommendation_counts.rejected == 1
    assert kpis.recommendation_counts.resolved == 1
