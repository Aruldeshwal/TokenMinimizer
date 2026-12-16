"""Tests for decision state transitions, idempotency, 409 on resolved, and audit trail."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from backend.db.base import Base, build_engine, get_db
from backend.db.models import Recommendation
from backend.main import create_app


@pytest.fixture()
def seeded_client(tmp_path: Path) -> TestClient:
    """Create an isolated TestClient and run initial ingestion."""
    db_file = tmp_path / "test_decisions.db"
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
    app.state.test_session_factory = sf
    client = TestClient(app)
    assert client.post("/api/v1/ingest/run").status_code == 200
    return client


def test_decision_transitions_idempotency_and_append_only_audit(seeded_client: TestClient) -> None:
    """Accept/reject transitions append snapshots, identical re-submits are idempotent."""
    items = seeded_client.get("/api/v1/recommendations").json()["items"]
    top = items[0]
    rec_id = top["id"]

    # Default owner when omitted
    r1 = seeded_client.post(
        f"/api/v1/recommendations/{rec_id}/decision",
        json={"decision": "accepted", "note": "Approved for sprint."},
    )
    assert r1.status_code == 200
    assert r1.json()["status"] == "accepted"
    assert r1.json()["owner"] == "local-user"
    assert r1.json()["accepted_monthly_savings"] == top["estimated_monthly_savings"]
    assert r1.json()["updated_at"].endswith("Z")

    audit1 = seeded_client.get(f"/api/v1/recommendations/{rec_id}/audit").json()["items"]
    assert len(audit1) == 1
    assert audit1[0]["recommendation_snapshot"]["status"] == "pending"

    # Re-submitting identical decision + note must NOT append an audit row
    r2 = seeded_client.post(
        f"/api/v1/recommendations/{rec_id}/decision",
        json={"decision": "accepted", "owner": "platform-team", "note": "Approved for sprint."},
    )
    assert r2.status_code == 200
    assert len(seeded_client.get(f"/api/v1/recommendations/{rec_id}/audit").json()["items"]) == 1

    # Same decision with a different note appends one audit row
    r3 = seeded_client.post(
        f"/api/v1/recommendations/{rec_id}/decision",
        json={"decision": "accepted", "owner": "platform-team", "note": "Updated note."},
    )
    assert r3.status_code == 200
    assert len(seeded_client.get(f"/api/v1/recommendations/{rec_id}/audit").json()["items"]) == 2

    # accepted -> rejected appends and updates accepted_monthly_savings to 0
    r4 = seeded_client.post(
        f"/api/v1/recommendations/{rec_id}/decision",
        json={"decision": "rejected", "owner": "platform-team", "note": "Reverted."},
    )
    assert r4.status_code == 200
    assert r4.json()["status"] == "rejected"
    assert r4.json()["accepted_monthly_savings"] == 0.0
    assert len(seeded_client.get(f"/api/v1/recommendations/{rec_id}/audit").json()["items"]) == 3


def test_decision_on_resolved_returns_409_and_validation_errors_return_422(
    seeded_client: TestClient,
) -> None:
    """Deciding a resolved item returns 409; unknown ID returns 404; invalid enum returns 422."""
    items = seeded_client.get("/api/v1/recommendations").json()["items"]
    rec_id = items[0]["id"]

    # Invalid decision enum and over-long note -> 422
    assert (
        seeded_client.post(
            f"/api/v1/recommendations/{rec_id}/decision",
            json={"decision": "snooze"},
        ).status_code
        == 422
    )
    assert (
        seeded_client.post(
            f"/api/v1/recommendations/{rec_id}/decision",
            json={"decision": "accepted", "note": "x" * 501},
        ).status_code
        == 422
    )
    assert (
        seeded_client.post(
            "/api/v1/recommendations/rec_missing99/decision",
            json={"decision": "accepted"},
        ).status_code
        == 404
    )

    sf = seeded_client.app.state.test_session_factory
    with sf() as db:
        row = db.get(Recommendation, rec_id)
        assert row is not None
        row.status = "resolved"
        db.commit()

    resp = seeded_client.post(
        f"/api/v1/recommendations/{rec_id}/decision",
        json={"decision": "accepted"},
    )
    assert resp.status_code == 409
    assert resp.json()["code"] == "recommendation_resolved"
