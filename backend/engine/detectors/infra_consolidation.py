"""R5: Instance fleet consolidation detector for under-utilized instance groups."""

from __future__ import annotations

import math

import duckdb

from backend.engine.attribution import InstancePrice
from backend.engine.detectors.base import (
    DetectionContext,
    RecommendationCreate,
    cap_recommendations,
    compute_recommendation_id,
    get_confidence_caps,
    get_service_drift_quality,
)
from backend.engine.scoring import compute_confidence, round_half_up

RULE_TYPE = "infra_consolidation"


def detect(con: duckdb.DuckDBPyConnection, ctx: DetectionContext) -> list[RecommendationCreate]:
    """Return consolidation recommendations for groups of >=3 under-utilized instances."""
    cfg = ctx.rules[RULE_TYPE]
    min_days = int(ctx.rules["min_observation_days"])
    caps = get_confidence_caps(ctx)

    min_group = int(cfg["min_group_size"])
    max_cpu = float(cfg["max_p95_cpu"])
    max_mem = float(cfg["max_p95_mem"])
    max_comb_cpu = float(cfg["max_combined_utilization"]) / 100.0
    max_comb_mem = float(cfg["max_combined_mem_utilization"]) / 100.0
    hours_per_month = float(cfg["hours_per_month"])
    min_savings = float(cfg["min_savings_usd"])

    rows = con.execute(
        """
        SELECT
            resource_id,
            service_name,
            COALESCE(env, 'unknown') AS env,
            product_instance_type,
            pricing_term,
            monthly_cost,
            observation_days,
            p95_cpu_pct,
            p95_mem_pct
        FROM mart_resource_profile
        WHERE line_item_product_code IN ('AmazonEC2', 'AmazonRDS')
          AND product_instance_type IS NOT NULL
          AND observation_days >= ?
          AND p95_cpu_pct IS NOT NULL
          AND p95_mem_pct IS NOT NULL
          AND p95_cpu_pct <= ?
          AND p95_mem_pct <= ?
        ORDER BY service_name, env, resource_id
        """,
        [min_days, max_cpu, max_mem],
    ).fetchall()

    # Group eligible instances by (service_name, env, family)
    groups: dict[
        tuple[str, str, str], list[tuple[InstancePrice, float, int, float, float, str]]
    ] = {}
    for _rid, svc, env, itype, term, mcost, obs_days, p95_cpu, p95_mem in rows:
        inst = ctx.prices.instances.get(itype)
        if inst is None:
            continue
        key = (svc, env, inst.family)
        groups.setdefault(key, []).append(
            (inst, float(mcost), int(obs_days), float(p95_cpu), float(p95_mem), str(term))
        )

    # Index candidate targets per (family, arch)
    family_candidates: dict[tuple[str, str], list[InstancePrice]] = {}
    for inst in ctx.prices.instances.values():
        family_candidates.setdefault((inst.family, inst.arch), []).append(inst)

    recs: list[RecommendationCreate] = []
    for (svc, env, family), members in sorted(groups.items()):
        if len(members) < min_group:
            continue
        terms = {m[5] for m in members}
        arches = {m[0].arch for m in members}
        if len(terms) != 1 or len(arches) != 1:
            continue
        arch = next(iter(arches))

        req_vcpu = sum(m[0].vcpu * (m[3] / 100.0) for m in members)
        req_mem = sum(m[0].memory_gib * (m[4] / 100.0) for m in members)
        cur_monthly = sum(m[1] for m in members) * ctx.scale
        od_monthly_sum = sum(m[0].on_demand_hourly_usd * hours_per_month for m in members)
        if od_monthly_sum <= 0:
            continue
        blended_rate = cur_monthly / od_monthly_sum

        best: tuple[float, InstancePrice, int] | None = None
        for cand in family_candidates.get((family, arch), []):
            target_count = max(1, math.ceil(req_vcpu / (cand.vcpu * max_comb_cpu)))
            if target_count > len(members) - 1:
                continue
            if req_mem > target_count * cand.memory_gib * max_comb_mem:
                continue
            target_monthly = (
                target_count * cand.on_demand_hourly_usd * hours_per_month * blended_rate
            )
            savings_val = round_half_up(cur_monthly - target_monthly, 2)
            if best is None or savings_val > best[0]:
                best = (savings_val, cand, target_count)

        if best is None:
            continue
        savings, target_inst, target_count = best
        if savings < min_savings:
            continue

        cur_monthly_r = round_half_up(cur_monthly, 2)
        proj_monthly_r = round_half_up(cur_monthly_r - savings, 2)
        comb_cpu_pct = round_half_up(req_vcpu / (target_count * target_inst.vcpu) * 100.0, 1)
        comb_mem_pct = round_half_up(req_mem / (target_count * target_inst.memory_gib) * 100.0, 1)
        min_obs_days = min(m[2] for m in members)
        drift_q = get_service_drift_quality(con, ctx, svc)
        confidence = compute_confidence(
            rule_base=int(cfg["confidence_base"]),
            observation_days=min_obs_days,
            p95=1.0,
            p50=1.0,
            deterministic=True,
            caps=caps,
            drift_quality=drift_q,
        )

        resource_id = f"{family}-group-{svc}"
        cur_types = sorted({m[0].instance_type for m in members})
        evidence = {
            "group_size": len(members),
            "current_instance_types": cur_types,
            "target_instance_type": target_inst.instance_type,
            "target_count": target_count,
            "current_monthly_cost": cur_monthly_r,
            "projected_monthly_cost": proj_monthly_r,
            "combined_p95_cpu_pct": comb_cpu_pct,
            "combined_p95_mem_pct": comb_mem_pct,
            "max_p95_cpu_pct": int(max_cpu),
            "env": env,
        }

        recs.append(
            RecommendationCreate(
                id=compute_recommendation_id(RULE_TYPE, svc, resource_id),
                rule_type=RULE_TYPE,
                category="infra",
                service_name=svc,
                resource_identifier=resource_id,
                title=(
                    f"Consolidate {len(members)}x {cur_types[0]} into "
                    f"{target_count}x {target_inst.instance_type} on {svc}"
                ),
                rationale=(
                    f"{len(members)} {cur_types[0]} instances in {svc} ({env}) run below "
                    f"{int(max_cpu)}% p95 CPU at ${cur_monthly_r:,.2f}/mo. Consolidating to "
                    f"{target_count}x {target_inst.instance_type} yields {comb_cpu_pct}% "
                    f"combined CPU and {comb_mem_pct}% memory utilization at "
                    f"${proj_monthly_r:,.2f}/mo."
                ),
                estimated_monthly_savings=savings,
                performance_impact="medium",
                impact_summary=(
                    "Changes deployment topology and failure domains; a rolling deployment "
                    "and capacity re-test are required before cutover."
                ),
                confidence_score=confidence,
                evidence=evidence,
                basis="standalone",
            )
        )

    return cap_recommendations(recs, RULE_TYPE, ctx)
