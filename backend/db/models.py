"""SQLAlchemy ORM models matching data_schemas.md section 7."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.db.base import Base


def utcnow() -> datetime:
    """Return current UTC datetime for SQLAlchemy timestamp defaults."""
    return datetime.now(UTC)


class Recommendation(Base):
    """Persisted optimization recommendation with mutable decision status and refreshed metrics."""

    __tablename__ = "recommendations"

    id: Mapped[str] = mapped_column(String(20), primary_key=True)
    rule_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    service_name: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    resource_identifier: Mapped[str] = mapped_column(String(200), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    estimated_monthly_savings: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    performance_impact: Mapped[str] = mapped_column(String(10), nullable=False)
    impact_summary: Mapped[str] = mapped_column(Text, nullable=False)
    confidence_score: Mapped[int] = mapped_column(Integer, nullable=False)
    priority_score: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="pending", index=True)
    previous_status: Mapped[str | None] = mapped_column(String(12), nullable=True)
    basis: Mapped[str] = mapped_column(String(40), nullable=False, default="standalone")
    evidence_json: Mapped[str] = mapped_column(Text, nullable=False)
    first_seen_run_id: Mapped[str] = mapped_column(String(36), nullable=False)
    last_seen_run_id: Mapped[str] = mapped_column(String(36), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    audit_entries: Mapped[list[DecisionAudit]] = relationship(
        back_populates="recommendation",
        order_by="DecisionAudit.id.asc()",
    )


class DecisionAudit(Base):
    """Append-only audit trail of owner accept/reject decisions and snapshots."""

    __tablename__ = "decision_audit"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    recommendation_id: Mapped[str] = mapped_column(
        String(20), ForeignKey("recommendations.id"), nullable=False, index=True
    )
    decision: Mapped[str] = mapped_column(String(10), nullable=False)
    owner: Mapped[str] = mapped_column(String(64), nullable=False)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    recommendation_snapshot_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    recommendation: Mapped[Recommendation] = relationship(back_populates="audit_entries")


class IngestionRun(Base):
    """Execution record for each analytical ingestion and detection run."""

    __tablename__ = "ingestion_runs"

    run_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(12), nullable=False, index=True)
    records_processed_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    recommendations_generated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reconciliation_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
