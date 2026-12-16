"""Deterministic 30-day FinOps and AI gateway dataset generator."""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.config.settings import settings  # noqa: E402

WINDOW_START = datetime(2026, 11, 1, 0, 0, 0, tzinfo=UTC)
WINDOW_DAYS = 30
HOURS_IN_WINDOW = WINDOW_DAYS * 24  # 720
NY_TZ = ZoneInfo("America/New_York")

ACCOUNT_PAYER = "111122223333"
ACCOUNT_USAGE = "444455556666"
REGION = "us-east-1"

SONNET_ID = "anthropic.claude-3-5-sonnet-20241022-v2:0"
HAIKU_ID = "anthropic.claude-3-5-haiku-20241022-v1:0"
TITAN_ID = "amazon.titan-embed-text-v2:0"
LLAMA_ID = "meta.llama3-1-70b-instruct-v1:0"


def _salted_hash(salt: str, normalized_text: str) -> str:
    """Return 16-hex salted SHA-256 hash of normalized text."""
    digest = hashlib.sha256(f"{salt}\x1f{normalized_text}".encode()).hexdigest()
    return digest[:16]


def _atomic_write_csv(df: pd.DataFrame, path: Path) -> None:
    """Atomically write a DataFrame to CSV with deterministic LF line endings."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".csv.tmp")
    df.to_csv(tmp_path, index=False, lineterminator="\n")
    os.replace(tmp_path, path)


def _atomic_write_parquet(table: pa.Table, path: Path) -> None:
    """Atomically write a PyArrow table to zstd Parquet."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".parquet.tmp")
    pq.write_table(table, tmp_path, compression="zstd", use_dictionary=True, write_statistics=True)
    os.replace(tmp_path, path)


def _is_active_ny_hour(ts_utc: datetime) -> bool:
    """Return True if ts_utc falls inside Mon-Fri 08:00-20:00 America/New_York."""
    local = ts_utc.astimezone(NY_TZ)
    return local.weekday() < 5 and 8 <= local.hour < 20


def _build_reference_tables(ref_dir: Path) -> dict[str, pd.DataFrame]:
    """Create and write the four reference price-book CSV files."""
    model_rows: list[dict[str, Any]] = [
        {
            "model_id": SONNET_ID,
            "display_name": "Claude 3.5 Sonnet v2",
            "family": "claude-3-5",
            "tier": "premium",
            "input_usd_per_1k": 0.003,
            "output_usd_per_1k": 0.015,
            "cache_read_usd_per_1k": 0.0003,
            "cache_write_usd_per_1k": 0.00375,
            "supports_prompt_cache": True,
            "supports_batch": True,
            "context_window_tokens": 200000,
            "provisioned_mu_usd_month": 5360.0,
            "mu_tokens_per_min": 60000,
        },
        {
            "model_id": HAIKU_ID,
            "display_name": "Claude 3.5 Haiku",
            "family": "claude-3-5",
            "tier": "balanced",
            "input_usd_per_1k": 0.0008,
            "output_usd_per_1k": 0.004,
            "cache_read_usd_per_1k": 0.00008,
            "cache_write_usd_per_1k": 0.001,
            "supports_prompt_cache": True,
            "supports_batch": True,
            "context_window_tokens": 200000,
            "provisioned_mu_usd_month": 2800.0,
            "mu_tokens_per_min": 60000,
        },
        {
            "model_id": LLAMA_ID,
            "display_name": "Llama 3.1 70B Instruct",
            "family": "llama-3-1",
            "tier": "balanced",
            "input_usd_per_1k": 0.00072,
            "output_usd_per_1k": 0.00072,
            "cache_read_usd_per_1k": 0.0,
            "cache_write_usd_per_1k": 0.0,
            "supports_prompt_cache": False,
            "supports_batch": False,
            "context_window_tokens": 128000,
            "provisioned_mu_usd_month": None,
            "mu_tokens_per_min": None,
        },
        {
            "model_id": TITAN_ID,
            "display_name": "Titan Text Embeddings v2",
            "family": "titan",
            "tier": "economy",
            "input_usd_per_1k": 0.00002,
            "output_usd_per_1k": 0.0,
            "cache_read_usd_per_1k": 0.0,
            "cache_write_usd_per_1k": 0.0,
            "supports_prompt_cache": False,
            "supports_batch": False,
            "context_window_tokens": 8192,
            "provisioned_mu_usd_month": None,
            "mu_tokens_per_min": None,
        },
        {
            "model_id": "anthropic.claude-3-opus-20240229-v1:0",
            "display_name": "Claude 3 Opus",
            "family": "claude-3",
            "tier": "premium",
            "input_usd_per_1k": 0.015,
            "output_usd_per_1k": 0.075,
            "cache_read_usd_per_1k": 0.0015,
            "cache_write_usd_per_1k": 0.01875,
            "supports_prompt_cache": True,
            "supports_batch": False,
            "context_window_tokens": 200000,
            "provisioned_mu_usd_month": 12000.0,
            "mu_tokens_per_min": 15000,
        },
        {
            "model_id": "anthropic.claude-3-sonnet-20240229-v1:0",
            "display_name": "Claude 3 Sonnet",
            "family": "claude-3",
            "tier": "balanced",
            "input_usd_per_1k": 0.003,
            "output_usd_per_1k": 0.015,
            "cache_read_usd_per_1k": 0.0,
            "cache_write_usd_per_1k": 0.0,
            "supports_prompt_cache": False,
            "supports_batch": True,
            "context_window_tokens": 200000,
            "provisioned_mu_usd_month": 4200.0,
            "mu_tokens_per_min": 40000,
        },
        {
            "model_id": "anthropic.claude-3-haiku-20240307-v1:0",
            "display_name": "Claude 3 Haiku",
            "family": "claude-3",
            "tier": "economy",
            "input_usd_per_1k": 0.00025,
            "output_usd_per_1k": 0.00125,
            "cache_read_usd_per_1k": 0.000025,
            "cache_write_usd_per_1k": 0.0003125,
            "supports_prompt_cache": True,
            "supports_batch": True,
            "context_window_tokens": 200000,
            "provisioned_mu_usd_month": 1200.0,
            "mu_tokens_per_min": 80000,
        },
        {
            "model_id": "meta.llama3-1-8b-instruct-v1:0",
            "display_name": "Llama 3.1 8B Instruct",
            "family": "llama-3-1",
            "tier": "economy",
            "input_usd_per_1k": 0.00022,
            "output_usd_per_1k": 0.00022,
            "cache_read_usd_per_1k": 0.0,
            "cache_write_usd_per_1k": 0.0,
            "supports_prompt_cache": False,
            "supports_batch": False,
            "context_window_tokens": 128000,
            "provisioned_mu_usd_month": None,
            "mu_tokens_per_min": None,
        },
        {
            "model_id": "meta.llama3-1-405b-instruct-v1:0",
            "display_name": "Llama 3.1 405B Instruct",
            "family": "llama-3-1",
            "tier": "premium",
            "input_usd_per_1k": 0.0024,
            "output_usd_per_1k": 0.0024,
            "cache_read_usd_per_1k": 0.0,
            "cache_write_usd_per_1k": 0.0,
            "supports_prompt_cache": False,
            "supports_batch": False,
            "context_window_tokens": 128000,
            "provisioned_mu_usd_month": None,
            "mu_tokens_per_min": None,
        },
        {
            "model_id": "amazon.nova-pro-v1:0",
            "display_name": "Amazon Nova Pro",
            "family": "nova",
            "tier": "balanced",
            "input_usd_per_1k": 0.0008,
            "output_usd_per_1k": 0.0032,
            "cache_read_usd_per_1k": 0.0002,
            "cache_write_usd_per_1k": 0.0008,
            "supports_prompt_cache": True,
            "supports_batch": True,
            "context_window_tokens": 300000,
            "provisioned_mu_usd_month": 3500.0,
            "mu_tokens_per_min": 50000,
        },
        {
            "model_id": "amazon.nova-lite-v1:0",
            "display_name": "Amazon Nova Lite",
            "family": "nova",
            "tier": "economy",
            "input_usd_per_1k": 0.00006,
            "output_usd_per_1k": 0.00024,
            "cache_read_usd_per_1k": 0.000015,
            "cache_write_usd_per_1k": 0.00006,
            "supports_prompt_cache": True,
            "supports_batch": True,
            "context_window_tokens": 300000,
            "provisioned_mu_usd_month": 1500.0,
            "mu_tokens_per_min": 80000,
        },
    ]
    model_df = pd.DataFrame(model_rows)

    def _inst(
        itype: str,
        family: str,
        arch: str,
        vcpu: int,
        mem: float,
        price: float,
        grav: str | None,
    ) -> dict[str, Any]:
        return {
            "instance_type": itype,
            "family": family,
            "arch": arch,
            "vcpu": vcpu,
            "memory_gib": mem,
            "on_demand_hourly_usd": price,
            "graviton_equivalent": grav,
            "sp_1yr_no_upfront_rate": round(price * 0.72, 6),
        }

    instance_rows = [
        _inst("m5.large", "m5", "x86_64", 2, 8.0, 0.096, "m6g.large"),
        _inst("m5.xlarge", "m5", "x86_64", 4, 16.0, 0.192, "m6g.xlarge"),
        _inst("m5.2xlarge", "m5", "x86_64", 8, 32.0, 0.384, "m6g.2xlarge"),
        _inst("m5.4xlarge", "m5", "x86_64", 16, 64.0, 0.768, "m6g.4xlarge"),
        _inst("m5.8xlarge", "m5", "x86_64", 32, 128.0, 1.536, "m6g.8xlarge"),
        _inst("m5.12xlarge", "m5", "x86_64", 48, 192.0, 2.304, "m6g.12xlarge"),
        _inst("m5.16xlarge", "m5", "x86_64", 64, 256.0, 3.072, "m6g.16xlarge"),
        _inst("m5.24xlarge", "m5", "x86_64", 96, 384.0, 4.608, "m6g.24xlarge"),
        _inst("m6g.large", "m6g", "arm64", 2, 8.0, 0.077, None),
        _inst("m6g.xlarge", "m6g", "arm64", 4, 16.0, 0.154, None),
        _inst("m6g.2xlarge", "m6g", "arm64", 8, 32.0, 0.308, None),
        _inst("m6g.4xlarge", "m6g", "arm64", 16, 64.0, 0.6144, None),
        _inst("m6g.8xlarge", "m6g", "arm64", 32, 128.0, 1.2288, None),
        _inst("m6g.12xlarge", "m6g", "arm64", 48, 192.0, 1.8432, None),
        _inst("m6g.16xlarge", "m6g", "arm64", 64, 256.0, 2.4576, None),
        _inst("m6g.24xlarge", "m6g", "arm64", 96, 384.0, 3.6864, None),
        _inst("c5.xlarge", "c5", "x86_64", 4, 8.0, 0.17, "c6g.xlarge"),
        _inst("c5.2xlarge", "c5", "x86_64", 8, 16.0, 0.34, "c6g.2xlarge"),
        _inst("c5.4xlarge", "c5", "x86_64", 16, 32.0, 0.68, "c6g.4xlarge"),
        _inst("c5.9xlarge", "c5", "x86_64", 36, 72.0, 1.53, "c6g.8xlarge"),
        _inst("c5.12xlarge", "c5", "x86_64", 48, 96.0, 2.04, "c6g.12xlarge"),
        _inst("c5.18xlarge", "c5", "x86_64", 72, 144.0, 3.06, "c6g.16xlarge"),
        _inst("c6g.large", "c6g", "arm64", 2, 4.0, 0.068, None),
        _inst("c6g.xlarge", "c6g", "arm64", 4, 8.0, 0.136, None),
        _inst("c6g.2xlarge", "c6g", "arm64", 8, 16.0, 0.272, None),
        _inst("c6g.4xlarge", "c6g", "arm64", 16, 32.0, 0.544, None),
        _inst("c6g.8xlarge", "c6g", "arm64", 32, 64.0, 1.088, None),
        _inst("c6g.12xlarge", "c6g", "arm64", 48, 96.0, 1.632, None),
        _inst("c6g.16xlarge", "c6g", "arm64", 64, 128.0, 2.176, None),
        _inst("r5.large", "r5", "x86_64", 2, 16.0, 0.126, "r6g.large"),
        _inst("r5.xlarge", "r5", "x86_64", 4, 32.0, 0.252, "r6g.xlarge"),
        _inst("r5.2xlarge", "r5", "x86_64", 8, 64.0, 0.504, "r6g.2xlarge"),
        _inst("r5.4xlarge", "r5", "x86_64", 16, 128.0, 1.008, "r6g.4xlarge"),
        _inst("r5.8xlarge", "r5", "x86_64", 32, 256.0, 2.016, "r6g.8xlarge"),
        _inst("r5.12xlarge", "r5", "x86_64", 48, 384.0, 3.024, "r6g.12xlarge"),
        _inst("r5.16xlarge", "r5", "x86_64", 64, 512.0, 4.032, "r6g.16xlarge"),
        _inst("r6g.large", "r6g", "arm64", 2, 16.0, 0.1008, None),
        _inst("r6g.xlarge", "r6g", "arm64", 4, 32.0, 0.2016, None),
        _inst("r6g.2xlarge", "r6g", "arm64", 8, 64.0, 0.4032, None),
        _inst("r6g.4xlarge", "r6g", "arm64", 16, 128.0, 0.8064, None),
        _inst("r6g.8xlarge", "r6g", "arm64", 32, 256.0, 1.6128, None),
        _inst("db.r6g.large", "db.r6g", "arm64", 2, 16.0, 0.26, None),
        _inst("db.r6g.xlarge", "db.r6g", "arm64", 4, 32.0, 0.52, None),
        _inst("db.r6g.2xlarge", "db.r6g", "arm64", 8, 64.0, 1.04, None),
        _inst("db.r6g.4xlarge", "db.r6g", "arm64", 16, 128.0, 2.08, None),
    ]
    instance_df = pd.DataFrame(instance_rows)

    routing_rows = [
        {
            "source_model_id": SONNET_ID,
            "target_model_id": HAIKU_ID,
            "task_classes": "classification,extraction,routing,faq",
            "quality_risk": "low",
            "notes": "Short structured outputs achieve quality parity at 73% lower unit cost",
        },
        {
            "source_model_id": SONNET_ID,
            "target_model_id": "amazon.nova-lite-v1:0",
            "task_classes": "classification,routing",
            "quality_risk": "medium",
            "notes": "High-volume routing/classification candidate",
        },
        {
            "source_model_id": "anthropic.claude-3-opus-20240229-v1:0",
            "target_model_id": SONNET_ID,
            "task_classes": "summarization,generation,reasoning,extraction",
            "quality_risk": "low",
            "notes": "Claude 3.5 Sonnet matches or exceeds Opus on most workloads",
        },
        {
            "source_model_id": "anthropic.claude-3-opus-20240229-v1:0",
            "target_model_id": HAIKU_ID,
            "task_classes": "classification,extraction,routing,faq",
            "quality_risk": "low",
            "notes": "Simple tasks do not require frontier reasoning",
        },
        {
            "source_model_id": "anthropic.claude-3-sonnet-20240229-v1:0",
            "target_model_id": HAIKU_ID,
            "task_classes": "classification,extraction,routing,faq",
            "quality_risk": "low",
            "notes": "Lower latency and cost for structured tasks",
        },
        {
            "source_model_id": "anthropic.claude-3-sonnet-20240229-v1:0",
            "target_model_id": "anthropic.claude-3-haiku-20240307-v1:0",
            "task_classes": "classification,routing",
            "quality_risk": "low",
            "notes": "Economy tier for deterministic classifiers",
        },
        {
            "source_model_id": HAIKU_ID,
            "target_model_id": "amazon.nova-lite-v1:0",
            "task_classes": "classification,routing",
            "quality_risk": "medium",
            "notes": "Ultra-low-cost routing alternative",
        },
        {
            "source_model_id": "meta.llama3-1-405b-instruct-v1:0",
            "target_model_id": LLAMA_ID,
            "task_classes": "summarization,extraction,classification,faq",
            "quality_risk": "low",
            "notes": "70B suffices for standard extraction and FAQ",
        },
        {
            "source_model_id": LLAMA_ID,
            "target_model_id": "meta.llama3-1-8b-instruct-v1:0",
            "task_classes": "classification,routing",
            "quality_risk": "medium",
            "notes": "8B candidate for simple classification",
        },
        {
            "source_model_id": "amazon.nova-pro-v1:0",
            "target_model_id": "amazon.nova-lite-v1:0",
            "task_classes": "classification,extraction,routing,faq",
            "quality_risk": "low",
            "notes": "Lite handles short structured prompts at 13x lower price",
        },
        {
            "source_model_id": SONNET_ID,
            "target_model_id": "anthropic.claude-3-haiku-20240307-v1:0",
            "task_classes": "classification,routing",
            "quality_risk": "medium",
            "notes": "Legacy Haiku for trivial routing checks",
        },
        {
            "source_model_id": "anthropic.claude-3-opus-20240229-v1:0",
            "target_model_id": "amazon.nova-pro-v1:0",
            "task_classes": "summarization,extraction",
            "quality_risk": "medium",
            "notes": "Alternative balanced model for batch summaries",
        },
    ]
    routing_df = pd.DataFrame(routing_rows)

    commitment_rows = [
        {
            "term_id": "compute_sp_1yr_no_upfront",
            "plan_type": "ComputeSavingsPlan",
            "term_months": 12,
            "payment_option": "NoUpfront",
            "discount_rate": 0.28,
        },
        {
            "term_id": "compute_sp_1yr_partial_upfront",
            "plan_type": "ComputeSavingsPlan",
            "term_months": 12,
            "payment_option": "PartialUpfront",
            "discount_rate": 0.31,
        },
        {
            "term_id": "compute_sp_1yr_all_upfront",
            "plan_type": "ComputeSavingsPlan",
            "term_months": 12,
            "payment_option": "AllUpfront",
            "discount_rate": 0.33,
        },
        {
            "term_id": "compute_sp_3yr_no_upfront",
            "plan_type": "ComputeSavingsPlan",
            "term_months": 36,
            "payment_option": "NoUpfront",
            "discount_rate": 0.45,
        },
        {
            "term_id": "ec2_sp_1yr_no_upfront",
            "plan_type": "EC2InstanceSavingsPlan",
            "term_months": 12,
            "payment_option": "NoUpfront",
            "discount_rate": 0.36,
        },
        {
            "term_id": "ec2_sp_3yr_all_upfront",
            "plan_type": "EC2InstanceSavingsPlan",
            "term_months": 36,
            "payment_option": "AllUpfront",
            "discount_rate": 0.58,
        },
    ]
    commitment_df = pd.DataFrame(commitment_rows)

    _atomic_write_csv(model_df, ref_dir / "model_pricing.csv")
    _atomic_write_csv(instance_df, ref_dir / "instance_pricing.csv")
    _atomic_write_csv(routing_df, ref_dir / "routing_matrix.csv")
    _atomic_write_csv(commitment_df, ref_dir / "commitment_terms.csv")

    return {
        "model_pricing": pd.read_csv(ref_dir / "model_pricing.csv"),
        "instance_pricing": pd.read_csv(ref_dir / "instance_pricing.csv"),
        "routing_matrix": pd.read_csv(ref_dir / "routing_matrix.csv"),
        "commitment_terms": pd.read_csv(ref_dir / "commitment_terms.csv"),
    }


def _distribute_total(total: float, weights: np.ndarray, decimals: int = 8) -> np.ndarray:
    """Split a positive total across weights so the sum matches exactly."""
    raw = total * (weights / weights.sum())
    rounded = np.round(raw, decimals)
    diff = round(total - float(rounded.sum()), decimals)
    rounded[-1] = round(float(rounded[-1]) + diff, decimals)
    return rounded


def _generate_cur_and_telemetry(
    instance_df: pd.DataFrame,
    model_df: pd.DataFrame,
    rng: np.random.Generator,
) -> tuple[pa.Table, pa.Table]:
    """Generate CUR 2.0 export (~14,400 rows) and hourly telemetry (~29,520 rows)."""
    inst_prices = instance_df.set_index("instance_type")["on_demand_hourly_usd"].to_dict()
    hours = [WINDOW_START + timedelta(hours=h) for h in range(HOURS_IN_WINDOW)]
    active_mask = np.array([_is_active_ny_hour(ts) for ts in hours], dtype=bool)
    offwindow_mask = ~active_mask

    # Hourly weights for eligible compute so p10(hourly_eligible) = 35.7082 -> R4 = $1,240.00
    # 72 lowest hours (10th percentile) have ~35.708/hr; active/peak hours have ~55/hr.
    # Base flat compute across other compute/DB nodes: $20,938.98 / 720 = $29.0819/hr.
    # Give i-0a1c2b3d4e5f60002 ($5,560) and i-0d222222222222001 ($9,901.02)
    # lower off-peak weights so total eligible hourly spend has p10 = 35.70817/hr.
    flat_eligible_sum = 3240.00 + 3800.00 + 4200.00 + 4200.00 + 2100.00 + 2699.98 + 499.00 + 1200.00
    flat_hourly = flat_eligible_sum / HOURS_IN_WINDOW  # 20,938.98 / 720 = 29.081917

    # Variable eligible nodes sum to 5560.00 + 9901.02 = 15,461.02 (average 21.47364/hr).
    # For p10(total) = 35.70817, variable nodes need p10 = 35.70817 - 29.081917 = 6.62625/hr.
    # Put 10% (72) hours at low multiplier 6.62625, and 90% (648) hours at high multiplier.
    low_var_hr = 35.70817 - flat_hourly
    high_var_hr = (15461.02 - 72 * low_var_hr) / 648.0
    var_profile = np.full(HOURS_IN_WINDOW, high_var_hr, dtype=float)
    # Place the 72 low-traffic hours in early Sunday/Monday UTC mornings (hours 0..71 mod 168 < 18)
    low_indices = [i for i in range(HOURS_IN_WINDOW) if (i % 168) < 18][:72]
    var_profile[low_indices] = low_var_hr
    # Check exact quantile_cont(..., 0.10): 72nd sorted value out of 720:
    # index = 0.10 * (720 - 1) = 71.9 -> interp between sorted[71] and sorted[72].
    # Make index 71 and 72 both equal to low_var_hr by having 73 low hours and scaling high!
    low_indices = [i for i in range(HOURS_IN_WINDOW) if (i % 168) < 19][:73]
    high_var_hr = (15461.02 - 73 * low_var_hr) / (HOURS_IN_WINDOW - 73)
    var_profile = np.full(HOURS_IN_WINDOW, high_var_hr, dtype=float)
    var_profile[low_indices] = low_var_hr

    # Infra resources: 16 hourly items (13 compute/DB + 3 storage)
    infra_specs: list[dict[str, Any]] = [
        {
            "resource_id": "i-0a1c2b3d4e5f60001",
            "product_code": "AmazonEC2",
            "usage_type": "BoxUsage:m5.24xlarge",
            "operation": "RunInstances",
            "line_item_type": "Usage",
            "pricing_term": "OnDemand",
            "instance_type": "m5.24xlarge",
            "os": "Linux",
            "unit": "Hrs",
            "app": "checkout-api",
            "env": "prod",
            "team": "core-platform",
            "cc": "cc-101",
            "arch_compat": None,
            "monthly_cost": 3240.00,
            "weights": np.ones(HOURS_IN_WINDOW),
        },
        {
            "resource_id": "i-0b2d3c4e5f60718293",
            "product_code": "AmazonEC2",
            "usage_type": "BoxUsage:m5.24xlarge",
            "operation": "RunInstances",
            "line_item_type": "Usage",
            "pricing_term": "OnDemand",
            "instance_type": "m5.24xlarge",
            "os": "Linux",
            "unit": "Hrs",
            "app": "checkout-api",
            "env": "prod",
            "team": "core-platform",
            "cc": "cc-101",
            "arch_compat": "true",
            "monthly_cost": 3800.00,
            "weights": np.ones(HOURS_IN_WINDOW),
        },
        {
            "resource_id": "db-checkout-prod-01",
            "product_code": "AmazonRDS",
            "usage_type": "InstanceUsage:db.r6g.4xlarge",
            "operation": "CreateDBInstance",
            "line_item_type": "Usage",
            "pricing_term": "OnDemand",
            "instance_type": "db.r6g.4xlarge",
            "os": "Linux",
            "unit": "Hrs",
            "app": "checkout-api",
            "env": "prod",
            "team": "data-eng",
            "cc": "cc-101",
            "arch_compat": None,
            "monthly_cost": 4200.00,
            "weights": np.ones(HOURS_IN_WINDOW),
        },
        {
            "resource_id": "i-0a1c2b3d4e5f60002",
            "product_code": "AmazonEC2",
            "usage_type": "BoxUsage:m5.4xlarge",
            "operation": "RunInstances",
            "line_item_type": "Usage",
            "pricing_term": "OnDemand",
            "instance_type": "m5.4xlarge",
            "os": "Linux",
            "unit": "Hrs",
            "app": "checkout-api",
            "env": "prod",
            "team": "core-platform",
            "cc": "cc-101",
            "arch_compat": None,
            "monthly_cost": 5560.00,
            "weights": var_profile,
        },
        {
            "resource_id": "vol-checkout-01",
            "product_code": "AmazonEBS",
            "usage_type": "EBS:VolumeUsage.gp3",
            "operation": "CreateVolume",
            "line_item_type": "Usage",
            "pricing_term": "OnDemand",
            "instance_type": None,
            "os": None,
            "unit": "GB-Mo",
            "app": "checkout-api",
            "env": "prod",
            "team": "core-platform",
            "cc": "cc-101",
            "arch_compat": None,
            "monthly_cost": 1600.00,
            "weights": np.ones(HOURS_IN_WINDOW),
        },
        {
            "resource_id": "i-0f111111111111001",
            "product_code": "AmazonEC2",
            "usage_type": "BoxUsage:m6g.8xlarge",
            "operation": "RunInstances",
            "line_item_type": "SavingsPlanCoveredUsage",
            "pricing_term": "SavingsPlan",
            "instance_type": "m6g.8xlarge",
            "os": "Linux",
            "unit": "Hrs",
            "app": "rag-support-bot",
            "env": "prod",
            "team": "ai-platform",
            "cc": "cc-202",
            "arch_compat": None,
            "monthly_cost": 4200.00,
            "weights": np.ones(HOURS_IN_WINDOW),
        },
        {
            "resource_id": "i-0f222222222222001",
            "product_code": "AmazonEC2",
            "usage_type": "BoxUsage:c6g.4xlarge",
            "operation": "RunInstances",
            "line_item_type": "SavingsPlanCoveredUsage",
            "pricing_term": "SavingsPlan",
            "instance_type": "c6g.4xlarge",
            "os": "Linux",
            "unit": "Hrs",
            "app": "doc-summarizer",
            "env": "prod",
            "team": "ai-platform",
            "cc": "cc-203",
            "arch_compat": None,
            "monthly_cost": 2100.00,
            "weights": np.ones(HOURS_IN_WINDOW),
        },
        {
            "resource_id": "s3-doc-bucket",
            "product_code": "AmazonS3",
            "usage_type": "TimedStorage-ByteHrs",
            "operation": "PutObject",
            "line_item_type": "Usage",
            "pricing_term": "OnDemand",
            "instance_type": None,
            "os": None,
            "unit": "GB-Mo",
            "app": "doc-summarizer",
            "env": "prod",
            "team": "ai-platform",
            "cc": "cc-203",
            "arch_compat": None,
            "monthly_cost": 1000.00,
            "weights": np.ones(HOURS_IN_WINDOW),
        },
        {
            "resource_id": "i-0c3d4e5f60718293a",
            "product_code": "AmazonEC2",
            "usage_type": "BoxUsage:r5.8xlarge",
            "operation": "RunInstances",
            "line_item_type": "Usage",
            "pricing_term": "OnDemand",
            "instance_type": "r5.8xlarge",
            "os": "Linux",
            "unit": "Hrs",
            "app": "nightly-etl",
            "env": "staging",
            "team": "data-eng",
            "cc": "cc-301",
            "arch_compat": None,
            "monthly_cost": 2699.98,
            "weights": np.ones(HOURS_IN_WINDOW),
        },
        *[
            {
                "resource_id": f"i-0d11111111111100{idx}",
                "product_code": "AmazonEC2",
                "usage_type": "BoxUsage:c5.xlarge",
                "operation": "RunInstances",
                "line_item_type": "Usage",
                "pricing_term": "OnDemand",
                "instance_type": "c5.xlarge",
                "os": "Linux",
                "unit": "Hrs",
                "app": "nightly-etl",
                "env": "staging",
                "team": "data-eng",
                "cc": "cc-301",
                "arch_compat": None,
                "monthly_cost": 124.75,
                "weights": np.ones(HOURS_IN_WINDOW),
            }
            for idx in range(1, 5)
        ],
        {
            "resource_id": "i-0d222222222222001",
            "product_code": "AmazonEC2",
            "usage_type": "BoxUsage:m5.8xlarge",
            "operation": "RunInstances",
            "line_item_type": "SavingsPlanCoveredUsage",
            "pricing_term": "SavingsPlan",
            "instance_type": "m5.8xlarge",
            "os": "Linux",
            "unit": "Hrs",
            "app": "nightly-etl",
            "env": "staging",
            "team": "data-eng",
            "cc": "cc-301",
            "arch_compat": None,
            "monthly_cost": 9901.02,
            "weights": var_profile,
        },
        {
            "resource_id": "s3-etl-lake",
            "product_code": "AmazonS3",
            "usage_type": "TimedStorage-ByteHrs",
            "operation": "PutObject",
            "line_item_type": "Usage",
            "pricing_term": "OnDemand",
            "instance_type": None,
            "os": None,
            "unit": "GB-Mo",
            "app": "nightly-etl",
            "env": "staging",
            "team": "data-eng",
            "cc": "cc-301",
            "arch_compat": None,
            "monthly_cost": 1000.00,
            "weights": np.ones(HOURS_IN_WINDOW),
        },
        {
            "resource_id": "i-0e999999999999001",
            "product_code": "AmazonEC2",
            "usage_type": "BoxUsage:m5.xlarge",
            "operation": "RunInstances",
            "line_item_type": "Usage",
            "pricing_term": "OnDemand",
            "instance_type": "m5.xlarge",
            "os": "Linux",
            "unit": "Hrs",
            "app": None,
            "env": None,
            "team": None,
            "cc": None,
            "arch_compat": None,
            "monthly_cost": 1200.00,
            "weights": np.ones(HOURS_IN_WINDOW),
        },
    ]

    cur_cols: dict[str, list[Any]] = {
        "bill_payer_account_id": [],
        "line_item_usage_account_id": [],
        "line_item_line_item_type": [],
        "line_item_usage_start_date": [],
        "line_item_usage_end_date": [],
        "line_item_product_code": [],
        "line_item_usage_type": [],
        "line_item_operation": [],
        "line_item_resource_id": [],
        "line_item_usage_amount": [],
        "pricing_unit": [],
        "line_item_unblended_cost": [],
        "line_item_currency_code": [],
        "savings_plan_savings_plan_effective_cost": [],
        "savings_plan_savings_plan_arn": [],
        "savings_plan_total_commitment_to_date": [],
        "savings_plan_used_commitment": [],
        "pricing_term": [],
        "product_instance_type": [],
        "product_region": [],
        "product_operating_system": [],
        "resource_tags_user_app": [],
        "resource_tags_user_env": [],
        "resource_tags_user_team": [],
        "resource_tags_user_cost_center": [],
        "resource_tags_user_arch_compatible": [],
    }

    sp_arn = "arn:aws:savingsplans::444455556666:savingsplan/sp-0123456789abcdef0"
    for spec in infra_specs:
        hourly_costs = _distribute_total(spec["monthly_cost"], spec["weights"], decimals=8)
        is_sp = spec["line_item_type"] == "SavingsPlanCoveredUsage"
        itype = spec["instance_type"]
        od_rate = inst_prices.get(itype, 1.0) if itype else 0.1
        for h_idx, ts in enumerate(hours):
            eff_cost = float(hourly_costs[h_idx])
            unblended = round(eff_cost / 0.72, 8) if is_sp else eff_cost
            usage_amt = 1.0 if spec["unit"] == "Hrs" else round(eff_cost / od_rate, 6)
            cur_cols["bill_payer_account_id"].append(ACCOUNT_PAYER)
            cur_cols["line_item_usage_account_id"].append(ACCOUNT_USAGE)
            cur_cols["line_item_line_item_type"].append(spec["line_item_type"])
            cur_cols["line_item_usage_start_date"].append(ts)
            cur_cols["line_item_usage_end_date"].append(ts + timedelta(hours=1))
            cur_cols["line_item_product_code"].append(spec["product_code"])
            cur_cols["line_item_usage_type"].append(spec["usage_type"])
            cur_cols["line_item_operation"].append(spec["operation"])
            cur_cols["line_item_resource_id"].append(spec["resource_id"])
            cur_cols["line_item_usage_amount"].append(usage_amt)
            cur_cols["pricing_unit"].append(spec["unit"])
            cur_cols["line_item_unblended_cost"].append(unblended)
            cur_cols["line_item_currency_code"].append("USD")
            cur_cols["savings_plan_savings_plan_effective_cost"].append(eff_cost if is_sp else None)
            cur_cols["savings_plan_savings_plan_arn"].append(sp_arn if is_sp else None)
            cur_cols["savings_plan_total_commitment_to_date"].append(16200.0 if is_sp else None)
            cur_cols["savings_plan_used_commitment"].append(15876.0 if is_sp else None)
            cur_cols["pricing_term"].append(spec["pricing_term"])
            cur_cols["product_instance_type"].append(itype)
            cur_cols["product_region"].append(REGION)
            cur_cols["product_operating_system"].append(spec["os"])
            cur_cols["resource_tags_user_app"].append(spec["app"])
            cur_cols["resource_tags_user_env"].append(spec["env"])
            cur_cols["resource_tags_user_team"].append(spec["team"])
            cur_cols["resource_tags_user_cost_center"].append(spec["cc"])
            cur_cols["resource_tags_user_arch_compatible"].append(spec["arch_compat"])

    # Bedrock CUR rows (4 models x 720 hours = 2,880 rows -> 14,400 CUR rows total)
    model_prices = model_df.set_index("model_id")["input_usd_per_1k"].to_dict()
    bedrock_specs: list[tuple[str, str, float, str | None, str | None, str | None]] = [
        (SONNET_ID, f"USE1-InputTokens-{SONNET_ID}", 15400.00, "rag-support-bot", "prod", "cc-202"),
        (HAIKU_ID, f"USE1-InputTokens-{HAIKU_ID}", 2900.00, "doc-summarizer", "prod", "cc-203"),
        (TITAN_ID, f"USE1-InputTokens-{TITAN_ID}", 3680.00, "rag-support-bot", "prod", "cc-202"),
        (LLAMA_ID, f"USE1-InputTokens-{LLAMA_ID}", 1220.00, None, None, None),
    ]
    for model_id, usage_type, total_cost, app, env, cc in bedrock_specs:
        hourly_costs = _distribute_total(total_cost, np.ones(HOURS_IN_WINDOW), decimals=8)
        unit_price = float(model_prices[model_id])
        for h_idx, ts in enumerate(hours):
            cost = float(hourly_costs[h_idx])
            cur_cols["bill_payer_account_id"].append(ACCOUNT_PAYER)
            cur_cols["line_item_usage_account_id"].append(ACCOUNT_USAGE)
            cur_cols["line_item_line_item_type"].append("Usage")
            cur_cols["line_item_usage_start_date"].append(ts)
            cur_cols["line_item_usage_end_date"].append(ts + timedelta(hours=1))
            cur_cols["line_item_product_code"].append("AmazonBedrock")
            cur_cols["line_item_usage_type"].append(usage_type)
            cur_cols["line_item_operation"].append("InvokeModel")
            cur_cols["line_item_resource_id"].append(None)
            cur_cols["line_item_usage_amount"].append(round(cost / unit_price, 6))
            cur_cols["pricing_unit"].append("1K tokens")
            cur_cols["line_item_unblended_cost"].append(cost)
            cur_cols["line_item_currency_code"].append("USD")
            cur_cols["savings_plan_savings_plan_effective_cost"].append(None)
            cur_cols["savings_plan_savings_plan_arn"].append(None)
            cur_cols["savings_plan_total_commitment_to_date"].append(None)
            cur_cols["savings_plan_used_commitment"].append(None)
            cur_cols["pricing_term"].append("OnDemand")
            cur_cols["product_instance_type"].append(None)
            cur_cols["product_region"].append(REGION)
            cur_cols["product_operating_system"].append(None)
            cur_cols["resource_tags_user_app"].append(app)
            cur_cols["resource_tags_user_env"].append(env)
            cur_cols["resource_tags_user_team"].append("ai-platform" if app else None)
            cur_cols["resource_tags_user_cost_center"].append(cc)
            cur_cols["resource_tags_user_arch_compatible"].append(None)

    cur_schema = pa.schema(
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
    cur_table = pa.table(cur_cols, schema=cur_schema)

    # Telemetry: 13 compute/DB resources -> 29,520 rows
    tel_cols: dict[str, list[Any]] = {
        "timestamp_utc": [],
        "resource_id": [],
        "service_name": [],
        "env": [],
        "metric": [],
        "value": [],
        "unit": [],
    }

    def _add_metric_series(
        rid: str,
        svc: str | None,
        env: str | None,
        metric: str,
        unit: str,
        values: np.ndarray,
    ) -> None:
        for h_idx, ts in enumerate(hours):
            tel_cols["timestamp_utc"].append(ts)
            tel_cols["resource_id"].append(rid)
            tel_cols["service_name"].append(svc)
            tel_cols["env"].append(env)
            tel_cols["metric"].append(metric)
            tel_cols["value"].append(float(values[h_idx]))
            tel_cols["unit"].append(unit)

    # Helper: exact p50 / p95 quantile profile
    def _cpu_profile(p50: float, p95: float, n: int = HOURS_IN_WINDOW) -> np.ndarray:
        vals = rng.uniform(p50 - 1.5, p50 + 1.5, size=n)
        vals = np.sort(vals)
        # Ensure median ~ p50 and 95th percentile ~ p95
        idx_50 = n // 2
        idx_95 = int(0.95 * (n - 1))
        vals[:idx_50] = np.linspace(max(1.0, p50 - 3.0), p50, idx_50)
        vals[idx_50:idx_95] = np.linspace(p50, p95, idx_95 - idx_50)
        vals[idx_95:] = np.linspace(p95, min(99.0, p95 + 2.0), n - idx_95)
        perm = rng.permutation(n)
        return np.round(vals[perm], 2)

    # 1. checkout-api API node: p50 CPU 10%, p95 CPU 14%, p95 mem 30%
    _add_metric_series(
        "i-0a1c2b3d4e5f60001",
        "checkout-api",
        "prod",
        "cpu_utilization_pct",
        "percent",
        _cpu_profile(10.0, 14.0),
    )
    _add_metric_series(
        "i-0a1c2b3d4e5f60001",
        "checkout-api",
        "prod",
        "memory_utilization_pct",
        "percent",
        _cpu_profile(24.0, 30.0),
    )
    _add_metric_series(
        "i-0a1c2b3d4e5f60001",
        "checkout-api",
        "prod",
        "request_count",
        "count",
        rng.integers(1200, 3500, size=HOURS_IN_WINDOW).astype(float),
    )

    # 2. checkout-api Graviton worker: p95 CPU 58%, p95 mem 61%
    _add_metric_series(
        "i-0b2d3c4e5f60718293",
        "checkout-api",
        "prod",
        "cpu_utilization_pct",
        "percent",
        _cpu_profile(42.0, 58.0),
    )
    _add_metric_series(
        "i-0b2d3c4e5f60718293",
        "checkout-api",
        "prod",
        "memory_utilization_pct",
        "percent",
        _cpu_profile(50.0, 61.0),
    )
    _add_metric_series(
        "i-0b2d3c4e5f60718293",
        "checkout-api",
        "prod",
        "request_count",
        "count",
        rng.integers(900, 2400, size=HOURS_IN_WINDOW).astype(float),
    )

    # 3. checkout-api RDS: p95 CPU 63%, p95 mem 66%, db_connections_avg < 80%
    _add_metric_series(
        "db-checkout-prod-01",
        "checkout-api",
        "prod",
        "cpu_utilization_pct",
        "percent",
        _cpu_profile(44.0, 63.0),
    )
    _add_metric_series(
        "db-checkout-prod-01",
        "checkout-api",
        "prod",
        "memory_utilization_pct",
        "percent",
        _cpu_profile(54.0, 66.0),
    )
    _add_metric_series(
        "db-checkout-prod-01",
        "checkout-api",
        "prod",
        "request_count",
        "count",
        rng.integers(2000, 5000, size=HOURS_IN_WINDOW).astype(float),
    )
    _add_metric_series(
        "db-checkout-prod-01",
        "checkout-api",
        "prod",
        "db_connections_avg",
        "count",
        rng.uniform(45.0, 110.0, size=HOURS_IN_WINDOW),
    )

    # 4. checkout-api spiky node: p50 CPU 30%, p95 CPU 72% (p95/p50 = 2.4 > 2.0)
    _add_metric_series(
        "i-0a1c2b3d4e5f60002",
        "checkout-api",
        "prod",
        "cpu_utilization_pct",
        "percent",
        _cpu_profile(30.0, 72.0),
    )
    _add_metric_series(
        "i-0a1c2b3d4e5f60002",
        "checkout-api",
        "prod",
        "memory_utilization_pct",
        "percent",
        _cpu_profile(45.0, 65.0),
    )
    _add_metric_series(
        "i-0a1c2b3d4e5f60002",
        "checkout-api",
        "prod",
        "request_count",
        "count",
        rng.integers(400, 3200, size=HOURS_IN_WINDOW).astype(float),
    )

    # 5-6. rag-support-bot & doc-summarizer covered nodes (p95 CPU >= 64%, no rightsizing)
    _add_metric_series(
        "i-0f111111111111001",
        "rag-support-bot",
        "prod",
        "cpu_utilization_pct",
        "percent",
        _cpu_profile(48.0, 66.0),
    )
    _add_metric_series(
        "i-0f111111111111001",
        "rag-support-bot",
        "prod",
        "memory_utilization_pct",
        "percent",
        _cpu_profile(55.0, 72.0),
    )
    _add_metric_series(
        "i-0f111111111111001",
        "rag-support-bot",
        "prod",
        "request_count",
        "count",
        rng.integers(1500, 3000, size=HOURS_IN_WINDOW).astype(float),
    )

    _add_metric_series(
        "i-0f222222222222001",
        "doc-summarizer",
        "prod",
        "cpu_utilization_pct",
        "percent",
        _cpu_profile(45.0, 64.0),
    )
    _add_metric_series(
        "i-0f222222222222001",
        "doc-summarizer",
        "prod",
        "memory_utilization_pct",
        "percent",
        _cpu_profile(52.0, 71.0),
    )
    _add_metric_series(
        "i-0f222222222222001",
        "doc-summarizer",
        "prod",
        "request_count",
        "count",
        rng.integers(600, 1400, size=HOURS_IN_WINDOW).astype(float),
    )

    # 7. nightly-etl r5.8xlarge: idle off-window (CPU ~2%, 0 reqs/errors), active (~70% CPU)
    r5_cpu = np.where(
        active_mask,
        rng.uniform(52.0, 74.0, size=HOURS_IN_WINDOW),
        rng.uniform(1.0, 3.0, size=HOURS_IN_WINDOW),
    )
    r5_mem = np.where(
        active_mask,
        rng.uniform(55.0, 74.0, size=HOURS_IN_WINDOW),
        rng.uniform(12.0, 18.0, size=HOURS_IN_WINDOW),
    )
    r5_req = np.where(active_mask, rng.integers(800, 1600, size=HOURS_IN_WINDOW).astype(float), 0.0)
    r5_err = np.where(offwindow_mask, 0.0, rng.integers(0, 3, size=HOURS_IN_WINDOW).astype(float))
    _add_metric_series(
        "i-0c3d4e5f60718293a",
        "nightly-etl",
        "staging",
        "cpu_utilization_pct",
        "percent",
        np.round(r5_cpu, 2),
    )
    _add_metric_series(
        "i-0c3d4e5f60718293a",
        "nightly-etl",
        "staging",
        "memory_utilization_pct",
        "percent",
        np.round(r5_mem, 2),
    )
    _add_metric_series(
        "i-0c3d4e5f60718293a", "nightly-etl", "staging", "request_count", "count", r5_req
    )
    _add_metric_series(
        "i-0c3d4e5f60718293a", "nightly-etl", "staging", "error_count", "count", r5_err
    )

    # 8-11. nightly-etl 4 x c5.xlarge workers: p95 CPU 22%, p95 mem 32%, steady 24/7 requests
    for idx in range(1, 5):
        rid = f"i-0d11111111111100{idx}"
        _add_metric_series(
            rid,
            "nightly-etl",
            "staging",
            "cpu_utilization_pct",
            "percent",
            _cpu_profile(16.0, 22.0),
        )
        _add_metric_series(
            rid,
            "nightly-etl",
            "staging",
            "memory_utilization_pct",
            "percent",
            _cpu_profile(24.0, 32.0),
        )
        _add_metric_series(
            rid,
            "nightly-etl",
            "staging",
            "request_count",
            "count",
            rng.integers(300, 500, size=HOURS_IN_WINDOW).astype(float),
        )

    # 12. nightly-etl covered m5.8xlarge (p95 CPU 65%, no rightsizing/schedule)
    _add_metric_series(
        "i-0d222222222222001",
        "nightly-etl",
        "staging",
        "cpu_utilization_pct",
        "percent",
        _cpu_profile(45.0, 65.0),
    )
    _add_metric_series(
        "i-0d222222222222001",
        "nightly-etl",
        "staging",
        "memory_utilization_pct",
        "percent",
        _cpu_profile(50.0, 68.0),
    )
    _add_metric_series(
        "i-0d222222222222001",
        "nightly-etl",
        "staging",
        "request_count",
        "count",
        rng.integers(900, 1800, size=HOURS_IN_WINDOW).astype(float),
    )

    # 13. untagged EC2 instance (p95 CPU 68%, no rightsizing)
    _add_metric_series(
        "i-0e999999999999001",
        None,
        None,
        "cpu_utilization_pct",
        "percent",
        _cpu_profile(48.0, 68.0),
    )
    _add_metric_series(
        "i-0e999999999999001",
        None,
        None,
        "memory_utilization_pct",
        "percent",
        _cpu_profile(55.0, 72.0),
    )
    _add_metric_series(
        "i-0e999999999999001",
        None,
        None,
        "request_count",
        "count",
        rng.integers(200, 600, size=HOURS_IN_WINDOW).astype(float),
    )

    tel_schema = pa.schema(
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
    tel_table = pa.table(tel_cols, schema=tel_schema)
    return cur_table, tel_table


def _compute_gateway_cost(
    input_tokens: int,
    output_tokens: int,
    cache_read_tokens: int,
    cache_write_tokens: int,
    price_row: pd.Series,
) -> float:
    """Compute exact per-request cost using data_schemas.md section 4.2."""
    uncached_in = input_tokens - cache_read_tokens - cache_write_tokens
    return (
        uncached_in / 1000.0 * float(price_row["input_usd_per_1k"])
        + cache_read_tokens / 1000.0 * float(price_row["cache_read_usd_per_1k"])
        + cache_write_tokens / 1000.0 * float(price_row["cache_write_usd_per_1k"])
        + output_tokens / 1000.0 * float(price_row["output_usd_per_1k"])
    )


def _generate_gateway(
    model_df: pd.DataFrame,
    salt: str,
    rng: np.random.Generator,
) -> pa.Table:
    """Generate 52,000 deterministic AI gateway rows with planted inefficiencies."""
    prices = model_df.set_index("model_id")
    sonnet_p = prices.loc[SONNET_ID]
    haiku_p = prices.loc[HAIKU_ID]
    titan_p = prices.loc[TITAN_ID]

    rows: list[dict[str, Any]] = []
    req_counter = 0
    trace_counter = 0

    rag_prefix_hash = _salted_hash(salt, "rag-support-bot:system-policy-prefix:v1")

    def _next_req_id() -> str:
        nonlocal req_counter
        req_counter += 1
        return f"req_{req_counter:07d}"

    def _next_trace_id() -> str:
        nonlocal trace_counter
        trace_counter += 1
        return f"tr_{trace_counter:07d}"

    # 1. rag-support-bot on Sonnet (28,000 rows, $11,200.00 gateway cost)
    # 1a. 24,948 repeated-prefix RAG rows (89.1% of 28,000) placed in 5,000 distinct 5-min windows
    #     across all 720 hours (steady hourly volume -> CV <= 0.30).
    #     prefix_tokens = 96410 -> cacheable_reads = 24948 - 5000 = 19948
    #     savings = 19948 * 96.410 * 0.0027 - 5000 * 96.410 * 0.00075 = 5192.64 - 361.54 = $4,831.10
    #     Exact prefix_tokens for $4,820.50 with 5,000 windows:
    #     4820.50 / (19948 * 0.0027 - 5000 * 0.00075) = 96.19913 -> 96,199 tokens.
    n_rag_prefix = 24948
    prefix_tokens = 96199

    # Pick 5,000 distinct 5-min windows spread uniformly across 720 hours (~6-7 per hour)
    window_ids: list[int] = []
    for h in range(HOURS_IN_WINDOW):
        base_w = h * 12
        # Alternate 7 and 6 active 5-min buckets per hour -> 6.944 * 720 = 5,000 buckets
        count_w = 7 if (h % 18) < 17 else 6
        for slot in range(count_w):
            window_ids.append(base_w + slot)
    window_ids = window_ids[:5000]

    # Distribute 24,948 requests evenly across those 5,000 windows (4-5 per window, ~34-35/hr)
    assigned_windows = [window_ids[i % len(window_ids)] for i in range(n_rag_prefix)]

    # Retries & loops inside the 24,948 RAG prefix rows:
    # Target total waste = $2,464.30 -> ~5,768 rows at ~$0.4272/row.
    # Let's allocate 4,326 explicit retry rows (retry_attempt=2) + 1,442 loop rows (gap 3s).
    # First compute context_tokens per row so R8 savings = $790.00:
    # 0.30 * sum(context - 2000) * 0.003 / 1000 = 790.00 -> sum(excess) = 877,777,778
    # Across 24,948 rows, average excess = 35,184.29 -> average context = 37,184.29 tokens.
    ctx_weights = rng.uniform(0.85, 1.15, size=n_rag_prefix)
    excess_per_row = np.round(877_777_778 * (ctx_weights / ctx_weights.sum())).astype(int)
    diff_ex = 877_777_778 - int(excess_per_row.sum())
    excess_per_row[-1] += diff_ex
    context_arr = 2000 + excess_per_row

    # Output tokens <= 300 on all 24,948 rows (p95 ~ 180) so R8 matches all of them
    out_arr = rng.integers(80, 190, size=n_rag_prefix)

    # Mark 4,326 explicit retries and 1,442 loops; compute exact cost_usd, then tune last
    # non-waste rows or output_tokens if needed; first inspect natural sum:
    # Prefix: 24948 * 96.199 * 0.003 = $7,199.92
    # Context: (24948*2000 + 877,777,778) / 1000 * 0.003 = $2,783.02
    # Output: ~135 * 24948 / 1000 * 0.015 = $50.52 -> total ~$10,033.46!
    # Remaining 3,052 non-prefix rows hold 2,100 simple faq rows ($831.82 -> R6 $610.00)
    # and 952 complex agent rows ($334.72, excluded from R6/R8 by task_class and output > 350).
    rag_prefix_costs = np.array(
        [
            _compute_gateway_cost(
                int(prefix_tokens + context_arr[i]), int(out_arr[i]), 0, 0, sonnet_p
            )
            for i in range(n_rag_prefix)
        ]
    )

    # Select waste rows from the 24,948 prefix rows so their sum == $2,464.30:
    # Take the first 5,768 rows? Let's check their sum and adjust context/output on a non-R8? No,
    # compute running sum and pick exact count + adjust the last retry row's input_tokens?
    # Even cleaner: retry rows have status_code=200 on retry (after 429 on attempt 1);
    # if we put retry_attempt=2 on 4,326 rows and loop on 1,442 rows, let's compute exact waste_sum
    # and tune output_tokens on those 5,768 rows (still <= 300!) to match $2,464.30 to the cent!
    n_retry = 4326
    n_loop = 1442
    n_waste = n_retry + n_loop
    current_waste = float(rag_prefix_costs[:n_waste].sum())
    # Adjust output_tokens on waste rows to hit 2464.30 exact (each +1 output token adds $0.000015)
    delta_usd = 2464.30 - current_waste
    delta_out_total = round(delta_usd / 0.000015)
    # Distribute delta_out_total across the first n_waste rows while keeping out_arr <= 300
    per_row_add = delta_out_total // n_waste
    rem_add = delta_out_total % n_waste
    for i in range(n_waste):
        add = per_row_add + (1 if i < rem_add else 0)
        out_arr[i] = int(np.clip(out_arr[i] + add, 10, 300))

    # Recompute exact waste and absorb any sub-cent rounding residual on row 0
    rag_prefix_costs = np.array(
        [
            _compute_gateway_cost(
                int(prefix_tokens + context_arr[i]), int(out_arr[i]), 0, 0, sonnet_p
            )
            for i in range(n_rag_prefix)
        ]
    )
    residual_cents = 2464.30 - float(rag_prefix_costs[:n_waste].sum())
    if abs(residual_cents) > 1e-4:
        # Adjust first retry row's output_tokens
        out_arr[0] = max(1, int(out_arr[0] + round(residual_cents / 0.000015)))

    rag_prefix_costs = np.array(
        [
            _compute_gateway_cost(
                int(prefix_tokens + context_arr[i]), int(out_arr[i]), 0, 0, sonnet_p
            )
            for i in range(n_rag_prefix)
        ]
    )

    # Emit the 24,948 rag prefix rows
    for i in range(n_rag_prefix):
        w_id = assigned_windows[i]
        base_ts = WINDOW_START + timedelta(minutes=w_id * 5, seconds=(i * 7) % 240)
        in_tok = int(prefix_tokens + context_arr[i])
        out_tok = int(out_arr[i])
        cost = float(rag_prefix_costs[i])

        if i < n_retry:
            # Explicit retry row (partner to an initial 429 row or retry_attempt=2)
            # Pair every 2nd row? Simpler: row i is retry_attempt=2 of the preceding trace,
            # or half of retries pair with preceding attempt 1!
            tr_id = rows[-1]["trace_id"] if (i > 0 and i % 2 == 1) else _next_trace_id()
            retry_attempt = 2
            status_code = 200
            agent_step = 1
            prompt_hash = _salted_hash(salt, f"rag_chat_retry_{tr_id}")
        elif i < n_waste:
            # Identical-prompt loop: pair consecutive rows in same trace with 3s gap
            if (i - n_retry) % 2 == 1:
                prev = rows[-1]
                tr_id = prev["trace_id"]
                prompt_hash = prev["prompt_hash"]
                base_ts = prev["timestamp_utc"] + timedelta(seconds=3)
                agent_step = 2
            else:
                tr_id = _next_trace_id()
                prompt_hash = _salted_hash(salt, f"rag_loop_prompt_{i}")
                agent_step = 1
            retry_attempt = 1
            status_code = 200
        else:
            tr_id = _next_trace_id()
            # Realistic 429 rate-limit status on 20% of non-waste initial attempts
            status_code = 429 if (i % 5 == 0 and i + 1 < n_rag_prefix) else 200
            retry_attempt = 1
            agent_step = 1
            prompt_hash = _salted_hash(salt, f"rag_chat_prompt_{i}")

        rows.append(
            {
                "request_id": _next_req_id(),
                "trace_id": tr_id,
                "session_id": f"sess_rag_{i % 4000:04d}",
                "timestamp_utc": base_ts,
                "tag_app": "rag-support-bot",
                "tag_env": "prod",
                "team": "ai-platform",
                "provider": "bedrock",
                "model_id": SONNET_ID,
                "input_tokens": in_tok,
                "prefix_tokens": prefix_tokens,
                "context_tokens": int(context_arr[i]),
                "output_tokens": out_tok,
                "cache_read_tokens": 0,
                "cache_write_tokens": 0,
                "prompt_hash": prompt_hash,
                "prompt_prefix_hash": rag_prefix_hash,
                "latency_ms": int(rng.integers(900, 1950)),
                "ttft_ms": int(rng.integers(450, 750)),
                "status_code": status_code,
                "retry_attempt": retry_attempt,
                "agent_step_index": agent_step,
                "is_stream": True,
                "traffic_class": "interactive",
                "task_class": "generation",
                "max_tokens": 512,
                "temperature": 0.2,
                "cost_usd": cost,
            }
        )

    # Pair loop repeats (step 2 and step 3) onto 721 non-waste anchor traces with 3s gaps
    n_loop_traces = 721
    for k in range(n_loop):
        trace_slot = k % n_loop_traces
        step_num = 2 + (k // n_loop_traces)  # 2 or 3
        anchor_row = rows[n_waste + trace_slot]
        loop_row = rows[n_retry + k]
        loop_row["trace_id"] = anchor_row["trace_id"]
        loop_row["prompt_hash"] = anchor_row["prompt_hash"]
        loop_row["timestamp_utc"] = anchor_row["timestamp_utc"] + timedelta(
            seconds=3 * (step_num - 1)
        )
        loop_row["agent_step_index"] = step_num
        loop_row["retry_attempt"] = 1
        loop_row["status_code"] = 200
        # Ensure anchor_row itself is step 1, status 200, retry 1
        anchor_row["agent_step_index"] = 1
        anchor_row["status_code"] = 200
        anchor_row["retry_attempt"] = 1

    # 1b. Remaining 3,052 rag-support-bot Sonnet rows (total = 28,000 rows, $11,200.00):
    #     - 2,100 simple faq rows -> R6 savings = $610.00 -> cost_current = $831.8182
    #     - 952 complex agent rows -> cost = 11200.00 - sum(prefix_costs) - 831.8182
    prefix_total_usd = float(rag_prefix_costs.sum())
    faq_target_usd = 831.8182
    agent_target_usd = 11200.00 - prefix_total_usd - faq_target_usd

    n_faq = 2100
    n_agent = 952
    # Each faq row: bimodal output_tokens [50..62, 125..142] -> CV ~ 0.42 (>0.30, <0.50)
    # so confidence = 81 + 5 - 5 = 81; context_tokens=1500 (<=2000) with unique prefix hashes
    # so R8 context trimming skips faq rows and R7 skips unique hashes.
    faq_out = np.where(
        np.arange(n_faq) % 2 == 0,
        rng.integers(50, 62, size=n_faq),
        rng.integers(125, 142, size=n_faq),
    )
    faq_out_cost = faq_out / 1000.0 * float(sonnet_p["output_usd_per_1k"])
    faq_in_target_total = faq_target_usd - float(faq_out_cost.sum())
    faq_in_tokens_total = round(faq_in_target_total / float(sonnet_p["input_usd_per_1k"]) * 1000.0)
    faq_base_in = faq_in_tokens_total // n_faq
    faq_rem_in = faq_in_tokens_total % n_faq
    for i in range(n_faq):
        in_tok = int(faq_base_in + (1 if i < faq_rem_in else 0))
        out_tok = int(faq_out[i])
        cost = _compute_gateway_cost(in_tok, out_tok, 0, 0, sonnet_p)
        ts = WINDOW_START + timedelta(seconds=int((i / n_faq) * HOURS_IN_WINDOW * 3600))
        rows.append(
            {
                "request_id": _next_req_id(),
                "trace_id": _next_trace_id(),
                "session_id": f"sess_faq_{i % 500:04d}",
                "timestamp_utc": ts,
                "tag_app": "rag-support-bot",
                "tag_env": "prod",
                "team": "ai-platform",
                "provider": "bedrock",
                "model_id": SONNET_ID,
                "input_tokens": in_tok,
                "prefix_tokens": in_tok - 1500,
                "context_tokens": 1500,
                "output_tokens": out_tok,
                "cache_read_tokens": 0,
                "cache_write_tokens": 0,
                "prompt_hash": _salted_hash(salt, f"rag_faq_{i}"),
                "prompt_prefix_hash": _salted_hash(salt, f"rag_faq_prefix_{i}"),
                "latency_ms": int(rng.integers(500, 1100)),
                "ttft_ms": int(rng.integers(200, 400)),
                "status_code": 200,
                "retry_attempt": 1,
                "agent_step_index": 1,
                "is_stream": True,
                "traffic_class": "interactive",
                "task_class": "faq",
                "max_tokens": 256,
                "temperature": 0.0,
                "cost_usd": cost,
            }
        )

    # 952 complex agent rows (agent_step_index=2, output_tokens > 350, context_tokens < 2000?
    # Wait: if context_tokens is ~120,000 and output_tokens=500, R8 requires output_tokens <= 300!
    # So output_tokens in [350, 550] guarantees R8 ignores these rows AND R6 ignores these rows!)
    agent_out = rng.integers(380, 520, size=n_agent)
    agent_out_cost = agent_out / 1000.0 * float(sonnet_p["output_usd_per_1k"])
    agent_in_target_total = agent_target_usd - float(agent_out_cost.sum())
    agent_in_tokens_total = round(
        agent_in_target_total / float(sonnet_p["input_usd_per_1k"]) * 1000.0
    )
    agent_base_in = agent_in_tokens_total // n_agent
    agent_rem_in = agent_in_tokens_total % n_agent
    for i in range(n_agent):
        in_tok = int(agent_base_in + (1 if i < agent_rem_in else 0))
        out_tok = int(agent_out[i])
        cost = _compute_gateway_cost(in_tok, out_tok, 0, 0, sonnet_p)
        ts = WINDOW_START + timedelta(seconds=int((i / n_agent) * HOURS_IN_WINDOW * 3600))
        rows.append(
            {
                "request_id": _next_req_id(),
                "trace_id": _next_trace_id(),
                "session_id": f"sess_agent_{i % 200:04d}",
                "timestamp_utc": ts,
                "tag_app": "rag-support-bot",
                "tag_env": "prod",
                "team": "ai-platform",
                "provider": "bedrock",
                "model_id": SONNET_ID,
                "input_tokens": in_tok,
                "prefix_tokens": 0,
                "context_tokens": in_tok,
                "output_tokens": out_tok,
                "cache_read_tokens": 0,
                "cache_write_tokens": 0,
                "prompt_hash": _salted_hash(salt, f"rag_agent_{i}"),
                "prompt_prefix_hash": _salted_hash(salt, f"rag_agent_prefix_{i}"),
                "latency_ms": int(rng.integers(1800, 3500)),
                "ttft_ms": int(rng.integers(600, 1100)),
                "status_code": 200,
                "retry_attempt": 1,
                "agent_step_index": 2,
                "is_stream": True,
                "traffic_class": "interactive",
                "task_class": "agent",
                "max_tokens": 1024,
                "temperature": 0.4,
                "cost_usd": cost,
            }
        )

    # 2. doc-summarizer on Sonnet (8,000 rows, $3,500.00 gateway cost)
    #    - 7,440 extraction rows -> cost $3,286.3636 -> R6 routing to Haiku saves $2,410.00
    #      output_tokens <= 150, CV ~ 0.31, p95 ~ 110
    #    - 560 summarization rows -> cost $213.6364, output_tokens in [400, 700]
    #    - async traffic_class share: $2,540.00 / $3,500.00 -> R10 batch offload saves $1,270.00
    n_doc_ext = 7440
    n_doc_sum = 560
    ext_target_usd = 2410.00 / (
        1.0 - float(haiku_p["input_usd_per_1k"]) / float(sonnet_p["input_usd_per_1k"])
    )
    sum_target_usd = 3500.00 - ext_target_usd

    # Generate output_tokens with CV ~ 0.31 and p95 ~ 110 (mean=75, std=23)
    ext_out = np.clip(np.round(rng.normal(75.0, 23.0, size=n_doc_ext)), 25, 140).astype(int)
    ext_out_cost = ext_out / 1000.0 * float(sonnet_p["output_usd_per_1k"])
    ext_in_total = round(
        (ext_target_usd - float(ext_out_cost.sum())) / float(sonnet_p["input_usd_per_1k"]) * 1000.0
    )
    ext_base_in = ext_in_total // n_doc_ext
    ext_rem_in = ext_in_total % n_doc_ext

    async_acc = 0.0
    async_target = 2540.00
    for i in range(n_doc_ext):
        in_tok = int(ext_base_in + (1 if i < ext_rem_in else 0))
        out_tok = int(ext_out[i])
        cost = _compute_gateway_cost(in_tok, out_tok, 0, 0, sonnet_p)
        if async_acc + cost <= async_target + 0.001:
            tclass = "async"
            async_acc += cost
        else:
            tclass = "interactive"
        ts = WINDOW_START + timedelta(seconds=int((i / n_doc_ext) * HOURS_IN_WINDOW * 3600))
        rows.append(
            {
                "request_id": _next_req_id(),
                "trace_id": _next_trace_id(),
                "session_id": None,
                "timestamp_utc": ts,
                "tag_app": "doc-summarizer",
                "tag_env": "prod",
                "team": "ai-platform",
                "provider": "bedrock",
                "model_id": SONNET_ID,
                "input_tokens": in_tok,
                "prefix_tokens": 0,
                "context_tokens": in_tok,
                "output_tokens": out_tok,
                "cache_read_tokens": 0,
                "cache_write_tokens": 0,
                "prompt_hash": _salted_hash(salt, f"doc_ext_{i}"),
                "prompt_prefix_hash": _salted_hash(salt, f"doc_ext_prefix_{i}"),
                "latency_ms": int(rng.integers(700, 1600)),
                "ttft_ms": None,
                "status_code": 200,
                "retry_attempt": 1,
                "agent_step_index": 1,
                "is_stream": False,
                "traffic_class": tclass,
                "task_class": "extraction",
                "max_tokens": 256,
                "temperature": 0.1,
                "cost_usd": cost,
            }
        )

    sum_out = rng.integers(420, 680, size=n_doc_sum)
    sum_out_cost = sum_out / 1000.0 * float(sonnet_p["output_usd_per_1k"])
    sum_in_total = round(
        (sum_target_usd - float(sum_out_cost.sum())) / float(sonnet_p["input_usd_per_1k"]) * 1000.0
    )
    sum_base_in = sum_in_total // n_doc_sum
    sum_rem_in = sum_in_total % n_doc_sum
    for i in range(n_doc_sum):
        in_tok = int(sum_base_in + (1 if i < sum_rem_in else 0))
        out_tok = int(sum_out[i])
        cost = _compute_gateway_cost(in_tok, out_tok, 0, 0, sonnet_p)
        if async_acc + cost <= async_target + 0.001:
            tclass = "async"
            async_acc += cost
        else:
            tclass = "interactive"
        ts = WINDOW_START + timedelta(seconds=int((i / n_doc_sum) * HOURS_IN_WINDOW * 3600))
        rows.append(
            {
                "request_id": _next_req_id(),
                "trace_id": _next_trace_id(),
                "session_id": None,
                "timestamp_utc": ts,
                "tag_app": "doc-summarizer",
                "tag_env": "prod",
                "team": "ai-platform",
                "provider": "bedrock",
                "model_id": SONNET_ID,
                "input_tokens": in_tok,
                "prefix_tokens": 0,
                "context_tokens": in_tok,
                "output_tokens": out_tok,
                "cache_read_tokens": 0,
                "cache_write_tokens": 0,
                "prompt_hash": _salted_hash(salt, f"doc_sum_{i}"),
                "prompt_prefix_hash": _salted_hash(salt, f"doc_sum_prefix_{i}"),
                "latency_ms": int(rng.integers(1400, 2900)),
                "ttft_ms": None,
                "status_code": 200,
                "retry_attempt": 1,
                "agent_step_index": 1,
                "is_stream": False,
                "traffic_class": tclass,
                "task_class": "summarization",
                "max_tokens": 1024,
                "temperature": 0.3,
                "cost_usd": cost,
            }
        )

    # 3. doc-summarizer on Haiku (8,000 rows, $2,630.00 gateway cost)
    #    Keep output_tokens > 320, interactive, unique prefixes, so no spurious R6/R7/R8/R10
    n_haiku = 8000
    haiku_out = rng.integers(360, 520, size=n_haiku)
    haiku_out_cost = haiku_out / 1000.0 * float(haiku_p["output_usd_per_1k"])
    haiku_in_total = round(
        (2630.00 - float(haiku_out_cost.sum())) / float(haiku_p["input_usd_per_1k"]) * 1000.0
    )
    haiku_base_in = haiku_in_total // n_haiku
    haiku_rem_in = haiku_in_total % n_haiku
    for i in range(n_haiku):
        in_tok = int(haiku_base_in + (1 if i < haiku_rem_in else 0))
        out_tok = int(haiku_out[i])
        cost = _compute_gateway_cost(in_tok, out_tok, 0, 0, haiku_p)
        ts = WINDOW_START + timedelta(seconds=int((i / n_haiku) * HOURS_IN_WINDOW * 3600))
        rows.append(
            {
                "request_id": _next_req_id(),
                "trace_id": _next_trace_id(),
                "session_id": None,
                "timestamp_utc": ts,
                "tag_app": "doc-summarizer",
                "tag_env": "prod",
                "team": "ai-platform",
                "provider": "bedrock",
                "model_id": HAIKU_ID,
                "input_tokens": in_tok,
                "prefix_tokens": 0,
                "context_tokens": in_tok,
                "output_tokens": out_tok,
                "cache_read_tokens": 0,
                "cache_write_tokens": 0,
                "prompt_hash": _salted_hash(salt, f"doc_haiku_{i}"),
                "prompt_prefix_hash": _salted_hash(salt, f"doc_haiku_prefix_{i}"),
                "latency_ms": int(rng.integers(350, 900)),
                "ttft_ms": None,
                "status_code": 200,
                "retry_attempt": 1,
                "agent_step_index": 1,
                "is_stream": False,
                "traffic_class": "interactive",
                "task_class": "generation",
                "max_tokens": 1024,
                "temperature": 0.2,
                "cost_usd": cost,
            }
        )

    # 4. Titan embeddings: rag-support-bot ($1,585.15) + doc-summarizer ($1,914.85)
    #    output_tokens = 0 for embeddings; R8 excludes output_tokens = 0 completions.
    for app, target_usd, count in [
        ("rag-support-bot", 1585.15, 4000),
        ("doc-summarizer", 1914.85, 4000),
    ]:
        in_tok_total = round(target_usd / float(titan_p["input_usd_per_1k"]) * 1000.0)
        base_in = in_tok_total // count
        rem_in = in_tok_total % count
        for i in range(count):
            in_tok = int(base_in + (1 if i < rem_in else 0))
            cost = _compute_gateway_cost(in_tok, 0, 0, 0, titan_p)
            ts = WINDOW_START + timedelta(seconds=int((i / count) * HOURS_IN_WINDOW * 3600))
            rows.append(
                {
                    "request_id": _next_req_id(),
                    "trace_id": _next_trace_id(),
                    "session_id": None,
                    "timestamp_utc": ts,
                    "tag_app": app,
                    "tag_env": "prod",
                    "team": "ai-platform",
                    "provider": "bedrock",
                    "model_id": TITAN_ID,
                    "input_tokens": in_tok,
                    "prefix_tokens": 0,
                    "context_tokens": in_tok,
                    "output_tokens": 0,
                    "cache_read_tokens": 0,
                    "cache_write_tokens": 0,
                    "prompt_hash": _salted_hash(salt, f"titan_{app}_{i}"),
                    "prompt_prefix_hash": _salted_hash(salt, f"titan_prefix_{app}_{i}"),
                    "latency_ms": int(rng.integers(40, 140)),
                    "ttft_ms": None,
                    "status_code": 200,
                    "retry_attempt": 1,
                    "agent_step_index": 1,
                    "is_stream": False,
                    "traffic_class": "interactive",
                    "task_class": None,
                    "max_tokens": None,
                    "temperature": None,
                    "cost_usd": cost,
                }
            )

    rows.sort(key=lambda r: (r["timestamp_utc"], r["request_id"]))

    gw_schema = pa.schema(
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
    return pa.Table.from_pylist(rows, schema=gw_schema)


def generate_dataset(data_dir: Path, seed: int, salt: str) -> dict[str, Any]:
    """Generate all deterministic mock Parquet and reference CSV files under data_dir."""
    rng = np.random.default_rng(seed)
    ref_tables = _build_reference_tables(data_dir / "reference")
    cur_table, tel_table = _generate_cur_and_telemetry(
        ref_tables["instance_pricing"],
        ref_tables["model_pricing"],
        rng,
    )
    gw_table = _generate_gateway(ref_tables["model_pricing"], salt, rng)

    _atomic_write_parquet(cur_table, data_dir / "cur" / "cur_export.parquet")
    _atomic_write_parquet(tel_table, data_dir / "telemetry" / "telemetry_hourly.parquet")
    _atomic_write_parquet(gw_table, data_dir / "ai_gateway" / "gateway_requests.parquet")

    cur_df = cur_table.to_pandas()
    cur_df["effective_cost"] = cur_df["savings_plan_savings_plan_effective_cost"].fillna(
        cur_df["line_item_unblended_cost"]
    )
    ai_mask = cur_df["line_item_product_code"] == "AmazonBedrock"
    infra_spend = float(cur_df.loc[~ai_mask, "effective_cost"].sum())
    ai_spend = float(cur_df.loc[ai_mask, "effective_cost"].sum())
    gw_df = gw_table.to_pandas()
    gateway_spend = float(gw_df["cost_usd"].sum())
    shadow_spend = float(
        cur_df.loc[
            cur_df["line_item_usage_type"].str.contains("llama", case=False), "effective_cost"
        ].sum()
    )

    return {
        "cur_rows": cur_table.num_rows,
        "telemetry_rows": tel_table.num_rows,
        "gateway_rows": gw_table.num_rows,
        "infra_spend": round(infra_spend, 2),
        "ai_spend": round(ai_spend, 2),
        "total_spend": round(infra_spend + ai_spend, 2),
        "gateway_spend": round(gateway_spend, 2),
        "shadow_spend": round(shadow_spend, 2),
    }


def _resolve_data_dir(cli_dir: Path | None) -> Path:
    """Resolve output data directory consistently across repo root and backend/."""
    if cli_dir is not None:
        return cli_dir.resolve()
    if settings.DATA_DIR.as_posix() == "data":
        return REPO_ROOT / "data"
    return settings.DATA_DIR.resolve()


def main() -> None:
    """CLI entrypoint for deterministic dataset generation."""
    parser = argparse.ArgumentParser(description="Generate deterministic TokenMinimizer dataset.")
    parser.add_argument("--data-dir", type=Path, default=None, help="Output data directory.")
    parser.add_argument("--seed", type=int, default=settings.SEED, help="Random seed.")
    args = parser.parse_args()

    data_dir = _resolve_data_dir(args.data_dir)
    summary = generate_dataset(data_dir=data_dir, seed=args.seed, salt=settings.PROMPT_HASH_SALT)

    print("TokenMinimizer Dataset Summary")
    print("-" * 42)
    print(f"cur_export.parquet       : {summary['cur_rows']:,} rows")
    print(f"telemetry_hourly.parquet : {summary['telemetry_rows']:,} rows")
    print(f"gateway_requests.parquet : {summary['gateway_rows']:,} rows")
    print(f"Infra spend (CUR)        : ${summary['infra_spend']:,.2f}")
    print(f"AI spend (CUR Bedrock)   : ${summary['ai_spend']:,.2f}")
    print(f"Total spend              : ${summary['total_spend']:,.2f}")
    print(f"Gateway-computed AI cost : ${summary['gateway_spend']:,.2f}")
    print(f"Shadow AI spend          : ${summary['shadow_spend']:,.2f}")


if __name__ == "__main__":
    main()
