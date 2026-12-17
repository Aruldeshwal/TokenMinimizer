"""API contract tests asserting response shapes, arithmetic invariants, filters, and errors."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from backend.db.base import Base, build_engine, get_db
from backend.db.models import IngestionRun
from backend.main import create_app


@pytest.fixture()
def api_client(tmp_path: Path) -> TestClient:
    """Create an isolated TestClient backed by a fresh per-test SQLite file."""
    db_file = tmp_path / "test_api.db"
    eng = build_engine(f"sqlite:///{db_file.as_posix()}")
    Base.metadata.create_all(bind=eng)
    session_factory = sessionmaker(
        bind=eng, autoflush=False, autocommit=False, expire_on_commit=False
    )

    app = create_app()

    def _override_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    app.state.test_session_factory = session_factory
    return TestClient(app)


def _assert_no_forbidden_keys(payload: object) -> None:
    """Recursively assert no dict key matches forbidden prompt/completion field names."""
    forbidden = re.compile(r"^(prompt_text|completion_text|messages|content)$")
    if isinstance(payload, dict):
        for key, val in payload.items():
            assert not forbidden.match(str(key)), f"Forbidden key found: {key}"
            _assert_no_forbidden_keys(val)
    elif isinstance(payload, list):
        for item in payload:
            _assert_no_forbidden_keys(item)


def test_healthz_docs_and_ingest_run_contract(api_client: TestClient) -> None:
    """Healthz, OpenAPI docs, and POST /ingest/run match documented contracts."""
    hz = api_client.get("/healthz")
    assert hz.status_code == 200
    assert hz.json()["status"] == "ok"
    assert hz.json()["database"] == "ok"
    assert hz.json()["data_dir_present"] is True

    h_alias = api_client.get("/health")
    assert h_alias.status_code == 200
    assert h_alias.json() == hz.json()

    assert api_client.get("/docs").status_code == 200

    # Dry run does not persist recommendations
    dry = api_client.post("/api/v1/ingest/run", json={"dry_run": True})
    assert dry.status_code == 200
    assert dry.json()["recommendations_generated"] == 12
    assert api_client.get("/api/v1/recommendations").json()["total"] == 0

    # Unknown rule ID returns 422
    bad_rule = api_client.post("/api/v1/ingest/run", json={"rules": ["nonexistent_rule"]})
    assert bad_rule.status_code == 422
    assert bad_rule.json()["code"] == "validation_error"

    # Full run persists 12 recommendations
    run = api_client.post("/api/v1/ingest/run")
    assert run.status_code == 200
    body = run.json()
    for key in (
        "run_id",
        "status",
        "window",
        "duration_ms",
        "records_processed",
        "recommendations_generated",
        "recommendations_resolved",
        "total_potential_monthly_savings",
        "reconciliation",
        "data_quality",
    ):
        assert key in body
    assert body["status"] == "completed"
    assert body["window"]["start"].endswith("Z")
    assert body["window"]["end"].endswith("Z")
    assert body["recommendations_generated"] == 12
    assert body["recommendations_resolved"] == 0
    assert abs(body["total_potential_monthly_savings"] - 18450.00) <= 18450.00 * 0.005
    _assert_no_forbidden_keys(body)


def test_ingest_run_returns_409_when_run_in_progress(api_client: TestClient) -> None:
    """Concurrent ingestion while an active running row exists returns 409 run_in_progress."""
    sf = api_client.app.state.test_session_factory
    with sf() as db:
        db.add(IngestionRun(run_id="active-run-1", status="running"))
        db.commit()

    resp = api_client.post("/api/v1/ingest/run")
    assert resp.status_code == 409
    assert resp.json()["code"] == "run_in_progress"


def test_summary_recommendations_reconciliation_and_reference_contracts(
    api_client: TestClient,
) -> None:
    """Summary, recommendations, reconciliation, and reference endpoints satisfy all invariants."""
    assert api_client.post("/api/v1/ingest/run").status_code == 200

    summary = api_client.get("/api/v1/summary").json()
    assert summary["last_run_at"].endswith("Z")
    assert round(summary["infra_spend"] + summary["ai_spend"], 2) == summary["total_monthly_spend"]
    assert summary["total_monthly_spend"] == 64200.00
    assert summary["infra_spend"] == 41000.00
    assert summary["ai_spend"] == 23200.00

    all_recs = api_client.get(
        "/api/v1/recommendations", params={"status": "all", "limit": 200}
    ).json()
    assert all_recs["total"] == 12
    items = all_recs["items"]
    assert len(items) == 12
    expected_potential = round(
        sum(i["estimated_monthly_savings"] for i in items if i["status"] != "resolved"), 2
    )
    assert summary["potential_monthly_savings"] == expected_potential
    expected_accepted = round(
        sum(i["estimated_monthly_savings"] for i in items if i["status"] == "accepted"), 2
    )
    assert summary["accepted_monthly_savings"] == expected_accepted
    counts = summary["recommendation_counts"]
    assert sum(counts.values()) == len(items)

    # Category & service filters & sorting
    assert api_client.get("/api/v1/recommendations", params={"category": "ai"}).json()["total"] == 7
    assert (
        api_client.get("/api/v1/recommendations", params={"category": "infra"}).json()["total"] == 5
    )
    assert api_client.get("/api/v1/recommendations", params={"service": "RAG"}).json()["total"] == 5
    by_sav = api_client.get(
        "/api/v1/recommendations", params={"sort": "savings", "limit": 3}
    ).json()
    assert len(by_sav["items"]) == 3
    assert (
        by_sav["items"][0]["estimated_monthly_savings"]
        >= by_sav["items"][1]["estimated_monthly_savings"]
    )

    # Detail + 404
    top_id = items[0]["id"]
    detail = api_client.get(f"/api/v1/recommendations/{top_id}")
    assert detail.status_code == 200
    assert "audit" in detail.json()
    assert "first_seen_run_id" in detail.json()
    missing = api_client.get("/api/v1/recommendations/rec_doesnotexist")
    assert missing.status_code == 404
    assert missing.json()["code"] == "not_found"

    # Reconciliation invariants
    recon = api_client.get("/api/v1/reconciliation").json()
    rs = recon["summary"]
    by_model_cur = round(sum(m["cur_cost"] for m in recon["by_model"]), 2)
    shadow_cur = round(sum(s["cur_cost"] for s in recon["shadow_spend"]), 2)
    assert round(by_model_cur + shadow_cur, 2) == rs["cur_ai_spend"]
    assert (
        round(sum(m["gateway_cost"] for m in recon["by_model"]), 2) == rs["gateway_computed_spend"]
    )
    warn_models = [m for m in recon["by_model"] if m["quality"] in ("warning", "critical")]
    assert rs["warning_count"] == len(warn_models) == 1
    assert (
        api_client.get("/api/v1/reconciliation", params={"quality": "warning"}).json()["by_model"][
            0
        ]["quality"]
        == "warning"
    )

    # Reference endpoints
    models = api_client.get("/api/v1/reference/models")
    rules = api_client.get("/api/v1/reference/rules")
    assert models.status_code == 200 and len(models.json()["items"]) >= 4
    assert rules.status_code == 200 and rules.json()["window_days"] == 30

    for payload in (summary, all_recs, detail.json(), recon, models.json(), rules.json()):
        _assert_no_forbidden_keys(payload)


def test_empty_database_summary_returns_zeroed_empty_state(api_client: TestClient) -> None:
    """Before any ingestion run, GET /summary returns zeroed totals and last_run_at=None."""
    resp = api_client.get("/api/v1/summary")
    assert resp.status_code == 200
    body = resp.json()
    assert body["last_run_at"] is None
    assert body["total_monthly_spend"] == 0.0
    assert body["potential_monthly_savings"] == 0.0
    assert body["spend_by_service"] == []
    assert body["savings_by_rule"] == []
