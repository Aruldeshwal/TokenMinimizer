"""Read-only reference price book and threshold configuration API router."""

from __future__ import annotations

from fastapi import APIRouter

from backend.engine import service
from backend.schemas.recommendation import ReferenceModelsResponse, ReferenceRulesResponse

router = APIRouter(tags=["reference"])


@router.get("/reference/models", response_model=ReferenceModelsResponse)
def get_reference_models() -> ReferenceModelsResponse:
    """Return model price book entries from model_pricing.csv."""
    return service.get_reference_models()


@router.get("/reference/rules", response_model=ReferenceRulesResponse)
def get_reference_rules() -> ReferenceRulesResponse:
    """Return effective read-only thresholds from rules.yaml."""
    return service.get_reference_rules()
