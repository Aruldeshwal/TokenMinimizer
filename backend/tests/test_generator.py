"""Validation tests for the deterministic dataset generator (Phase 1 / Gate 1)."""

from __future__ import annotations

import hashlib
import re
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from backend.scripts.generate_mock_data import (
    HAIKU_ID,
    LLAMA_ID,
    SONNET_ID,
    TITAN_ID,
    generate_dataset,
)

NY_TZ = ZoneInfo("America/New_York")
WINDOW_START = datetime(2026, 11, 1, 0, 0, 0, tzinfo=UTC)
WINDOW_END = datetime(2026, 11, 30, 23, 59, 59, tzinfo=UTC)

CUR_COLUMNS = {
    "bill_payer_account_id",
    "line_item_usage_account_id",
    "line_item_line_item_type",
    "line_item_usage_start_date",
    "line_item_usage_end_date",
    "line_item_product_code",
    "line_item_usage_type",
    "line_item_operation",
    "line_item_resource_id",
    "line_item_usage_amount",
    "pricing_unit",
    "line_item_unblended_cost",
    "line_item_currency_code",
    "savings_plan_savings_plan_effective_cost",
    "savings_plan_savings_plan_arn",
    "savings_plan_total_commitment_to_date",
    "savings_plan_used_commitment",
    "pricing_term",
    "product_instance_type",
    "product_region",
    "product_operating_system",
    "resource_tags_user_app",
    "resource_tags_user_env",
    "resource_tags_user_team",
    "resource_tags_user_cost_center",
    "resource_tags_user_arch_compatible",
}

TELEMETRY_COLUMNS = {
    "timestamp_utc",
    "resource_id",
    "service_name",
    "env",
    "metric",
    "value",
    "unit",
}

GATEWAY_COLUMNS = {
    "request_id",
    "trace_id",
    "session_id",
    "timestamp_utc",
    "tag_app",
    "tag_env",
    "team",
    "provider",
    "model_id",
    "input_tokens",
    "prefix_tokens",
    "context_tokens",
    "output_tokens",
    "cache_read_tokens",
    "cache_write_tokens",
    "prompt_hash",
    "prompt_prefix_hash",
    "latency_ms",
    "ttft_ms",
    "status_code",
    "retry_attempt",
    "agent_step_index",
    "is_stream",
    "traffic_class",
    "task_class",
    "max_tokens",
    "temperature",
    "cost_usd",
}

MODEL_PRICING_COLUMNS = {
    "model_id",
    "display_name",
    "family",
    "tier",
    "input_usd_per_1k",
    "output_usd_per_1k",
    "cache_read_usd_per_1k",
    "cache_write_usd_per_1k",
    "supports_prompt_cache",
    "supports_batch",
    "context_window_tokens",
    "provisioned_mu_usd_month",
    "mu_tokens_per_min",
}

INSTANCE_PRICING_COLUMNS = {
    "instance_type",
    "family",
    "arch",
    "vcpu",
    "memory_gib",
    "on_demand_hourly_usd",
    "graviton_equivalent",
    "sp_1yr_no_upfront_rate",
}

ROUTING_MATRIX_COLUMNS = {
    "source_model_id",
    "target_model_id",
    "task_classes",
    "quality_risk",
    "notes",
}

COMMITMENT_TERMS_COLUMNS = {
    "term_id",
    "plan_type",
    "term_months",
    "payment_option",
    "discount_rate",
}


def _file_sha256(path: Path) -> str:
    """Return hex SHA-256 digest of a file."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_generated_schemas_and_no_forbidden_columns(tmp_path: Path) -> None:
    """Column sets match data_schemas.md exactly and contain no prompt text columns."""
    generate_dataset(data_dir=tmp_path, seed=42, salt="dev-salt-change-me")

    cur_schema = pq.read_schema(tmp_path / "cur" / "cur_export.parquet")
    tel_schema = pq.read_schema(tmp_path / "telemetry" / "telemetry_hourly.parquet")
    gw_schema = pq.read_schema(tmp_path / "ai_gateway" / "gateway_requests.parquet")

    assert set(cur_schema.names) == CUR_COLUMNS
    assert set(tel_schema.names) == TELEMETRY_COLUMNS
    assert set(gw_schema.names) == GATEWAY_COLUMNS

    model_df = pd.read_csv(tmp_path / "reference" / "model_pricing.csv")
    inst_df = pd.read_csv(tmp_path / "reference" / "instance_pricing.csv")
    route_df = pd.read_csv(tmp_path / "reference" / "routing_matrix.csv")
    comm_df = pd.read_csv(tmp_path / "reference" / "commitment_terms.csv")

    assert set(model_df.columns) == MODEL_PRICING_COLUMNS
    assert set(inst_df.columns) == INSTANCE_PRICING_COLUMNS
    assert set(route_df.columns) == ROUTING_MATRIX_COLUMNS
    assert set(comm_df.columns) == COMMITMENT_TERMS_COLUMNS

    forbidden = re.compile(r"prompt_text|completion_text|messages|body|content")
    all_cols = (
        list(cur_schema.names)
        + list(tel_schema.names)
        + list(gw_schema.names)
        + list(model_df.columns)
        + list(inst_df.columns)
        + list(route_df.columns)
        + list(comm_df.columns)
    )
    assert not any(forbidden.search(col) for col in all_cols)


def test_row_counts_window_and_totals_within_tolerance(tmp_path: Path) -> None:
    """Row counts are within 5% of schema approximations and totals match reference targets."""
    summary = generate_dataset(data_dir=tmp_path, seed=42, salt="dev-salt-change-me")

    assert 14400 * 0.95 <= summary["cur_rows"] <= 14400 * 1.05
    assert 28800 * 0.95 <= summary["telemetry_rows"] <= 28800 * 1.05
    assert 52000 * 0.95 <= summary["gateway_rows"] <= 52000 * 1.05

    assert abs(summary["infra_spend"] - 41000.00) <= 41000.00 * 0.01
    assert abs(summary["ai_spend"] - 23200.00) <= 23200.00 * 0.01
    assert abs(summary["total_spend"] - 64200.00) <= 64200.00 * 0.01
    assert abs(summary["gateway_spend"] - 20830.00) <= 20830.00 * 0.01
    assert abs(summary["shadow_spend"] - 1220.00) <= 1220.00 * 0.02

    cur_df = pd.read_parquet(tmp_path / "cur" / "cur_export.parquet")
    tel_df = pd.read_parquet(tmp_path / "telemetry" / "telemetry_hourly.parquet")
    gw_df = pd.read_parquet(tmp_path / "ai_gateway" / "gateway_requests.parquet")

    assert cur_df["line_item_usage_start_date"].min() >= WINDOW_START
    assert cur_df["line_item_usage_start_date"].max() <= WINDOW_END
    assert tel_df["timestamp_utc"].min() >= WINDOW_START
    assert tel_df["timestamp_utc"].max() <= WINDOW_END
    assert gw_df["timestamp_utc"].min() >= WINDOW_START
    assert gw_df["timestamp_utc"].max() <= WINDOW_END


def test_two_runs_produce_byte_identical_files(tmp_path: Path) -> None:
    """Running the generator twice produces identical SHA-256 hashes for every output file."""
    dir_a = tmp_path / "run_a"
    dir_b = tmp_path / "run_b"

    generate_dataset(data_dir=dir_a, seed=42, salt="dev-salt-change-me")
    generate_dataset(data_dir=dir_b, seed=42, salt="dev-salt-change-me")

    rel_paths = [
        Path("cur/cur_export.parquet"),
        Path("telemetry/telemetry_hourly.parquet"),
        Path("ai_gateway/gateway_requests.parquet"),
        Path("reference/model_pricing.csv"),
        Path("reference/instance_pricing.csv"),
        Path("reference/routing_matrix.csv"),
        Path("reference/commitment_terms.csv"),
    ]
    for rel in rel_paths:
        assert _file_sha256(dir_a / rel) == _file_sha256(dir_b / rel), f"Hash mismatch: {rel}"


def test_planted_inefficiencies_present_in_raw_rows(tmp_path: Path) -> None:
    """Every planted inefficiency and negative control exists in the raw generated rows."""
    generate_dataset(data_dir=tmp_path, seed=42, salt="dev-salt-change-me")
    cur_df = pd.read_parquet(tmp_path / "cur" / "cur_export.parquet")
    tel_df = pd.read_parquet(tmp_path / "telemetry" / "telemetry_hourly.parquet")
    gw_df = pd.read_parquet(tmp_path / "ai_gateway" / "gateway_requests.parquet")

    cur_df["effective_cost"] = cur_df["savings_plan_savings_plan_effective_cost"].fillna(
        cur_df["line_item_unblended_cost"]
    )

    # Infra: checkout-api API node ($3,240), worker ($3,800, arch_compatible), RDS (63% p95), spiky
    api_cost = cur_df.loc[
        cur_df["line_item_resource_id"] == "i-0a1c2b3d4e5f60001", "effective_cost"
    ].sum()
    assert abs(api_cost - 3240.00) < 0.01
    api_cpu = tel_df.loc[
        (tel_df["resource_id"] == "i-0a1c2b3d4e5f60001")
        & (tel_df["metric"] == "cpu_utilization_pct"),
        "value",
    ]
    assert np.quantile(api_cpu, 0.95) <= 15.0

    wrk_rows = cur_df.loc[cur_df["line_item_resource_id"] == "i-0b2d3c4e5f60718293"]
    assert abs(wrk_rows["effective_cost"].sum() - 3800.00) < 0.01
    assert (wrk_rows["resource_tags_user_arch_compatible"] == "true").all()

    spiky_cpu = tel_df.loc[
        (tel_df["resource_id"] == "i-0a1c2b3d4e5f60002")
        & (tel_df["metric"] == "cpu_utilization_pct"),
        "value",
    ]
    assert np.quantile(spiky_cpu, 0.95) / np.quantile(spiky_cpu, 0.50) > 2.0

    # Infra: nightly-etl idle off-hours r5.8xlarge ($2,699.98) and 4 x c5.xlarge ($499.00)
    r5_cost = cur_df.loc[
        cur_df["line_item_resource_id"] == "i-0c3d4e5f60718293a", "effective_cost"
    ].sum()
    assert abs(r5_cost - 2699.98) < 0.01
    r5_tel = tel_df.loc[tel_df["resource_id"] == "i-0c3d4e5f60718293a"].copy()
    local_hours = r5_tel["timestamp_utc"].dt.tz_convert(NY_TZ)
    off_mask = ~(
        (local_hours.dt.day_of_week < 5)
        & (local_hours.dt.hour >= 8)
        & (local_hours.dt.hour < 20)
    )
    off_req = r5_tel.loc[off_mask & (r5_tel["metric"] == "request_count"), "value"].sum()
    assert off_req == 0.0

    c5_cost = cur_df.loc[cur_df["product_instance_type"] == "c5.xlarge", "effective_cost"].sum()
    assert abs(c5_cost - 499.00) < 0.01

    # AI: rag-support-bot caching, context trimming, retries, loops, routing
    rag_sonnet = gw_df.loc[
        (gw_df["tag_app"] == "rag-support-bot") & (gw_df["model_id"] == SONNET_ID)
    ]
    prefix_counts = rag_sonnet.groupby("prompt_prefix_hash").size()
    top_prefix_hash = prefix_counts.idxmax()
    cached_candidates = rag_sonnet.loc[rag_sonnet["prompt_prefix_hash"] == top_prefix_hash]
    assert len(cached_candidates) >= 100
    assert (cached_candidates["prefix_tokens"] >= 1024).all()
    assert (cached_candidates["cache_read_tokens"] == 0).all()
    assert cached_candidates["timestamp_utc"].dt.date.nunique() >= 2

    assert (rag_sonnet["retry_attempt"] >= 2).sum() >= 100
    # Verify identical-prompt loops exist within same trace within 10s
    loop_pairs = (
        rag_sonnet.sort_values(["trace_id", "agent_step_index"])
        .groupby(["trace_id", "prompt_hash"])
        .filter(lambda g: len(g) >= 2)
    )
    assert len(loop_pairs) >= 100

    # AI: doc-summarizer short extraction + async traffic, and shadow Llama with 0 gateway rows
    doc_ext = gw_df.loc[
        (gw_df["tag_app"] == "doc-summarizer")
        & (gw_df["model_id"] == SONNET_ID)
        & (gw_df["task_class"] == "extraction")
    ]
    assert len(doc_ext) >= 1000
    assert (doc_ext["output_tokens"] <= 150).all()
    doc_sonnet = gw_df.loc[
        (gw_df["tag_app"] == "doc-summarizer") & (gw_df["model_id"] == SONNET_ID)
    ]
    async_share = (
        doc_sonnet.loc[doc_sonnet["traffic_class"] == "async", "cost_usd"].sum()
        / doc_sonnet["cost_usd"].sum()
    )
    assert async_share >= 0.15

    assert (gw_df["model_id"] == LLAMA_ID).sum() == 0
    assert (gw_df["model_id"] == HAIKU_ID).sum() > 0
    assert (gw_df["model_id"] == TITAN_ID).sum() > 0

    # Salted hashes are 16 hex chars and change with salt
    assert gw_df["prompt_hash"].str.fullmatch(r"[0-9a-f]{16}").all()
    dir_alt = tmp_path / "alt_salt"
    generate_dataset(data_dir=dir_alt, seed=42, salt="different-salt")
    gw_alt = pd.read_parquet(dir_alt / "ai_gateway" / "gateway_requests.parquet")
    assert gw_alt["prompt_hash"].iloc[0] != gw_df["prompt_hash"].iloc[0]
