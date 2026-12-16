"""Privacy, advisory-only, and prompt-text boundary tests (I1, I8, INV-15)."""

from __future__ import annotations

import logging
import re
from pathlib import Path

import duckdb
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from backend.db.base import Base, build_engine, get_db
from backend.db.models import DecisionAudit, IngestionRun, Recommendation
from backend.engine.ingest import build_warehouse
from backend.main import create_app
from backend.scripts.generate_mock_data import generate_dataset
from backend.tests.conftest import REPO_ROOT, copy_reference_dataset

FORBIDDEN_COL_RE = re.compile(r"(prompt_text|completion_text|messages|body|content)", re.IGNORECASE)
FORBIDDEN_KEY_RE = re.compile(r"^(prompt_text|completion_text|messages|body|content)$")


def test_duckdb_tables_and_orm_models_contain_no_forbidden_prompt_columns(tmp_path: Path) -> None:
    """No DuckDB staging/mart table or SQLAlchemy ORM column stores prompt or completion text."""
    data_dir = copy_reference_dataset(tmp_path / "ref_data")
    con = duckdb.connect(":memory:")
    build_warehouse(con=con, data_dir=data_dir, window_days=30)

    tables = [row[0] for row in con.execute("SHOW TABLES").fetchall()]
    assert len(tables) >= 11
    for tbl in tables:
        cols = [col[0] for col in con.execute(f"DESCRIBE {tbl}").fetchall()]
        for col in cols:
            assert not FORBIDDEN_COL_RE.search(col), f"Forbidden DuckDB column {tbl}.{col}"

    for model in (Recommendation, DecisionAudit, IngestionRun):
        for col in model.__table__.columns:
            assert not FORBIDDEN_COL_RE.search(col.name), f"Forbidden ORM column {model}.{col.name}"


def test_api_responses_and_logs_never_leak_prompt_text(tmp_path: Path, caplog) -> None:
    """Every API endpoint response and structured log avoids prompt/completion text fields."""
    db_file = tmp_path / "priv.db"
    eng = build_engine(f"sqlite:///{db_file.as_posix()}")
    Base.metadata.create_all(bind=eng)
    sf = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)

    app = create_app()

    def _override_db():
        db = sf()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    client = TestClient(app)

    def _check_obj(obj: object) -> None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                assert not FORBIDDEN_KEY_RE.match(str(k)), f"Forbidden JSON key: {k}"
                _check_obj(v)
        elif isinstance(obj, list):
            for item in obj:
                _check_obj(item)

    with caplog.at_level(logging.INFO):
        ingest_resp = client.post("/api/v1/ingest/run")
        assert ingest_resp.status_code == 200
        _check_obj(ingest_resp.json())

        sum_resp = client.get("/api/v1/summary")
        assert sum_resp.status_code == 200
        _check_obj(sum_resp.json())

        recs_resp = client.get("/api/v1/recommendations")
        assert recs_resp.status_code == 200
        _check_obj(recs_resp.json())

        first_id = recs_resp.json()["items"][0]["id"]
        _check_obj(client.get(f"/api/v1/recommendations/{first_id}").json())
        _check_obj(client.get(f"/api/v1/recommendations/{first_id}/audit").json())
        _check_obj(client.get("/api/v1/reconciliation").json())

    for record in caplog.records:
        msg = record.getMessage()
        assert "prompt_text" not in msg
        assert "completion_text" not in msg


def test_salted_hashes_vary_with_salt_and_backend_is_advisory_only(tmp_path: Path) -> None:
    """Changing PROMPT_HASH_SALT changes hashes, and backend has zero AWS mutation imports."""
    import pandas as pd

    d1 = tmp_path / "salt1"
    d2 = tmp_path / "salt2"
    generate_dataset(data_dir=d1, seed=42, salt="salt-alpha")
    generate_dataset(data_dir=d2, seed=42, salt="salt-beta")

    gw1 = pd.read_parquet(
        d1 / "ai_gateway" / "gateway_requests.parquet",
        columns=["prompt_hash", "prompt_prefix_hash"],
    )
    gw2 = pd.read_parquet(
        d2 / "ai_gateway" / "gateway_requests.parquet",
        columns=["prompt_hash", "prompt_prefix_hash"],
    )
    assert gw1["prompt_hash"].iloc[0] != gw2["prompt_hash"].iloc[0]
    assert gw1["prompt_prefix_hash"].iloc[0] != gw2["prompt_prefix_hash"].iloc[0]

    backend_dir = REPO_ROOT / "backend"
    for py_file in backend_dir.rglob("*.py"):
        if ".venv" in py_file.parts or "tests" in py_file.parts:
            continue
        text = py_file.read_text(encoding="utf-8")
        assert "boto3" not in text, f"Forbidden boto3 reference in {py_file}"
        assert "botocore" not in text, f"Forbidden botocore reference in {py_file}"
