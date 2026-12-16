"""Recommendations, owner decisions, and append-only audit trail API router."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from backend.db.base import get_db
from backend.engine import service
from backend.schemas.decision import DecisionRequest, DecisionResponse
from backend.schemas.recommendation import (
    AuditTrailResponse,
    RecommendationDetailResponse,
    RecommendationListResponse,
)

router = APIRouter(tags=["recommendations"])


@router.get("/recommendations", response_model=RecommendationListResponse)
def list_recommendations(
    category: Literal["infra", "ai"] | None = Query(default=None),
    status: Literal["pending", "accepted", "rejected", "resolved", "all"] | None = Query(
        default=None
    ),
    impact: Literal["low", "medium", "high"] | None = Query(default=None),
    service_name: str | None = Query(default=None, alias="service"),
    rule_type: str | None = Query(default=None),
    sort: Literal["priority", "savings", "confidence", "impact"] = Query(default="priority"),
    limit: int = Query(default=200, ge=1, le=500),
    db: Session = Depends(get_db),  # noqa: B008
) -> RecommendationListResponse:
    """List filtered and sorted optimization recommendations."""
    return service.list_recommendations(
        session=db,
        category=category,
        status=status,
        impact=impact,
        service=service_name,
        rule_type=rule_type,
        sort=sort,
        limit=limit,
    )


@router.get("/recommendations/{rec_id}", response_model=RecommendationDetailResponse)
def get_recommendation(
    rec_id: str,
    db: Session = Depends(get_db),  # noqa: B008
) -> RecommendationDetailResponse | JSONResponse:
    """Return a single recommendation with its audit trail and run provenance."""
    try:
        return service.get_recommendation_detail(db, rec_id)
    except service.NotFoundError as exc:
        return JSONResponse(status_code=404, content={"detail": str(exc), "code": "not_found"})


@router.post("/recommendations/{rec_id}/decision", response_model=DecisionResponse)
def post_recommendation_decision(
    rec_id: str,
    payload: DecisionRequest,
    db: Session = Depends(get_db),  # noqa: B008
) -> DecisionResponse | JSONResponse:
    """Submit an accept or reject decision with idempotency and append-only audit logging."""
    try:
        return service.decide_recommendation(db, rec_id, payload)
    except service.NotFoundError as exc:
        return JSONResponse(status_code=404, content={"detail": str(exc), "code": "not_found"})
    except service.ResolvedRecommendationError as exc:
        return JSONResponse(
            status_code=409,
            content={"detail": str(exc), "code": "recommendation_resolved"},
        )


@router.get("/recommendations/{rec_id}/audit", response_model=AuditTrailResponse)
def get_recommendation_audit(
    rec_id: str,
    db: Session = Depends(get_db),  # noqa: B008
) -> AuditTrailResponse | JSONResponse:
    """Return the immutable append-only audit trail for a recommendation."""
    try:
        return service.get_recommendation_audit(db, rec_id)
    except service.NotFoundError as exc:
        return JSONResponse(status_code=404, content={"detail": str(exc), "code": "not_found"})
