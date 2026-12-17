"""Ingestion API router: POST /api/v1/ingest/run and /api/v1/ingest/upload."""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Body, Depends, File, Form, UploadFile
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from backend.db.base import get_db
from backend.engine import service
from backend.engine.attribution import IngestError
from backend.engine.detectors.base import RuleConfigError
from backend.schemas.summary import IngestRunRequest, IngestRunResponse, IngestUploadResponse

logger = logging.getLogger(__name__)
router = APIRouter(tags=["ingest"])


def _handle_ingest_exception(exc: Exception) -> JSONResponse:
    """Translate domain and unexpected ingestion errors to structured API responses."""
    if isinstance(exc, service.RunInProgressError):
        return JSONResponse(
            status_code=409,
            content={"detail": str(exc), "code": "run_in_progress"},
        )
    if isinstance(exc, service.ValidationServiceError):
        return JSONResponse(
            status_code=422,
            content={"detail": str(exc), "code": "validation_error"},
        )
    logger.error("ingest.failed", extra={"error": str(exc)})
    return JSONResponse(
        status_code=500,
        content={"detail": "Ingestion failed.", "code": "engine_error"},
    )


@router.post("/ingest/run", response_model=IngestRunResponse)
def post_ingest_run(
    payload: Annotated[IngestRunRequest | None, Body()] = None,
    db: Session = Depends(get_db),  # noqa: B008
) -> IngestRunResponse | JSONResponse:
    """Trigger DuckDB warehouse rebuild, detection, scoring, and transactional upsert."""
    req = payload or IngestRunRequest()
    try:
        data_dir = (
            service.resolve_uploaded_dataset_dir(req.dataset_id)
            if req.dataset_id is not None
            else None
        )
        return service.run_ingestion(
            session=db,
            data_dir=data_dir,
            window_days=req.window_days,
            rule_filter=req.rules,
            dry_run=req.dry_run,
        )
    except (
        service.RunInProgressError,
        service.ValidationServiceError,
        IngestError,
        RuleConfigError,
        Exception,
    ) as exc:
        return _handle_ingest_exception(exc)


@router.post("/ingest/upload", response_model=IngestUploadResponse)
async def post_ingest_upload(
    cur_file: Annotated[UploadFile | None, File()] = None,
    telemetry_file: Annotated[UploadFile | None, File()] = None,
    gateway_file: Annotated[UploadFile | None, File()] = None,
    model_pricing_file: Annotated[UploadFile | None, File()] = None,
    instance_pricing_file: Annotated[UploadFile | None, File()] = None,
    routing_matrix_file: Annotated[UploadFile | None, File()] = None,
    commitment_terms_file: Annotated[UploadFile | None, File()] = None,
    dataset_id: Annotated[str | None, Form()] = None,
    window_days: Annotated[int | None, Form()] = None,
    dry_run: Annotated[bool, Form()] = False,
    db: Session = Depends(get_db),  # noqa: B008
) -> IngestUploadResponse | JSONResponse:
    """Upload custom Parquet/CSV files, validate schema & privacy, and run ingestion."""
    slot_files: dict[str, UploadFile | None] = {
        "cur": cur_file,
        "telemetry": telemetry_file,
        "gateway": gateway_file,
        "model_pricing": model_pricing_file,
        "instance_pricing": instance_pricing_file,
        "routing_matrix": routing_matrix_file,
        "commitment_terms": commitment_terms_file,
    }
    uploads: dict[str, tuple[str, bytes]] = {}
    for slot_name, uploaded in slot_files.items():
        if uploaded is not None:
            uploads[slot_name] = (uploaded.filename or f"{slot_name}.bin", await uploaded.read())

    try:
        return service.run_upload_ingestion(
            session=db,
            uploads=uploads,
            dataset_id=dataset_id,
            window_days=window_days,
            dry_run=dry_run,
        )
    except (
        service.RunInProgressError,
        service.ValidationServiceError,
        IngestError,
        RuleConfigError,
        Exception,
    ) as exc:
        return _handle_ingest_exception(exc)
