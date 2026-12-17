"""Tests for custom upload validation, privacy checks, CSV/Parquet conversion, and run reuse."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from backend.db.base import Base, build_engine, get_db
from backend.engine import service
from backend.main import create_app
from backend.tests.conftest import TELEMETRY_SCHEMA, make_telemetry_row


@pytest.fixture()
def upload_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Create an isolated TestClient with temp SQLite DB and isolated upload directory."""
    db_file = tmp_path / "test_upload.db"
    eng = build_engine(f"sqlite:///{db_file.as_posix()}")
    Base.metadata.create_all(bind=eng)
    sf = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)

    upload_root = tmp_path / "uploads"
    monkeypatch.setattr(service, "resolve_upload_root", lambda override=None: upload_root)

    app = create_app()

    def _override_db():
        db = sf()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    return TestClient(app)


def test_upload_parquet_and_reuse_dataset_id(upload_client: TestClient, tmp_path: Path) -> None:
    """Uploading a valid Parquet file stages, ingests, and supports /ingest/run reuse."""
    start = datetime(2026, 11, 1, 0, 0, 0, tzinfo=UTC)
    rows = []
    for day in range(20):
        ts = start + timedelta(days=day, hours=12)
        rows.append(
            make_telemetry_row(
                timestamp_utc=ts,
                resource_id="i-custom-001",
                service_name="custom-app",
                metric="cpu_utilization_pct",
                value=15.0,
            )
        )
    pq_path = tmp_path / "telemetry_custom.parquet"
    pq.write_table(pa.Table.from_pylist(rows, schema=TELEMETRY_SCHEMA), pq_path)

    resp = upload_client.post(
        "/api/v1/ingest/upload",
        files={"telemetry_file": ("telemetry_custom.parquet", pq_path.read_bytes())},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "completed"
    assert body["uploaded_slots"] == ["telemetry"]
    assert body["records_processed"]["telemetry_rows"] == 20
    dataset_id = body["dataset_id"]

    # Re-run using the uploaded dataset_id
    rerun = upload_client.post("/api/v1/ingest/run", json={"dataset_id": dataset_id})
    assert rerun.status_code == 200
    assert rerun.json()["records_processed"]["telemetry_rows"] == 20


def test_upload_csv_normalization(upload_client: TestClient) -> None:
    """Uploading a valid CSV telemetry file normalizes via DuckDB to Parquet and succeeds."""
    csv_lines = [
        "timestamp_utc,resource_id,service_name,env,metric,value,unit",
        "2026-11-10T12:00:00Z,i-csv-01,csv-service,prod,cpu_utilization_pct,18.5,percent",
        "2026-11-11T12:00:00Z,i-csv-01,csv-service,prod,cpu_utilization_pct,22.0,percent",
    ]
    csv_bytes = ("\n".join(csv_lines) + "\n").encode("utf-8")

    resp = upload_client.post(
        "/api/v1/ingest/upload",
        files={"telemetry_file": ("my_telemetry.csv", csv_bytes, "text/csv")},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["uploaded_slots"] == ["telemetry"]
    assert body["records_processed"]["telemetry_rows"] == 2


def test_upload_rejects_forbidden_columns_missing_schema_and_bad_dataset_id(
    upload_client: TestClient,
) -> None:
    """Privacy violations, missing schema columns, empty payloads, and bad IDs return 422."""
    # 1. No files attached
    empty_resp = upload_client.post("/api/v1/ingest/upload")
    assert empty_resp.status_code == 422
    assert empty_resp.json()["code"] == "validation_error"

    # 2. Forbidden prompt_text column in CSV
    bad_priv_csv = (
        b"timestamp_utc,resource_id,service_name,env,metric,value,unit,prompt_text\n"
        b"2026-11-10T12:00:00Z,i-1,app,prod,cpu_utilization_pct,10.0,percent,secret\n"
    )
    priv_resp = upload_client.post(
        "/api/v1/ingest/upload",
        files={"telemetry_file": ("telemetry.csv", bad_priv_csv, "text/csv")},
    )
    assert priv_resp.status_code == 422
    assert priv_resp.json()["code"] == "validation_error"
    assert "forbidden column" in priv_resp.json()["detail"].lower()

    # 3. Missing required schema columns
    bad_cols_csv = b"timestamp_utc,resource_id\n2026-11-10T12:00:00Z,i-1\n"
    cols_resp = upload_client.post(
        "/api/v1/ingest/upload",
        files={"telemetry_file": ("telemetry.csv", bad_cols_csv, "text/csv")},
    )
    assert cols_resp.status_code == 422
    assert cols_resp.json()["code"] == "validation_error"
    assert "missing required columns" in cols_resp.json()["detail"].lower()

    # 4. Path traversal dataset_id
    bad_id_resp = upload_client.post(
        "/api/v1/ingest/run",
        json={"dataset_id": "../../etc"},
    )
    assert bad_id_resp.status_code == 422
    assert bad_id_resp.json()["code"] == "validation_error"
