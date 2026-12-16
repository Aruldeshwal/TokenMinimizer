"""Performance and memory-ceiling tests on the reference 30-day dataset."""

from __future__ import annotations

import time
import tracemalloc
from pathlib import Path

import duckdb
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from backend.db.base import Base, build_engine, get_db
from backend.engine.detectors.base import DetectionContext, get_enabled_rules, load_rules_config
from backend.engine.ingest import build_warehouse
from backend.main import create_app
from backend.tests.conftest import REPO_ROOT, copy_reference_dataset


def test_full_ingestion_and_detection_under_10s_and_512mb(tmp_path: Path) -> None:
    """Full warehouse build plus all 11 detectors finishes in <10s and <512 MB traced memory."""
    data_dir = copy_reference_dataset(tmp_path / "perf_data")
    rules = load_rules_config(REPO_ROOT / "backend" / "config" / "rules.yaml")

    tracemalloc.start()
    t0 = time.perf_counter()
    con = duckdb.connect(":memory:")
    ingest_res = build_warehouse(con=con, data_dir=data_dir, window_days=30)
    ctx = DetectionContext(
        run_id="perf-run",
        window_start=ingest_res.window_start,
        window_end=ingest_res.window_end,
        window_days=30,
        scale=30.0 / ingest_res.observed_days,
        rules=rules,
        prices=ingest_res.price_books,
        reconciliation=ingest_res.reconciliation,
    )
    recs = []
    for fn in get_enabled_rules(rules).values():
        recs.extend(fn(con, ctx))
    elapsed = time.perf_counter() - t0
    _cur_mem, peak_mem = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    assert len(recs) == 12
    assert elapsed < 10.0, f"Pipeline took {elapsed:.2f}s (limit 10s)"
    assert peak_mem < 512 * 1024 * 1024, f"Peak traced memory {peak_mem} bytes exceeded 512 MB"


def test_warm_summary_and_recommendations_endpoints_meet_latency_slos(tmp_path: Path) -> None:
    """Warm GET /summary (<200ms) and GET /recommendations (<150ms) meet response latency SLOs."""
    db_file = tmp_path / "perf_api.db"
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
    assert client.post("/api/v1/ingest/run").status_code == 200

    # Warm-up calls
    assert client.get("/api/v1/summary").status_code == 200
    assert client.get("/api/v1/recommendations").status_code == 200

    t_sum0 = time.perf_counter()
    assert client.get("/api/v1/summary").status_code == 200
    sum_ms = (time.perf_counter() - t_sum0) * 1000.0

    t_rec0 = time.perf_counter()
    assert client.get("/api/v1/recommendations").status_code == 200
    rec_ms = (time.perf_counter() - t_rec0) * 1000.0

    assert sum_ms < 200.0, f"GET /summary took {sum_ms:.1f}ms (limit 200ms)"
    assert rec_ms < 150.0, f"GET /recommendations took {rec_ms:.1f}ms (limit 150ms)"
