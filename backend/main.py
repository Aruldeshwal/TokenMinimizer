"""FastAPI application factory, lifespan startup, CORS, and health check."""

from __future__ import annotations

import logging
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.api import ingest, recommendations, reference, summary  # noqa: E402
from backend.config.settings import settings  # noqa: E402
from backend.db.base import check_db_health, init_db  # noqa: E402
from backend.engine.service import resolve_data_dir  # noqa: E402
from backend.schemas.summary import HealthResponse  # noqa: E402

logger = logging.getLogger(__name__)
APP_VERSION = "0.1.0"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize persistence tables and warn if DATA_DIR is missing on startup."""
    init_db()
    data_dir = resolve_data_dir()
    if not data_dir.exists():
        logger.warning("startup.data_dir_missing", extra={"data_dir": str(data_dir)})
    yield


def create_app() -> FastAPI:
    """Create and configure the TokenMinimizer FastAPI application."""
    application = FastAPI(
        title="TokenMinimizer API",
        version=APP_VERSION,
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"detail": exc.errors(), "code": "validation_error"},
        )

    @application.get("/healthz", response_model=HealthResponse)
    @application.get("/health", response_model=HealthResponse, include_in_schema=False)
    def healthz() -> HealthResponse | JSONResponse:
        """Report API health, database readiness, and dataset directory presence."""
        if not check_db_health():
            return JSONResponse(
                status_code=503,
                content={
                    "status": "degraded",
                    "database": "unavailable",
                    "code": "database_unavailable",
                },
            )
        return HealthResponse(
            status="ok",
            version=APP_VERSION,
            database="ok",
            data_dir_present=resolve_data_dir().is_dir(),
        )

    application.include_router(ingest.router, prefix="/api/v1")
    application.include_router(summary.router, prefix="/api/v1")
    application.include_router(recommendations.router, prefix="/api/v1")
    application.include_router(reference.router, prefix="/api/v1")
    return application


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "backend.main:app",
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "8000")),
        workers=1,
    )
