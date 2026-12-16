"""Unit and reference tests for infrastructure optimization detectors (R1-R5)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import duckdb

from backend.engine.detectors import (
    infra_commitment,
    infra_consolidation,
    infra_family_migration,
    infra_rightsizing,
    infra_schedule,
)
from backend.engine.detectors.base import DetectionContext, load_rules_config
from backend.engine.ingest import build_warehouse
from backend.tests.conftest import (
    REPO_ROOT,
    copy_reference_dataset,
    make_cur_row,
    make_telemetry_row,
    write_test_dataset,
)


def _ctx_from_ingest(ingest_res) -> DetectionContext:
    """Build a DetectionContext from an IngestResult and rules.yaml."""
    rules = load_rules_config(REPO_ROOT / "backend" / "config" / "rules.yaml")
    return DetectionContext(
        run_id="test-run",
        window_start=ingest_res.window_start,
        window_end=ingest_res.window_end,
        window_days=ingest_res.window_days,
        scale=30.0 / ingest_res.observed_days,
        rules=rules,
        prices=ingest_res.price_books,
        reconciliation=ingest_res.reconciliation,
    )


def test_p0_infra_detectors_match_reference_dataset_targets(tmp_path: Path) -> None:
    """All four P0 infra detectors match reference targets with zero spurious items."""
    data_dir = copy_reference_dataset(tmp_path / "ref_data")
    con = duckdb.connect(":memory:")
    ingest_res = build_warehouse(con=con, data_dir=data_dir, window_days=30)
    ctx = _ctx_from_ingest(ingest_res)

    rs_recs = infra_rightsizing.detect(con, ctx)
    assert len(rs_recs) == 1
    assert rs_recs[0].service_name == "checkout-api"
    assert rs_recs[0].resource_identifier == "i-0a1c2b3d4e5f60001"
    assert abs(rs_recs[0].estimated_monthly_savings - 1620.00) <= 1620.00 * 0.05
    assert abs(rs_recs[0].confidence_score - 84) <= 3
    assert rs_recs[0].performance_impact == "medium"

    fm_recs = infra_family_migration.detect(con, ctx)
    assert len(fm_recs) == 1
    assert fm_recs[0].service_name == "checkout-api"
    assert fm_recs[0].resource_identifier == "i-0b2d3c4e5f60718293"
    assert abs(fm_recs[0].estimated_monthly_savings - 760.00) <= 760.00 * 0.05
    assert abs(fm_recs[0].confidence_score - 82) <= 3
    assert fm_recs[0].performance_impact == "low"

    sched_recs = infra_schedule.detect(con, ctx)
    assert len(sched_recs) == 1
    assert sched_recs[0].service_name == "nightly-etl"
    assert sched_recs[0].resource_identifier == "i-0c3d4e5f60718293a"
    assert abs(sched_recs[0].estimated_monthly_savings - 1735.70) <= 1735.70 * 0.05
    assert abs(sched_recs[0].confidence_score - 95) <= 3
    assert sched_recs[0].performance_impact == "low"

    comm_recs = infra_commitment.detect(con, ctx)
    assert len(comm_recs) == 1
    assert comm_recs[0].service_name == "account"
    assert comm_recs[0].resource_identifier == "account:under_covered"
    assert abs(comm_recs[0].estimated_monthly_savings - 1240.00) <= 1240.00 * 0.05
    assert abs(comm_recs[0].confidence_score - 78) <= 3
    assert comm_recs[0].performance_impact == "low"


def test_spiky_and_short_history_workloads_are_not_rightsized(tmp_path: Path) -> None:
    """Spiky p95/p50 > 2.0 and <14-day resources never produce rightsizing recommendations."""
    start = datetime(2026, 11, 1, 0, 0, 0, tzinfo=UTC)
    cur_rows = []
    tel_rows = []
    for d in range(20):
        ts = start + timedelta(days=d)
        cur_rows.append(
            make_cur_row(
                line_item_usage_start_date=ts,
                line_item_resource_id="i-spiky",
                product_instance_type="m5.24xlarge",
                line_item_unblended_cost=150.0,
            )
        )
        # 20 hours at 10% and 4 hours at 75% per day -> p50=10, p95=75 (ratio 7.5 > 2.0)
        for h in range(24):
            ht = ts + timedelta(hours=h)
            cpu = 75.0 if h < 4 else 10.0
            tel_rows.append(make_telemetry_row(timestamp_utc=ht, resource_id="i-spiky", value=cpu))
            tel_rows.append(
                make_telemetry_row(
                    timestamp_utc=ht,
                    resource_id="i-spiky",
                    metric="memory_utilization_pct",
                    value=30.0,
                )
            )

    for d in range(10):
        ts = start + timedelta(days=d)
        cur_rows.append(
            make_cur_row(
                line_item_usage_start_date=ts,
                line_item_resource_id="i-short",
                product_instance_type="m5.24xlarge",
                line_item_unblended_cost=150.0,
            )
        )
        tel_rows.append(make_telemetry_row(timestamp_utc=ts, resource_id="i-short", value=10.0))
        tel_rows.append(
            make_telemetry_row(
                timestamp_utc=ts,
                resource_id="i-short",
                metric="memory_utilization_pct",
                value=20.0,
            )
        )

    data_dir = write_test_dataset(tmp_path / "neg_rs", cur_rows, tel_rows, [])
    con = duckdb.connect(":memory:")
    ingest_res = build_warehouse(con=con, data_dir=data_dir, window_days=30)
    assert infra_rightsizing.detect(con, _ctx_from_ingest(ingest_res)) == []


def test_family_migration_skips_missing_arch_tag_and_windows(tmp_path: Path) -> None:
    """Missing arch_compatible tag or Windows OS never emits Graviton migration."""
    start = datetime(2026, 11, 1, 0, 0, 0, tzinfo=UTC)
    cur_rows = []
    tel_rows = []
    for d in range(15):
        ts = start + timedelta(days=d)
        cur_rows.append(
            make_cur_row(
                line_item_usage_start_date=ts,
                line_item_resource_id="i-notag",
                product_instance_type="m5.24xlarge",
                line_item_unblended_cost=200.0,
                resource_tags_user_arch_compatible=None,
            )
        )
        cur_rows.append(
            make_cur_row(
                line_item_usage_start_date=ts,
                line_item_resource_id="i-windows",
                product_instance_type="m5.24xlarge",
                product_operating_system="Windows",
                line_item_unblended_cost=200.0,
                resource_tags_user_arch_compatible="true",
            )
        )
        for rid in ("i-notag", "i-windows"):
            tel_rows.append(make_telemetry_row(timestamp_utc=ts, resource_id=rid, value=30.0))
            tel_rows.append(
                make_telemetry_row(
                    timestamp_utc=ts,
                    resource_id=rid,
                    metric="memory_utilization_pct",
                    value=40.0,
                )
            )

    data_dir = write_test_dataset(tmp_path / "neg_fm", cur_rows, tel_rows, [])
    con = duckdb.connect(":memory:")
    ingest_res = build_warehouse(con=con, data_dir=data_dir, window_days=30)
    assert infra_family_migration.detect(con, _ctx_from_ingest(ingest_res)) == []


def test_schedule_skips_prod_and_already_scheduled_instances(tmp_path: Path) -> None:
    """Prod idle instances and staging instances already stopped off-hours do not fire."""
    start = datetime(2026, 11, 1, 0, 0, 0, tzinfo=UTC)
    cur_rows = []
    tel_rows = []
    for d in range(20):
        day_ts = start + timedelta(days=d)
        cur_rows.append(
            make_cur_row(
                line_item_usage_start_date=day_ts,
                line_item_resource_id="i-prod-idle",
                product_instance_type="r5.8xlarge",
                line_item_unblended_cost=100.0,
                resource_tags_user_env="prod",
            )
        )
        cur_rows.append(
            make_cur_row(
                line_item_usage_start_date=day_ts,
                line_item_resource_id="i-already-sched",
                product_instance_type="r5.8xlarge",
                line_item_unblended_cost=100.0,
                resource_tags_user_env="staging",
            )
        )
        for h in range(24):
            ht = day_ts + timedelta(hours=h)
            tel_rows.append(
                make_telemetry_row(
                    timestamp_utc=ht, resource_id="i-prod-idle", env="prod", value=2.0
                )
            )
            tel_rows.append(
                make_telemetry_row(
                    timestamp_utc=ht,
                    resource_id="i-prod-idle",
                    env="prod",
                    metric="request_count",
                    value=0.0,
                )
            )
            # Only emit weekday daytime telemetry for i-already-sched (<90% off-hours running)
            if h in (14, 15, 16, 17):
                tel_rows.append(
                    make_telemetry_row(
                        timestamp_utc=ht,
                        resource_id="i-already-sched",
                        env="staging",
                        value=50.0,
                    )
                )

    data_dir = write_test_dataset(tmp_path / "neg_sched", cur_rows, tel_rows, [])
    con = duckdb.connect(":memory:")
    ingest_res = build_warehouse(con=con, data_dir=data_dir, window_days=30)
    assert infra_schedule.detect(con, _ctx_from_ingest(ingest_res)) == []


def test_commitment_does_not_fire_when_coverage_and_utilization_are_healthy(tmp_path: Path) -> None:
    """Account with 92% coverage and 94% plan utilization emits zero commitment items."""
    start = datetime(2026, 11, 1, 0, 0, 0, tzinfo=UTC)
    cur_rows = []
    for h in range(25 * 24):
        ts = start + timedelta(hours=h)
        cur_rows.append(
            make_cur_row(
                line_item_usage_start_date=ts,
                line_item_resource_id="i-cov",
                line_item_line_item_type="SavingsPlanCoveredUsage",
                pricing_term="SavingsPlan",
                line_item_unblended_cost=9.2,
                savings_plan_savings_plan_effective_cost=9.2,
                savings_plan_total_commitment_to_date=1000.0,
                savings_plan_used_commitment=940.0,
            )
        )
        cur_rows.append(
            make_cur_row(
                line_item_usage_start_date=ts,
                line_item_resource_id="i-od",
                line_item_line_item_type="Usage",
                pricing_term="OnDemand",
                line_item_unblended_cost=0.8,
            )
        )

    data_dir = write_test_dataset(tmp_path / "neg_comm", cur_rows, [], [])
    con = duckdb.connect(":memory:")
    ingest_res = build_warehouse(con=con, data_dir=data_dir, window_days=30)
    assert infra_commitment.detect(con, _ctx_from_ingest(ingest_res)) == []


def test_infra_consolidation_reference_and_two_instance_negative_control(tmp_path: Path) -> None:
    """Reference 4x c5.xlarge consolidates to $249.50; 2 instances never consolidate."""
    data_dir = copy_reference_dataset(tmp_path / "ref_data")
    con = duckdb.connect(":memory:")
    ingest_res = build_warehouse(con=con, data_dir=data_dir, window_days=30)
    cons_recs = infra_consolidation.detect(con, _ctx_from_ingest(ingest_res))
    assert len(cons_recs) == 1
    assert cons_recs[0].service_name == "nightly-etl"
    assert cons_recs[0].resource_identifier == "c5-group-nightly-etl"
    assert abs(cons_recs[0].estimated_monthly_savings - 249.50) <= 249.50 * 0.05
    assert abs(cons_recs[0].confidence_score - 74) <= 3
    assert cons_recs[0].performance_impact == "medium"

    # Negative control: only 2 under-utilized instances (< min_group_size=3)
    start = datetime(2026, 11, 1, 0, 0, 0, tzinfo=UTC)
    cur_rows = []
    tel_rows = []
    for d in range(16):
        ts = start + timedelta(days=d)
        for idx in (1, 2):
            rid = f"i-pair-{idx}"
            cur_rows.append(
                make_cur_row(
                    line_item_usage_start_date=ts,
                    line_item_resource_id=rid,
                    product_instance_type="c5.xlarge",
                    line_item_unblended_cost=10.0,
                )
            )
            tel_rows.append(make_telemetry_row(timestamp_utc=ts, resource_id=rid, value=20.0))
            tel_rows.append(
                make_telemetry_row(
                    timestamp_utc=ts,
                    resource_id=rid,
                    metric="memory_utilization_pct",
                    value=25.0,
                )
            )
    neg_dir = write_test_dataset(tmp_path / "neg_cons", cur_rows, tel_rows, [])
    con2 = duckdb.connect(":memory:")
    ingest2 = build_warehouse(con=con2, data_dir=neg_dir, window_days=30)
    assert infra_consolidation.detect(con2, _ctx_from_ingest(ingest2)) == []
