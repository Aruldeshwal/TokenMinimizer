"""Integration tests for DuckDB warehouse ingestion, marts, quarantine, and idempotency."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import duckdb

from backend.engine.ingest import build_warehouse
from backend.tests.conftest import (
    copy_reference_dataset,
    make_cur_row,
    make_gateway_row,
    make_telemetry_row,
    write_test_dataset,
)


def test_reference_marts_have_expected_counts_grains_and_no_null_costs(tmp_path: Path) -> None:
    """Reference ingestion produces expected mart counts, unique grains, and non-null costs."""
    data_dir = copy_reference_dataset(tmp_path / "ref_data")
    con = duckdb.connect(":memory:")
    result = build_warehouse(con=con, data_dir=data_dir, window_days=30)

    assert result.duration_ms < 10_000
    assert result.records_processed.cur_rows == 14400
    assert result.records_processed.telemetry_rows == 29520
    assert result.records_processed.ai_gateway_rows == 52000
    assert result.infra_spend == 41000.00
    assert result.ai_spend == 23200.00
    assert result.total_spend == 64200.00

    assert (
        con.execute("SELECT COUNT(*) FROM stg_cur WHERE effective_cost IS NULL").fetchone()[0] == 0
    )
    assert (
        con.execute(
            "SELECT COUNT(*) FROM mart_resource_profile WHERE monthly_cost IS NULL"
        ).fetchone()[0]
        == 0
    )

    # Grain uniqueness checks
    dup_res_daily = con.execute(
        """
        SELECT COUNT(*) FROM (
            SELECT usage_date, resource_id FROM mart_resource_daily
            GROUP BY 1, 2 HAVING COUNT(*) > 1
        )
        """
    ).fetchone()[0]
    assert dup_res_daily == 0

    dup_profile = con.execute(
        """
        SELECT COUNT(*) FROM (
            SELECT resource_id FROM mart_resource_profile GROUP BY 1 HAVING COUNT(*) > 1
        )
        """
    ).fetchone()[0]
    assert dup_profile == 0

    dup_app_ai = con.execute(
        """
        SELECT COUNT(*) FROM (
            SELECT usage_date, tag_app, model_id FROM mart_app_ai_daily
            GROUP BY 1, 2, 3 HAVING COUNT(*) > 1
        )
        """
    ).fetchone()[0]
    assert dup_app_ai == 0

    dup_rec_model = con.execute(
        """
        SELECT COUNT(*) FROM (
            SELECT model_id FROM mart_reconciliation_model GROUP BY 1 HAVING COUNT(*) > 1
        )
        """
    ).fetchone()[0]
    assert dup_rec_model == 0

    # Verify checkout-api API node profile values
    api_row = con.execute(
        """
        SELECT monthly_cost, p50_cpu_pct, p95_cpu_pct, observation_days, insufficient_history
        FROM mart_resource_profile
        WHERE resource_id = 'i-0a1c2b3d4e5f60001'
        """
    ).fetchone()
    assert api_row is not None
    assert abs(api_row[0] - 3240.00) < 0.01
    assert abs(api_row[1] - 10.0) <= 0.5
    assert abs(api_row[2] - 14.0) <= 0.5
    assert api_row[3] == 30
    assert api_row[4] is False


def test_re_ingestion_is_idempotent_on_all_marts(tmp_path: Path) -> None:
    """Running build_warehouse twice on the same connection leaves all mart counts unchanged."""
    data_dir = copy_reference_dataset(tmp_path / "ref_data")
    con = duckdb.connect(":memory:")

    marts = [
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
    res1 = build_warehouse(con=con, data_dir=data_dir, window_days=30)
    counts1 = {m: con.execute(f"SELECT COUNT(*) FROM {m}").fetchone()[0] for m in marts}

    res2 = build_warehouse(con=con, data_dir=data_dir, window_days=30)
    counts2 = {m: con.execute(f"SELECT COUNT(*) FROM {m}").fetchone()[0] for m in marts}

    assert counts1 == counts2
    assert res1.infra_spend == res2.infra_spend
    assert res1.ai_spend == res2.ai_spend
    assert res1.reconciliation.drift_pct == res2.reconciliation.drift_pct


def test_quarantine_null_tags_and_insufficient_history_flags(tmp_path: Path) -> None:
    """Malformed rows are quarantined, null tags land in unattributed, and <14d history flags."""
    base_ts = datetime(2026, 11, 10, 12, 0, 0, tzinfo=UTC)
    cur_rows = [
        # Valid untagged EC2 instance (only 5 days of telemetry -> insufficient_history)
        make_cur_row(
            line_item_usage_start_date=base_ts,
            line_item_resource_id="i-short001",
            line_item_unblended_cost=120.0,
            resource_tags_user_app=None,
            resource_tags_user_env=None,
        ),
        # Quarantined: EC2 with NULL resource_id
        make_cur_row(
            line_item_usage_start_date=base_ts,
            line_item_resource_id=None,
            line_item_unblended_cost=50.0,
        ),
        # Quarantined: negative operating cost
        make_cur_row(
            line_item_usage_start_date=base_ts,
            line_item_resource_id="i-neg001",
            line_item_unblended_cost=-10.0,
        ),
        # Excluded non-operating Credit row (not quarantined, not in spend)
        make_cur_row(
            line_item_usage_start_date=base_ts,
            line_item_line_item_type="Credit",
            line_item_resource_id="i-short001",
            line_item_unblended_cost=-25.0,
        ),
    ]
    tel_rows = [
        make_telemetry_row(
            timestamp_utc=base_ts + timedelta(days=d),
            resource_id="i-short001",
            service_name=None,
            value=20.0,
        )
        for d in range(5)
    ] + [
        # Orphan telemetry resource absent from CUR
        make_telemetry_row(
            timestamp_utc=base_ts,
            resource_id="i-orphan999",
            service_name="ghost",
            value=50.0,
        )
    ]
    gw_rows = [
        # NULL tag_app -> lands in 'unattributed'
        make_gateway_row(request_id="req_null_app", tag_app=None, timestamp_utc=base_ts),
        # Unknown model -> quarantined in unpriced_requests
        make_gateway_row(
            request_id="req_unknown_model",
            model_id="unknown.model-v9",
            timestamp_utc=base_ts,
        ),
    ]

    data_dir = write_test_dataset(tmp_path / "fixture", cur_rows, tel_rows, gw_rows)
    con = duckdb.connect(":memory:")
    result = build_warehouse(con=con, data_dir=data_dir, window_days=30)

    assert result.data_quality.quarantined_cur_rows == 2
    assert result.data_quality.unpriced_requests == 1
    assert result.data_quality.unattributed_gateway_rows == 1
    assert result.data_quality.insufficient_history_resources == 1
    assert result.data_quality.orphan_telemetry_resources == 1
    assert result.data_quality.untagged_cur_spend_usd == 120.00
    assert result.infra_spend == 120.00

    unattr_app = con.execute("SELECT DISTINCT tag_app FROM stg_ai_requests").fetchone()[0]
    assert unattr_app == "unattributed"
