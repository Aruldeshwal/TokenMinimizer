"""Pydantic response schemas for recommendations, audit trails, and reference data."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel


class RecommendationItem(BaseModel):
    """Single recommendation row returned by GET /recommendations."""

    id: str
    category: Literal["infra", "ai"]
    rule_type: str
    service_name: str
    resource_identifier: str
    title: str
    estimated_monthly_savings: float
    performance_impact: Literal["low", "medium", "high"]
    impact_summary: str
    confidence_score: int
    priority_score: float
    status: Literal["pending", "accepted", "rejected", "resolved"]
    basis: str
    rationale: str
    evidence: dict[str, Any]
    created_at: str
    updated_at: str


class RecommendationListResponse(BaseModel):
    """Response payload for GET /recommendations."""

    total: int
    items: list[RecommendationItem]


class AuditSummaryItem(BaseModel):
    """Compact audit item embedded in GET /recommendations/{id}."""

    decision: Literal["accepted", "rejected"]
    owner: str
    note: str | None = None
    created_at: str


class RecommendationDetailResponse(RecommendationItem):
    """Detailed recommendation payload returned by GET /recommendations/{id}."""

    audit: list[AuditSummaryItem]
    first_seen_run_id: str
    last_seen_run_id: str


class AuditTrailItem(BaseModel):
    """Full append-only audit entry returned by GET /recommendations/{id}/audit."""

    decision: Literal["accepted", "rejected"]
    owner: str
    note: str | None = None
    recommendation_snapshot: dict[str, Any]
    created_at: str


class AuditTrailResponse(BaseModel):
    """Response payload for GET /recommendations/{id}/audit."""

    items: list[AuditTrailItem]


class ReferenceModelItem(BaseModel):
    """Model price-book entry returned by GET /reference/models."""

    model_id: str
    display_name: str
    family: str
    tier: str
    input_usd_per_1k: float
    output_usd_per_1k: float
    cache_read_usd_per_1k: float
    cache_write_usd_per_1k: float
    supports_prompt_cache: bool
    supports_batch: bool
    context_window_tokens: int
    provisioned_mu_usd_month: float | None = None
    mu_tokens_per_min: int | None = None


class ReferenceModelsResponse(BaseModel):
    """Response payload for GET /reference/models."""

    items: list[ReferenceModelItem]


class ReferenceRulesResponse(BaseModel):
    """Response payload for GET /reference/rules."""

    window_days: int
    min_observation_days: int
    max_recommendations_per_rule: int
    rules: dict[str, Any]
