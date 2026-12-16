"""Ingestion API router: POST /api/v1/ingest/run."""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from backend.db.base import get_db
from backend.engine import service
from backend.engine.attribution import IngestError
from backend.engine.detectors.base import RuleConfigError
from backend.schemas.summary import IngestRunRequest, IngestRunResponse

logger = logging.getLogger(__name__)
router = APIRouter(tags=["ingest"])


@router.post("/ingest/run", response_model=IngestRunResponse)
def post_ingest_run(
    payload: Annotated[IngestRunRequest | None, Body()] = None,
    db: Session = Depends(get_db),  # noqa: B008
) -> IngestRunResponse | JSONResponse:
    """Trigger DuckDB warehouse rebuild, detection, scoring, and transactional upsert."""
    req = payload or IngestRunRequest()
    try:
        return service.run_ingestion(
            session=db,
            window_days=req.window_days,
            rule_filter=req.rules,
            dry_run=req.dry_run,
        )
    except service.RunInProgressError as exc:
        return JSONResponse(
            status_code=409,
            content={"detail": str(exc), "code": "run_in_progress"},
        )
    except service.ValidationServiceError as exc:
        return JSONResponse(
            status_code=422,
            content={"detail": str(exc), "code": "validation_error"},
        )
    except (IngestError, RuleConfigError) as exc:
        logger.error("ingest.failed", extra={"error": str(exc)})
        return JSONResponse(
            status_code=500,
            content={"detail": "Ingestion failed.", "code": "engine_error"},
        )
    except Exception as exc:
        logger.error("ingest.unexpected_error", extra={"error": str(exc)})
        return JSONResponse(
            status_code=500,
            content={"detail": "Ingestion failed.", "code": "engine_error"},
        )
