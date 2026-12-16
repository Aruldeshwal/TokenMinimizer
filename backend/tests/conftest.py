"""Shared pytest configuration and schema-exact Parquet/CSV fixture builders."""

from __future__ import annotations

import shutil
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def pytest_addoption(parser) -> None:
    """Register --update-golden option for golden snapshot regeneration."""
    parser.addoption(
        "--update-golden",
        action="store_true",
        default=False,
        help="Regenerate golden reference_run.json and sensitivity.json snapshots.",
    )


from backend.scripts.generate_mock_data import _build_reference_tables  # noqa: E402

CUR_SCHEMA = pa.schema(
    [
        ("bill_payer_account_id", pa.string()),
        ("line_item_usage_account_id", pa.string()),
        ("line_item_line_item_type", pa.string()),
        ("line_item_usage_start_date", pa.timestamp("us", tz="UTC")),
        ("line_item_usage_end_date", pa.timestamp("us", tz="UTC")),
        ("line_item_product_code", pa.string()),
        ("line_item_usage_type", pa.string()),
        ("line_item_operation", pa.string()),
        ("line_item_resource_id", pa.string()),
        ("line_item_usage_amount", pa.float64()),
        ("pricing_unit", pa.string()),
        ("line_item_unblended_cost", pa.float64()),
        ("line_item_currency_code", pa.string()),
        ("savings_plan_savings_plan_effective_cost", pa.float64()),
        ("savings_plan_savings_plan_arn", pa.string()),
        ("savings_plan_total_commitment_to_date", pa.float64()),
        ("savings_plan_used_commitment", pa.float64()),
        ("pricing_term", pa.string()),
        ("product_instance_type", pa.string()),
        ("product_region", pa.string()),
        ("product_operating_system", pa.string()),
        ("resource_tags_user_app", pa.string()),
        ("resource_tags_user_env", pa.string()),
        ("resource_tags_user_team", pa.string()),
        ("resource_tags_user_cost_center", pa.string()),
        ("resource_tags_user_arch_compatible", pa.string()),
    ]
)

TELEMETRY_SCHEMA = pa.schema(
    [
        ("timestamp_utc", pa.timestamp("us", tz="UTC")),
        ("resource_id", pa.string()),
        ("service_name", pa.string()),
        ("env", pa.string()),
        ("metric", pa.string()),
        ("value", pa.float64()),
        ("unit", pa.string()),
    ]
)

GATEWAY_SCHEMA = pa.schema(
    [
        ("request_id", pa.string()),
        ("trace_id", pa.string()),
        ("session_id", pa.string()),
        ("timestamp_utc", pa.timestamp("us", tz="UTC")),
        ("tag_app", pa.string()),
        ("tag_env", pa.string()),
        ("team", pa.string()),
        ("provider", pa.string()),
        ("model_id", pa.string()),
        ("input_tokens", pa.int64()),
        ("prefix_tokens", pa.int64()),
        ("context_tokens", pa.int64()),
        ("output_tokens", pa.int64()),
        ("cache_read_tokens", pa.int64()),
        ("cache_write_tokens", pa.int64()),
        ("prompt_hash", pa.string()),
        ("prompt_prefix_hash", pa.string()),
        ("latency_ms", pa.int32()),
        ("ttft_ms", pa.int32()),
        ("status_code", pa.int32()),
        ("retry_attempt", pa.int32()),
        ("agent_step_index", pa.int32()),
        ("is_stream", pa.bool_()),
        ("traffic_class", pa.string()),
        ("task_class", pa.string()),
        ("max_tokens", pa.int32()),
        ("temperature", pa.float64()),
        ("cost_usd", pa.float64()),
    ]
)


def make_cur_row(**overrides: Any) -> dict[str, Any]:
    """Return a valid default CUR row dict with optional field overrides."""
    ts = overrides.get("line_item_usage_start_date", datetime(2026, 11, 15, 12, 0, 0, tzinfo=UTC))
    row: dict[str, Any] = {
        "bill_payer_account_id": "111122223333",
        "line_item_usage_account_id": "444455556666",
        "line_item_line_item_type": "Usage",
        "line_item_usage_start_date": ts,
        "line_item_usage_end_date": ts + timedelta(hours=1),
        "line_item_product_code": "AmazonEC2",
        "line_item_usage_type": "BoxUsage:m5.xlarge",
        "line_item_operation": "RunInstances",
        "line_item_resource_id": "i-test0001",
        "line_item_usage_amount": 1.0,
        "pricing_unit": "Hrs",
        "line_item_unblended_cost": 1.0,
        "line_item_currency_code": "USD",
        "savings_plan_savings_plan_effective_cost": None,
        "savings_plan_savings_plan_arn": None,
        "savings_plan_total_commitment_to_date": None,
        "savings_plan_used_commitment": None,
        "pricing_term": "OnDemand",
        "product_instance_type": "m5.xlarge",
        "product_region": "us-east-1",
        "product_operating_system": "Linux",
        "resource_tags_user_app": "test-app",
        "resource_tags_user_env": "prod",
        "resource_tags_user_team": "platform",
        "resource_tags_user_cost_center": "cc-100",
        "resource_tags_user_arch_compatible": None,
    }
    row.update(overrides)
    return row


def make_telemetry_row(**overrides: Any) -> dict[str, Any]:
    """Return a valid default telemetry row dict with optional field overrides."""
    row: dict[str, Any] = {
        "timestamp_utc": datetime(2026, 11, 15, 12, 0, 0, tzinfo=UTC),
        "resource_id": "i-test0001",
        "service_name": "test-app",
        "env": "prod",
        "metric": "cpu_utilization_pct",
        "value": 25.0,
        "unit": "percent",
    }
    row.update(overrides)
    return row


def make_gateway_row(**overrides: Any) -> dict[str, Any]:
    """Return a valid default AI gateway row dict with optional field overrides."""
    row: dict[str, Any] = {
        "request_id": "req_0001",
        "trace_id": "tr_0001",
        "session_id": "sess_0001",
        "timestamp_utc": datetime(2026, 11, 15, 12, 0, 0, tzinfo=UTC),
        "tag_app": "test-app",
        "tag_env": "prod",
        "team": "ai-platform",
        "provider": "bedrock",
        "model_id": "anthropic.claude-3-5-sonnet-20241022-v2:0",
        "input_tokens": 1000,
        "prefix_tokens": 0,
        "context_tokens": 1000,
        "output_tokens": 100,
        "cache_read_tokens": 0,
        "cache_write_tokens": 0,
        "prompt_hash": "a" * 16,
        "prompt_prefix_hash": "b" * 16,
        "latency_ms": 500,
        "ttft_ms": 150,
        "status_code": 200,
        "retry_attempt": 1,
        "agent_step_index": 1,
        "is_stream": True,
        "traffic_class": "interactive",
        "task_class": "generation",
        "max_tokens": 512,
        "temperature": 0.2,
        "cost_usd": 0.0,
    }
    row.update(overrides)
    return row


def write_test_dataset(
    base_dir: Path,
    cur_rows: list[dict[str, Any]],
    tel_rows: list[dict[str, Any]],
    gw_rows: list[dict[str, Any]],
) -> Path:
    """Write reference CSVs and schema-exact Parquet fixtures under base_dir."""
    _build_reference_tables(base_dir / "reference")
    (base_dir / "cur").mkdir(parents=True, exist_ok=True)
    (base_dir / "telemetry").mkdir(parents=True, exist_ok=True)
    (base_dir / "ai_gateway").mkdir(parents=True, exist_ok=True)

    pq.write_table(
        pa.Table.from_pylist(cur_rows, schema=CUR_SCHEMA),
        base_dir / "cur" / "cur_export.parquet",
    )
    pq.write_table(
        pa.Table.from_pylist(tel_rows, schema=TELEMETRY_SCHEMA),
        base_dir / "telemetry" / "telemetry_hourly.parquet",
    )
    pq.write_table(
        pa.Table.from_pylist(gw_rows, schema=GATEWAY_SCHEMA),
        base_dir / "ai_gateway" / "gateway_requests.parquet",
    )
    return base_dir


def copy_reference_dataset(dst_dir: Path) -> Path:
    """Copy the pre-generated reference dataset or generate it if absent."""
    src_data = REPO_ROOT / "data"
    if (src_data / "cur" / "cur_export.parquet").is_file():
        shutil.copytree(src_data, dst_dir, dirs_exist_ok=True)
        return dst_dir
    from backend.scripts.generate_mock_data import generate_dataset

    generate_dataset(data_dir=dst_dir, seed=42, salt="dev-salt-change-me")
    return dst_dir
