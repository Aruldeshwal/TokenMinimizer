"""Unit and integration tests for gateway pricing, CUR reconciliation, and drift allocation."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import duckdb

from backend.engine.attribution import classify_drift_quality
from backend.engine.ingest import build_warehouse
from backend.tests.conftest import (
    copy_reference_dataset,
    make_cur_row,
    make_gateway_row,
    make_telemetry_row,
    write_test_dataset,
)

SONNET_ID = "anthropic.claude-3-5-sonnet-20241022-v2:0"
HAIKU_ID = "anthropic.claude-3-5-haiku-20241022-v1:0"
TITAN_ID = "amazon.titan-embed-text-v2:0"
LLAMA_ID = "meta.llama3-1-70b-instruct-v1:0"


def test_gateway_cost_model_prices_input_output_cache_read_and_write(tmp_path: Path) -> None:
    """Gateway cost model prices uncached, cache-read, cache-write, and output tokens accurately."""
    ts = datetime(2026, 11, 15, 12, 0, 0, tzinfo=UTC)
    # Sonnet: input 0.003, output 0.015, cache_read 0.0003, cache_write 0.00375
    # input=10000, cache_read=4000, cache_write=1000, output=500
    # uncached_in = 5000 -> 5 * 0.003 = 0.015
    # cache_read  = 4000 -> 4 * 0.0003 = 0.0012
    # cache_write = 1000 -> 1 * 0.00375 = 0.00375
    # output      = 500  -> 0.5 * 0.015 = 0.0075
    # total = 0.02745
    gw_rows = [
        make_gateway_row(
            request_id="req_cache_math",
            timestamp_utc=ts,
            model_id=SONNET_ID,
            input_tokens=10000,
            prefix_tokens=5000,
            context_tokens=5000,
            output_tokens=500,
            cache_read_tokens=4000,
            cache_write_tokens=1000,
            cost_usd=0.0,  # Ignored by authoritative price_requests()
        )
    ]
    cur_rows = [
        make_cur_row(
            line_item_usage_start_date=ts,
            line_item_product_code="AmazonBedrock",
            line_item_usage_type=f"USE1-InputTokens-{SONNET_ID}",
            line_item_operation="InvokeModel",
            line_item_resource_id=None,
            pricing_unit="1K tokens",
            line_item_unblended_cost=0.02745,
            product_instance_type=None,
            product_operating_system=None,
        )
    ]
    data_dir = write_test_dataset(tmp_path / "gw_cost", cur_rows, [], gw_rows)
    con = duckdb.connect(":memory:")
    build_warehouse(con=con, data_dir=data_dir, window_days=30)

    computed = con.execute("SELECT cost_usd FROM stg_ai_requests").fetchone()[0]
    assert abs(computed - 0.02745) < 1e-9


def test_reference_reconciliation_identity_and_model_drifts(tmp_path: Path) -> None:
    """Reference dataset satisfies reconciliation identity and exact per-model drift targets."""
    data_dir = copy_reference_dataset(tmp_path / "ref_data")
    con = duckdb.connect(":memory:")
    result = build_warehouse(con=con, data_dir=data_dir, window_days=30)
    rec = result.reconciliation

    assert abs((rec.attributed_ai_spend + rec.shadow_ai_spend) - rec.cur_ai_spend) <= 0.01
    assert rec.cur_ai_spend == 23200.00
    assert rec.gateway_computed_spend == 20830.00
    assert rec.attributed_ai_spend == 21980.00
    assert rec.shadow_ai_spend == 1220.00
    assert rec.drift_usd == 1150.00
    assert rec.drift_pct == 4.96
    assert rec.quality == "ok"
    assert rec.warning_count == 1
    assert len(rec.warnings) == 1
    assert rec.warnings[0].model_id == HAIKU_ID
    assert rec.warnings[0].drift_pct == 9.31
    assert rec.warnings[0].quality == "warning"

    by_model = {m.model_id: m for m in rec.by_model}
    assert by_model[SONNET_ID].drift_pct == 4.55
    assert by_model[SONNET_ID].quality == "ok"
    assert by_model[HAIKU_ID].drift_pct == 9.31
    assert by_model[HAIKU_ID].quality == "warning"
    assert by_model[TITAN_ID].drift_pct == 4.89
    assert by_model[TITAN_ID].quality == "ok"

    assert len(rec.shadow_spend) == 1
    assert rec.shadow_spend[0].model_id == LLAMA_ID
    assert rec.shadow_spend[0].cur_cost == 1220.00

    # Shadow spend must never be allocated to any app
    llama_attr_count = con.execute(
        "SELECT COUNT(*) FROM mart_attribution_daily WHERE model_id = ?",
        [LLAMA_ID],
    ).fetchone()[0]
    assert llama_attr_count == 0

    # Daily drift allocation sums to daily model drift
    max_daily_err = con.execute(
        """
        WITH alloc AS (
            SELECT usage_date, model_id, SUM(drift_share_usd) AS sum_share
            FROM mart_attribution_daily
            GROUP BY 1, 2
        )
        SELECT COALESCE(MAX(ABS(a.sum_share - r.drift_usd)), 0.0)
        FROM alloc AS a
        JOIN mart_reconciliation_daily AS r
          ON a.usage_date = r.usage_date AND a.model_id = r.model_id
        """
    ).fetchone()[0]
    assert max_daily_err < 1e-6


def test_proportional_drift_allocation_and_critical_warning_fixture(tmp_path: Path) -> None:
    """Proportional drift splits across apps by gateway share and >15% drift marks critical."""
    ts = datetime(2026, 11, 15, 12, 0, 0, tzinfo=UTC)
    # Two apps on Sonnet: app-a spends $0.60, app-b spends $0.20 (gateway=$0.80); CUR=$1.00
    # drift_usd = $0.20, drift_pct = 20.0% -> critical!
    # Plus shadow model Llama CUR=$0.50 (no gateway rows).
    # app-a: 200k input tokens ($0.60); app-b: 66.666...k? Use exact integer tokens:
    # app-a: 200,000 input * 0.003/1k = $0.60
    # app-b: 50,000 input * 0.003/1k + 10,000 output * 0.015/1k = $0.30 (gateway=$0.90)
    # CUR Sonnet = $1.125 -> drift = 0.225, drift_pct = 20.0% (critical!)
    gw_rows = [
        make_gateway_row(
            request_id="req_a",
            timestamp_utc=ts,
            tag_app="app-a",
            model_id=SONNET_ID,
            input_tokens=200_000,
            context_tokens=200_000,
            output_tokens=0,
        ),
        make_gateway_row(
            request_id="req_b",
            timestamp_utc=ts,
            tag_app="app-b",
            model_id=SONNET_ID,
            input_tokens=50_000,
            context_tokens=50_000,
            output_tokens=10_000,
        ),
    ]
    cur_rows = [
        make_cur_row(
            line_item_usage_start_date=ts,
            line_item_product_code="AmazonBedrock",
            line_item_usage_type=f"USE1-InputTokens-{SONNET_ID}",
            line_item_operation="InvokeModel",
            line_item_resource_id=None,
            pricing_unit="1K tokens",
            line_item_unblended_cost=1.125,
            product_instance_type=None,
            product_operating_system=None,
        ),
        make_cur_row(
            line_item_usage_start_date=ts,
            line_item_product_code="AmazonBedrock",
            line_item_usage_type=f"USE1-InputTokens-{LLAMA_ID}",
            line_item_operation="InvokeModel",
            line_item_resource_id=None,
            pricing_unit="1K tokens",
            line_item_unblended_cost=0.50,
            product_instance_type=None,
            product_operating_system=None,
            resource_tags_user_app=None,
        ),
        make_cur_row(
            line_item_usage_start_date=ts,
            line_item_resource_id="i-infra-1",
            line_item_unblended_cost=10.0,
        ),
    ]
    tel_rows = [make_telemetry_row(timestamp_utc=ts, resource_id="i-infra-1")]

    data_dir = write_test_dataset(tmp_path / "crit_fix", cur_rows, tel_rows, gw_rows)
    con = duckdb.connect(":memory:")
    result = build_warehouse(con=con, data_dir=data_dir, window_days=30)
    rec = result.reconciliation

    assert abs((rec.attributed_ai_spend + rec.shadow_ai_spend) - rec.cur_ai_spend) <= 0.01
    assert rec.warning_count == 1
    assert rec.warnings[0].model_id == SONNET_ID
    assert rec.warnings[0].quality == "critical"
    assert rec.warnings[0].drift_pct == 20.0

    # app-a had 2/3 of gateway cost -> gets 2/3 of $1.125 = $0.75 attributed
    attr_rows = dict(
        con.execute("SELECT tag_app, attributed_cost_usd FROM mart_attribution_daily").fetchall()
    )
    assert abs(attr_rows["app-a"] - 0.75) < 1e-6
    assert abs(attr_rows["app-b"] - 0.375) < 1e-6


def test_drift_classification_boundaries() -> None:
    """Drift thresholds classify <=5% as ok, <=15% as warning, and >15% as critical."""
    assert classify_drift_quality(0.0) == "ok"
    assert classify_drift_quality(5.0) == "ok"
    assert classify_drift_quality(-5.0) == "ok"
    assert classify_drift_quality(5.01) == "warning"
    assert classify_drift_quality(15.0) == "warning"
    assert classify_drift_quality(-15.0) == "warning"
    assert classify_drift_quality(15.01) == "critical"
    assert classify_drift_quality(-20.0) == "critical"
