"""R1: Infrastructure rightsizing detector based on p95 CPU and memory headroom ceilings."""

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

RULE_TYPE = "infra_rightsizing"


def _is_stable_resource_id(resource_id: str) -> bool:
    """Return True for stable EC2 (i-...) or RDS (db-...) resource identifiers."""
    return resource_id.startswith(("i-", "db-"))


def detect(con: duckdb.DuckDBPyConnection, ctx: DetectionContext) -> list[RecommendationCreate]:
    """Return rightsizing recommendations for steadily over-provisioned EC2/RDS instances."""
    cfg = ctx.rules[RULE_TYPE]
    min_days = int(ctx.rules["min_observation_days"])
    caps = get_confidence_caps(ctx)

    # Group price book instances into ascending ladders per (family, arch)
    ladders: dict[tuple[str, str], list[InstancePrice]] = {}
    for inst in ctx.prices.instances.values():
        ladders.setdefault((inst.family, inst.arch), []).append(inst)
    for ladder in ladders.values():
        ladder.sort(key=lambda i: (i.vcpu, i.memory_gib, i.on_demand_hourly_usd))

    rows = con.execute(
        """
        SELECT
            resource_id,
            service_name,
            env,
            line_item_product_code,
            product_instance_type,
            pricing_term,
            monthly_cost,
            observation_days,
            p50_cpu_pct,
            p95_cpu_pct,
            p95_mem_pct,
            p95_p50_cpu_ratio,
            db_connections_avg,
            insufficient_history
        FROM mart_resource_profile
        WHERE line_item_product_code IN ('AmazonEC2', 'AmazonRDS')
          AND product_instance_type IS NOT NULL
          AND pricing_term IN ('OnDemand', 'SavingsPlan')
        ORDER BY monthly_cost DESC, resource_id ASC
        """
    ).fetchall()

    recs: list[RecommendationCreate] = []
    for row in rows:
        (
            resource_id,
            service_name,
            env,
            product_code,
            instance_type,
            _pricing_term,
            monthly_cost,
            obs_days,
            p50_cpu,
            p95_cpu,
            p95_mem,
            spike_ratio,
            db_conns,
            insufficient_history,
        ) = row

        if not _is_stable_resource_id(resource_id):
            continue
        if insufficient_history or obs_days < min_days:
            continue
        if p50_cpu is None or p95_cpu is None or p95_mem is None or p50_cpu <= 0:
            continue
        if spike_ratio is None or spike_ratio > float(cfg["max_spike_ratio"]):
            continue
        if product_code == "AmazonRDS":
            if p95_mem > float(cfg["mem_p95_one_step"]):
                continue
            max_db = float(cfg["db_max_connections_ceiling"]) * float(cfg["db_max_connections_pct"])
            if db_conns is not None and db_conns > max_db:
                continue

        current_inst = ctx.prices.instances.get(instance_type)
        if current_inst is None:
            continue
        ladder = ladders.get((current_inst.family, current_inst.arch), [])
        if current_inst not in ladder:
            continue
        cur_idx = ladder.index(current_inst)
        if cur_idx == 0:
            continue

        req_vcpu = math.ceil(
            current_inst.vcpu * (p95_cpu / 100.0) / float(cfg["target_cpu_ceiling"])
        )
        req_mem = math.ceil(
            current_inst.memory_gib * (p95_mem / 100.0) / float(cfg["target_mem_ceiling"])
        )

        # Pick smallest satisfying target whose step count matches utilization eligibility
        selected: tuple[int, InstancePrice] | None = None
        for idx in range(cur_idx):
            cand = ladder[idx]
            if cand.vcpu < req_vcpu or cand.memory_gib < req_mem:
                continue
            steps = cur_idx - idx
            if steps == 1:
                eligible = p95_cpu <= float(cfg["cpu_p95_one_step"]) and p95_mem <= float(
                    cfg["mem_p95_one_step"]
                )
            else:
                eligible = p95_cpu <= float(cfg["cpu_p95_multi_step"]) and p95_mem <= float(
                    cfg["mem_p95_multi_step"]
                )
            if eligible:
                selected = (steps, cand)
                break

        if selected is None:
            continue

        steps, target_inst = selected
        ratio = target_inst.on_demand_hourly_usd / current_inst.on_demand_hourly_usd
        cur_monthly = round_half_up(float(monthly_cost) * ctx.scale, 2)
        proj_monthly = round_half_up(cur_monthly * ratio, 2)
        savings = round_half_up((float(monthly_cost) * (1.0 - ratio)) * ctx.scale, 2)
        min_threshold = min(
            float(cfg["min_savings_usd"]),
            cur_monthly * float(cfg["min_savings_pct"]),
        )
        if savings < min_threshold:
            continue

        impact = "medium" if (env == "prod" and steps >= 2) else "low"
        drift_q = get_service_drift_quality(con, ctx, service_name)
        confidence = compute_confidence(
            rule_base=int(cfg["confidence_base"]),
            observation_days=int(obs_days),
            p95=float(p95_cpu),
            p50=float(p50_cpu),
            deterministic=False,
            caps=caps,
            drift_quality=drift_q,
        )

        proj_cpu = round_half_up(p95_cpu * (current_inst.vcpu / target_inst.vcpu), 1)
        proj_mem = round_half_up(p95_mem * (current_inst.memory_gib / target_inst.memory_gib), 1)
        mem_headroom = round_half_up(100.0 - proj_mem, 1)
        pct_lower = round_half_up((1.0 - ratio) * 100.0, 1)
        p95_cpu_r = round_half_up(p95_cpu, 1)
        p95_mem_r = round_half_up(p95_mem, 1)

        evidence = {
            "current_instance_type": current_inst.instance_type,
            "target_instance_type": target_inst.instance_type,
            "current_monthly_cost": cur_monthly,
            "projected_monthly_cost": proj_monthly,
            "p95_cpu_pct": p95_cpu_r,
            "p95_mem_pct": p95_mem_r,
            "projected_p95_cpu_pct": proj_cpu,
            "projected_p95_mem_pct": proj_mem,
            "observation_days": int(obs_days),
            "p95_p50_cpu_ratio": round_half_up(float(spike_ratio), 2),
            "savings_pct": pct_lower,
            "mem_headroom_pct": mem_headroom,
        }

        recs.append(
            RecommendationCreate(
                id=compute_recommendation_id(RULE_TYPE, service_name, resource_id),
                rule_type=RULE_TYPE,
                category="infra",
                service_name=service_name,
                resource_identifier=resource_id,
                title=(
                    f"Rightsize {current_inst.instance_type} to "
                    f"{target_inst.instance_type} on {service_name}"
                ),
                rationale=(
                    f"{service_name} ran {current_inst.instance_type} at p95 CPU {p95_cpu_r}% "
                    f"and p95 memory {p95_mem_r}% over {int(obs_days)} days. "
                    f"{target_inst.instance_type} provides equivalent vCPU/memory headroom at "
                    f"{pct_lower}% lower effective cost."
                ),
                estimated_monthly_savings=savings,
                performance_impact=impact,
                impact_summary=(
                    f"p95 CPU expected to move from {p95_cpu_r}% to ~{proj_cpu}% on "
                    f"{target_inst.instance_type}; memory headroom {mem_headroom}%."
                ),
                confidence_score=confidence,
                evidence=evidence,
                basis="standalone",
            )
        )

    return cap_recommendations(recs, RULE_TYPE, ctx)
