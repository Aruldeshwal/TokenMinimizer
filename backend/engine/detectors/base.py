"""Shared detector contracts, deterministic ID hashing, config loader, and registry."""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

import duckdb
import yaml
from pydantic import BaseModel

from backend.engine.attribution import PriceBooks, ReconciliationSummary
from backend.engine.scoring import ConfidenceCaps

logger = logging.getLogger(__name__)

DetectorFn = Callable[[duckdb.DuckDBPyConnection, "DetectionContext"], list["RecommendationCreate"]]


class RuleConfigError(ValueError):
    """Raised when rules.yaml is missing, malformed, or lacks required thresholds."""


class DetectionContext(BaseModel):
    """Immutable context passed into every pure rule detector."""

    run_id: str
    window_start: datetime
    window_end: datetime
    window_days: int
    scale: float
    rules: dict[str, Any]
    prices: PriceBooks
    reconciliation: ReconciliationSummary


class RecommendationCreate(BaseModel):
    """Normalized detector output before persistence and priority scoring."""

    id: str
    rule_type: str
    category: Literal["infra", "ai"]
    service_name: str
    resource_identifier: str
    title: str
    rationale: str
    estimated_monthly_savings: float
    performance_impact: Literal["low", "medium", "high"]
    impact_summary: str
    confidence_score: int
    evidence: dict[str, Any]
    basis: str = "standalone"


def compute_recommendation_id(rule_type: str, service_name: str, resource_identifier: str) -> str:
    """Compute deterministic ID: rec_ + first 10 hex of sha256(rule|service|resource)."""
    payload = f"{rule_type}|{service_name}|{resource_identifier}"
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:10]
    return f"rec_{digest}"


def load_rules_config(path: Path) -> dict[str, Any]:
    """Load and validate rules.yaml threshold configuration."""
    if not path.is_file():
        raise RuleConfigError(f"Rules configuration not found: {path}")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise RuleConfigError(f"Invalid YAML in {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise RuleConfigError(f"Rules configuration must be a mapping: {path}")
    return raw


def get_confidence_caps(ctx: DetectionContext) -> ConfidenceCaps:
    """Extract ConfidenceCaps from ctx.rules."""
    cfg = ctx.rules.get("confidence", {})
    return ConfidenceCaps(
        min=int(cfg.get("min", 25)),
        max=int(cfg.get("max", 97)),
        drift_warning_cap=int(cfg.get("drift_warning_cap", 85)),
        drift_critical_cap=int(cfg.get("drift_critical_cap", 70)),
    )


def get_service_drift_quality(
    con: duckdb.DuckDBPyConnection,
    ctx: DetectionContext,
    service_name: str,
    model_id: str | None = None,
) -> Literal["ok", "warning", "critical"]:
    """Return the worst reconciliation quality for a model or a service's active models."""
    by_model = {m.model_id: m.quality for m in ctx.reconciliation.by_model}
    if model_id is not None:
        q = by_model.get(model_id, "ok")
        return q if q in ("ok", "warning", "critical") else "ok"

    rows = con.execute(
        "SELECT DISTINCT model_id FROM mart_app_ai_daily WHERE tag_app = ?",
        [service_name],
    ).fetchall()
    rank = {"ok": 0, "warning": 1, "critical": 2}
    worst: Literal["ok", "warning", "critical"] = "ok"
    for (mid,) in rows:
        q = by_model.get(mid, "ok")
        if q in rank and rank[q] > rank[worst]:
            worst = q  # type: ignore[assignment]
    return worst


def cap_recommendations(
    recs: list[RecommendationCreate],
    rule_type: str,
    ctx: DetectionContext,
) -> list[RecommendationCreate]:
    """Sort recommendations by savings desc and cap to max_recommendations_per_rule."""
    limit = int(ctx.rules.get("max_recommendations_per_rule", 25))
    ordered = sorted(recs, key=lambda r: (-r.estimated_monthly_savings, r.id))
    if len(ordered) > limit:
        logger.info(
            "detector.truncated",
            extra={
                "run_id": ctx.run_id,
                "rule_type": rule_type,
                "count": limit,
                "original_count": len(ordered),
            },
        )
        return ordered[:limit]
    return ordered


def _build_registry() -> dict[str, DetectorFn]:
    """Import enabled detectors in deterministic declaration order."""
    from backend.engine.detectors import (
        ai_batch_offload,
        ai_context_trimming,
        ai_model_routing,
        ai_prompt_caching,
        ai_provisioned_throughput,
        ai_retry_loop_waste,
        infra_commitment,
        infra_consolidation,
        infra_family_migration,
        infra_rightsizing,
        infra_schedule,
    )

    return {
        "infra_rightsizing": infra_rightsizing.detect,
        "infra_family_migration": infra_family_migration.detect,
        "infra_schedule": infra_schedule.detect,
        "infra_commitment": infra_commitment.detect,
        "infra_consolidation": infra_consolidation.detect,
        "ai_model_routing": ai_model_routing.detect,
        "ai_prompt_caching": ai_prompt_caching.detect,
        "ai_context_trimming": ai_context_trimming.detect,
        "ai_retry_loop_waste": ai_retry_loop_waste.detect,
        "ai_batch_offload": ai_batch_offload.detect,
        "ai_provisioned_throughput": ai_provisioned_throughput.detect,
    }


def get_enabled_rules(rules_config: dict[str, Any]) -> dict[str, DetectorFn]:
    """Return ordered mapping of enabled rule_type -> detect callable."""
    all_rules = _build_registry()
    enabled: dict[str, DetectorFn] = {}
    for rule_id, fn in all_rules.items():
        section = rules_config.get(rule_id, {})
        if isinstance(section, dict) and section.get("enabled", True):
            enabled[rule_id] = fn
    return enabled
