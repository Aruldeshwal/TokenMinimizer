"""CLI utility to build the DuckDB warehouse and inspect mart counts and reconciliation."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import duckdb

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.config.settings import settings  # noqa: E402
from backend.engine.ingest import build_warehouse  # noqa: E402

MARTS = [
    "stg_cur",
    "stg_telemetry",
    "stg_ai_requests",
    "mart_resource_daily",
    "mart_resource_profile",
    "mart_app_ai_daily",
    "mart_cur_bedrock_daily",
    "mart_reconciliation_daily",
    "mart_reconciliation_model",
    "mart_attribution_daily",
    "mart_waste_daily",
]


def _resolve_data_dir() -> Path:
    """Resolve the repository data directory consistently."""
    if settings.DATA_DIR.as_posix() == "data":
        return REPO_ROOT / "data"
    return settings.DATA_DIR.resolve()


def main() -> None:
    """Run warehouse ingestion in memory and print mart row counts and reconciliation."""
    con = duckdb.connect(":memory:")
    result = build_warehouse(
        con=con, data_dir=_resolve_data_dir(), window_days=settings.WINDOW_DAYS
    )

    counts = {
        name: int(con.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]) for name in MARTS
    }
    payload = {
        "duration_ms": result.duration_ms,
        "infra_spend": result.infra_spend,
        "ai_spend": result.ai_spend,
        "total_spend": result.total_spend,
        "mart_counts": counts,
        "reconciliation": result.reconciliation.model_dump(),
        "data_quality": result.data_quality.model_dump(),
    }
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
