"""R2: Graviton (arm64) family migration detector for architecture-compatible x86 instances."""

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

RULE_TYPE = "infra_family_migration"


def detect(con: duckdb.DuckDBPyConnection, ctx: DetectionContext) -> list[RecommendationCreate]:
    """Return Graviton migration recommendations for tagged arm64-compatible x86 instances."""
    cfg = ctx.rules[RULE_TYPE]
    min_days = int(ctx.rules["min_observation_days"])
    caps = get_confidence_caps(ctx)

    rows = con.execute(
        """
        SELECT
            resource_id,
            service_name,
            product_instance_type,
            product_operating_system,
            arch_compatible,
            monthly_cost,
            observation_days,
            p95_cpu_pct,
            p95_mem_pct
        FROM mart_resource_profile
        WHERE line_item_product_code IN ('AmazonEC2', 'AmazonRDS')
          AND product_instance_type IS NOT NULL
        ORDER BY monthly_cost DESC, resource_id ASC
        """
    ).fetchall()

    recs: list[RecommendationCreate] = []
    for row in rows:
        (
            resource_id,
            service_name,
            instance_type,
            operating_system,
            arch_compatible,
            monthly_cost,
            obs_days,
            p95_cpu,
            p95_mem,
        ) = row

        if operating_system == "Windows":
            continue
        if obs_days < min_days:
            continue

        inst = ctx.prices.instances.get(instance_type)
        if inst is None or inst.arch != "x86_64" or inst.graviton_equivalent is None:
            continue

        arch_flag = (arch_compatible or "").strip().lower() == "true"
        if bool(cfg["require_arch_tag"]) and not arch_flag:
            continue
        if p95_cpu is None or p95_mem is None:
            continue
        if p95_cpu > float(cfg["max_p95_cpu"]) or p95_mem > float(cfg["max_p95_mem"]):
            continue

        target_inst = ctx.prices.instances.get(inst.graviton_equivalent)
        if target_inst is not None:
            discount = 1.0 - (target_inst.on_demand_hourly_usd / inst.on_demand_hourly_usd)
            target_name = target_inst.instance_type
        else:
            discount = float(cfg["fallback_discount"])
            target_name = inst.graviton_equivalent

        cur_monthly = round_half_up(float(monthly_cost) * ctx.scale, 2)
        savings = round_half_up(float(monthly_cost) * discount * ctx.scale, 2)
        if savings < float(cfg["min_savings_usd"]):
            continue

        proj_monthly = round_half_up(cur_monthly - savings, 2)
        discount_pct = round_half_up(discount * 100.0, 1)
        drift_q = get_service_drift_quality(con, ctx, service_name)
        confidence = compute_confidence(
            rule_base=int(cfg["confidence_base"]),
            observation_days=int(obs_days),
            p95=float(p95_cpu),
            p50=float(p95_cpu),
            deterministic=True,
            caps=caps,
            drift_quality=drift_q,
        )

        evidence = {
            "current_instance_type": inst.instance_type,
            "target_instance_type": target_name,
            "current_monthly_cost": cur_monthly,
            "projected_monthly_cost": proj_monthly,
            "p95_cpu_pct": round_half_up(float(p95_cpu), 1),
            "p95_mem_pct": round_half_up(float(p95_mem), 1),
            "arch_compatible_tag": arch_flag,
            "basis_rec_id": None,
            "discount_pct": discount_pct,
        }

        recs.append(
            RecommendationCreate(
                id=compute_recommendation_id(RULE_TYPE, service_name, resource_id),
                rule_type=RULE_TYPE,
                category="infra",
                service_name=service_name,
                resource_identifier=resource_id,
                title=f"Migrate {inst.instance_type} to Graviton {target_name} on {service_name}",
                rationale=(
                    f"{service_name} runs {inst.instance_type} on x86_64 and is tagged "
                    f"architecture-compatible. {target_name} offers the same vCPU/memory at "
                    f"{discount_pct}% lower on-demand price."
                ),
                estimated_monthly_savings=savings,
                performance_impact="low",
                impact_summary=(
                    "Same vCPU/memory on arm64; requires an arm64 container image or runtime "
                    "rebuild. No expected latency change."
                ),
                confidence_score=confidence,
                evidence=evidence,
                basis="standalone",
            )
        )

    return cap_recommendations(recs, RULE_TYPE, ctx)
