"""Pydantic request and response schemas for health, ingest, summary, and reconciliation."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    """Response payload for GET /healthz."""

    status: Literal["ok", "degraded"]
    version: str
    database: Literal["ok", "unavailable"]
    data_dir_present: bool


class IngestRunRequest(BaseModel):
    """Optional request body for POST /ingest/run."""

    window_days: int | None = Field(default=None, ge=14, le=365)
    rules: list[str] | None = None
    dry_run: bool = False
    dataset_id: str | None = None


class WindowSummary(BaseModel):
    """UTC analysis window descriptor."""

    start: str
    end: str
    days: int


class RecordsProcessedBlock(BaseModel):
    """Source Parquet row counts processed by an ingestion run."""

    cur_rows: int
    telemetry_rows: int
    ai_gateway_rows: int


class ReconciliationSummaryBlock(BaseModel):
    """Compact reconciliation summary returned in /ingest/run and /summary."""

    cur_ai_spend: float
    gateway_computed_spend: float
    attributed_ai_spend: float
    shadow_ai_spend: float
    drift_usd: float
    drift_pct: float
    quality: Literal["ok", "warning", "critical"]
    warning_count: int


class DataQualityBlock(BaseModel):
    """Quarantine and data-quality counters returned by /ingest/run."""

    quarantined_cur_rows: int
    unpriced_requests: int
    unattributed_gateway_rows: int
    insufficient_history_resources: int
    orphan_telemetry_resources: int
    untagged_cur_spend_usd: float


class IngestRunResponse(BaseModel):
    """Response payload for POST /ingest/run."""

    run_id: str
    status: Literal["completed", "failed"]
    window: WindowSummary
    duration_ms: int
    records_processed: RecordsProcessedBlock
    recommendations_generated: int
    recommendations_resolved: int
    total_potential_monthly_savings: float
    reconciliation: ReconciliationSummaryBlock
    data_quality: DataQualityBlock


class IngestUploadResponse(IngestRunResponse):
    """Response payload for POST /ingest/upload."""

    dataset_id: str
    uploaded_slots: list[str]


class ServiceSpendItem(BaseModel):
    """Per-service infra and attributed AI spend entry."""

    service_name: str
    infra_spend: float
    ai_spend: float


class RuleSavingsItem(BaseModel):
    """Aggregated active savings per rule type."""

    rule_type: str
    category: Literal["infra", "ai"]
    savings: float


class RecommendationCountsBlock(BaseModel):
    """Counts of persisted recommendations by status."""

    pending: int
    accepted: int
    rejected: int
    resolved: int


class SummaryResponse(BaseModel):
    """Response payload for GET /summary."""

    window: WindowSummary
    total_monthly_spend: float
    infra_spend: float
    ai_spend: float
    potential_monthly_savings: float
    accepted_monthly_savings: float
    savings_pct_of_spend: float
    ai_waste_usd: float
    ai_waste_percentage: float
    recommendation_counts: RecommendationCountsBlock
    spend_by_service: list[ServiceSpendItem]
    savings_by_rule: list[RuleSavingsItem]
    reconciliation: ReconciliationSummaryBlock
    last_run_at: str | None = None


class ReconciliationWarningItem(BaseModel):
    """Model exceeding the reconciliation drift warning threshold."""

    model_id: str
    drift_pct: float
    quality: Literal["warning", "critical"]


class ReconciliationByModelItem(BaseModel):
    """Window-level reconciliation metrics for one Bedrock model."""

    model_id: str
    cur_cost: float
    gateway_cost: float
    drift_usd: float
    drift_pct: float
    quality: Literal["ok", "warning", "critical"]
    shadow_spend: float


class ShadowSpendItem(BaseModel):
    """Unmatched Bedrock CUR spend with no gateway traffic."""

    model_id: str
    cur_cost: float
    gateway_cost: float
    reason: str


class ReconciliationDetailResponse(BaseModel):
    """Response payload for GET /reconciliation."""

    summary: ReconciliationSummaryBlock
    warnings: list[ReconciliationWarningItem]
    by_model: list[ReconciliationByModelItem]
    shadow_spend: list[ShadowSpendItem]
