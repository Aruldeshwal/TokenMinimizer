"""Timezone, DST transition, and UTC usage_date alignment tests."""

from __future__ import annotations

import copy
from datetime import UTC, datetime, timedelta
from pathlib import Path

import duckdb

from backend.engine.detectors import infra_schedule
from backend.engine.detectors.base import DetectionContext, load_rules_config
from backend.engine.ingest import build_warehouse
from backend.tests.conftest import (
    REPO_ROOT,
    make_cur_row,
    make_telemetry_row,
    write_test_dataset,
)


def test_usage_date_matches_in_cur_and_telemetry_for_same_utc_instant(tmp_path: Path) -> None:
    """UTC usage_date matches across stg_cur and stg_telemetry even near midnight and DST."""
    # Nov 1, 2026 05:30Z is DST fallback night in America/New_York (01:30 EDT -> 01:00 EST)
    instants = [
        datetime(2026, 11, 1, 4, 30, 0, tzinfo=UTC),
        datetime(2026, 11, 1, 5, 30, 0, tzinfo=UTC),
        datetime(2026, 11, 1, 23, 30, 0, tzinfo=UTC),
        datetime(2026, 11, 2, 0, 30, 0, tzinfo=UTC),
    ]
    cur_rows = [
        make_cur_row(
            line_item_usage_start_date=ts,
            line_item_resource_id="i-tz-01",
            line_item_unblended_cost=5.0,
        )
        for ts in instants
    ]
    tel_rows = [
        make_telemetry_row(timestamp_utc=ts, resource_id="i-tz-01", value=10.0) for ts in instants
    ]
    data_dir = write_test_dataset(tmp_path / "tz_align", cur_rows, tel_rows, [])
    con = duckdb.connect(":memory:")
    build_warehouse(con=con, data_dir=data_dir, window_days=30)

    cur_dates = con.execute("SELECT DISTINCT usage_date FROM stg_cur ORDER BY 1").fetchall()
    tel_dates = con.execute("SELECT DISTINCT usage_date FROM stg_telemetry ORDER BY 1").fetchall()
    assert cur_dates == tel_dates


def test_schedule_off_hours_fraction_respects_configured_window_and_timezone(
    tmp_path: Path,
) -> None:
    """Changing active_window changes off_fraction without DST 23/25-hour artifacts."""
    # Build 20 days starting Nov 1, 2026 (includes US DST fallback week)
    start = datetime(2026, 11, 1, 0, 0, 0, tzinfo=UTC)
    cur_rows = []
    tel_rows = []
    for h in range(20 * 24):
        ts = start + timedelta(hours=h)
        cur_rows.append(
            make_cur_row(
                line_item_usage_start_date=ts,
                line_item_resource_id="i-sched-tz",
                product_instance_type="r5.8xlarge",
                line_item_unblended_cost=4.0,
                resource_tags_user_app="etl-tz",
                resource_tags_user_env="staging",
            )
        )
        tel_rows.append(
            make_telemetry_row(
                timestamp_utc=ts,
                resource_id="i-sched-tz",
                service_name="etl-tz",
                env="staging",
                value=1.0,
            )
        )
        tel_rows.append(
            make_telemetry_row(
                timestamp_utc=ts,
                resource_id="i-sched-tz",
                service_name="etl-tz",
                env="staging",
                metric="request_count",
                value=0.0,
            )
        )

    data_dir = write_test_dataset(tmp_path / "tz_sched", cur_rows, tel_rows, [])
    con = duckdb.connect(":memory:")
    ingest_res = build_warehouse(con=con, data_dir=data_dir, window_days=30)

    base_rules = load_rules_config(REPO_ROOT / "backend" / "config" / "rules.yaml")
    ctx_ny = DetectionContext(
        run_id="tz-ny",
        window_start=ingest_res.window_start,
        window_end=ingest_res.window_end,
        window_days=30,
        scale=30.0 / ingest_res.observed_days,
        rules=base_rules,
        prices=ingest_res.price_books,
        reconciliation=ingest_res.reconciliation,
    )
    recs_ny = infra_schedule.detect(con, ctx_ny)
    assert len(recs_ny) == 1
    assert recs_ny[0].evidence["off_hours_per_week"] == 108

    # Narrower active window (Mon-Fri 09:00-17:00 = 40h/wk -> 128 off-hours/wk) in UTC
    custom_rules = copy.deepcopy(base_rules)
    custom_rules["infra_schedule"]["active_window"] = "Mon-Fri 09:00-17:00"
    custom_rules["infra_schedule"]["timezone"] = "UTC"
    ctx_utc = ctx_ny.model_copy(update={"rules": custom_rules})
    recs_utc = infra_schedule.detect(con, ctx_utc)
    assert len(recs_utc) == 1
    assert recs_utc[0].evidence["off_hours_per_week"] == 128
    assert recs_utc[0].estimated_monthly_savings > recs_ny[0].estimated_monthly_savings
