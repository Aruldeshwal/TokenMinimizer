"""Tests for re-ingestion ID stability, status/audit preservation, and resolve/restore."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from backend.db.base import Base, build_engine, get_db
from backend.main import create_app


@pytest.fixture()
def reingest_client(tmp_path: Path) -> TestClient:
    """Create an isolated TestClient for re-ingestion lifecycle tests."""
    db_file = tmp_path / "test_reingest.db"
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
    return TestClient(app)


def test_reingest_preserves_ids_status_and_audit_and_supports_resolve_restore(
    reingest_client: TestClient,
) -> None:
    """Re-ingestion preserves decisions/IDs, resolves missing rules, and restores when seen."""
    r1 = reingest_client.post("/api/v1/ingest/run")
    assert r1.status_code == 200
    items1 = reingest_client.get("/api/v1/recommendations").json()["items"]
    ids1 = [i["id"] for i in items1]

    # Decide on #2 (accepted) and #4 (rejected)
    acc_id = items1[1]["id"]
    rej_id = items1[3]["id"]
    assert (
        reingest_client.post(
            f"/api/v1/recommendations/{acc_id}/decision",
            json={"decision": "accepted", "owner": "eng", "note": "Keep on reingest."},
        ).status_code
        == 200
    )
    assert (
        reingest_client.post(
            f"/api/v1/recommendations/{rej_id}/decision",
            json={"decision": "rejected", "owner": "eng", "note": "Eval failed."},
        ).status_code
        == 200
    )

    # Re-run full ingestion -> IDs, statuses, and audit lengths preserved
    r2 = reingest_client.post("/api/v1/ingest/run")
    assert r2.status_code == 200
    assert r2.json()["recommendations_resolved"] == 0
    items2 = reingest_client.get("/api/v1/recommendations").json()["items"]
    assert [i["id"] for i in items2] == ids1
    status_by_id = {i["id"]: i["status"] for i in items2}
    assert status_by_id[acc_id] == "accepted"
    assert status_by_id[rej_id] == "rejected"
    assert len(reingest_client.get(f"/api/v1/recommendations/{acc_id}/audit").json()["items"]) == 1

    # Partial rule run (only infra_rightsizing) marks the other 11 items resolved
    r3 = reingest_client.post("/api/v1/ingest/run", json={"rules": ["infra_rightsizing"]})
    assert r3.status_code == 200
    assert r3.json()["recommendations_generated"] == 1
    assert r3.json()["recommendations_resolved"] == 11

    acc_detail = reingest_client.get(f"/api/v1/recommendations/{acc_id}").json()
    assert acc_detail["status"] == "resolved"

    # Summary potential_monthly_savings excludes resolved items
    summary3 = reingest_client.get("/api/v1/summary").json()
    assert summary3["potential_monthly_savings"] == 1620.00
    assert summary3["recommendation_counts"]["resolved"] == 11

    # Full run restores previous_status ('accepted' and 'rejected')
    r4 = reingest_client.post("/api/v1/ingest/run")
    assert r4.status_code == 200
    assert r4.json()["recommendations_generated"] == 12
    assert r4.json()["recommendations_resolved"] == 0

    assert reingest_client.get(f"/api/v1/recommendations/{acc_id}").json()["status"] == "accepted"
    assert reingest_client.get(f"/api/v1/recommendations/{rej_id}").json()["status"] == "rejected"
    assert len(reingest_client.get(f"/api/v1/recommendations/{acc_id}/audit").json()["items"]) == 1
