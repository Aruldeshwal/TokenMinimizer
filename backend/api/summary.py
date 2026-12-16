"""Summary and reconciliation API router."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.db.base import get_db
from backend.engine import service
from backend.schemas.summary import ReconciliationDetailResponse, SummaryResponse

router = APIRouter(tags=["summary"])


@router.get("/summary", response_model=SummaryResponse)
def get_summary(db: Session = Depends(get_db)) -> SummaryResponse:  # noqa: B008
    """Return executive KPI summary, spend/savings breakdowns, and reconciliation header."""
    return service.get_summary(db)


@router.get("/reconciliation", response_model=ReconciliationDetailResponse)
def get_reconciliation(
    quality: Literal["ok", "warning", "critical"] | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),  # noqa: B008
) -> ReconciliationDetailResponse:
    """Return window-level CUR vs gateway reconciliation detail and shadow AI spend."""
    return service.get_reconciliation(db, quality=quality, limit=limit)
