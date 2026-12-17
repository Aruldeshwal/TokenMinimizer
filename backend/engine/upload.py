"""Validated staging and CSV-to-Parquet normalization for uploaded datasets."""

from __future__ import annotations

import re
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path

import duckdb

VALID_DATASET_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
FORBIDDEN_COLUMN_RE = re.compile(
    r"(prompt_text|completion_text|messages|body|content)",
    re.IGNORECASE,
)


class UploadValidationError(ValueError):
    """Raised when uploaded files fail format, schema, or privacy validation."""


@dataclass(frozen=True)
class SlotSpec:
    """Target path and schema rules for an ingestible dataset file slot."""

    slot: str
    rel_path: str
    kind: str  # "parquet" or "csv"
    allowed_suffixes: tuple[str, ...]
    required_columns: frozenset[str]


SLOT_SPECS: dict[str, SlotSpec] = {
    "cur": SlotSpec(
        slot="cur",
        rel_path="cur/cur_export.parquet",
        kind="parquet",
        allowed_suffixes=(".parquet", ".csv"),
        required_columns=frozenset(
            {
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
        ),
    ),
    "telemetry": SlotSpec(
        slot="telemetry",
        rel_path="telemetry/telemetry_hourly.parquet",
        kind="parquet",
        allowed_suffixes=(".parquet", ".csv"),
        required_columns=frozenset(
            {
                "timestamp_utc",
                "resource_id",
                "service_name",
                "env",
                "metric",
                "value",
                "unit",
            }
        ),
    ),
    "gateway": SlotSpec(
        slot="gateway",
        rel_path="ai_gateway/gateway_requests.parquet",
        kind="parquet",
        allowed_suffixes=(".parquet", ".csv"),
        required_columns=frozenset(
            {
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
            }
        ),
    ),
    "model_pricing": SlotSpec(
        slot="model_pricing",
        rel_path="reference/model_pricing.csv",
        kind="csv",
        allowed_suffixes=(".csv",),
        required_columns=frozenset(
            {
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
        ),
    ),
    "instance_pricing": SlotSpec(
        slot="instance_pricing",
        rel_path="reference/instance_pricing.csv",
        kind="csv",
        allowed_suffixes=(".csv",),
        required_columns=frozenset(
            {
                "instance_type",
                "family",
                "arch",
                "vcpu",
                "memory_gib",
                "on_demand_hourly_usd",
                "graviton_equivalent",
                "sp_1yr_no_upfront_rate",
            }
        ),
    ),
    "routing_matrix": SlotSpec(
        slot="routing_matrix",
        rel_path="reference/routing_matrix.csv",
        kind="csv",
        allowed_suffixes=(".csv",),
        required_columns=frozenset(
            {
                "source_model_id",
                "target_model_id",
                "task_classes",
                "quality_risk",
                "notes",
            }
        ),
    ),
    "commitment_terms": SlotSpec(
        slot="commitment_terms",
        rel_path="reference/commitment_terms.csv",
        kind="csv",
        allowed_suffixes=(".csv",),
        required_columns=frozenset(
            {
                "term_id",
                "plan_type",
                "term_months",
                "payment_option",
                "discount_rate",
            }
        ),
    ),
}


def validate_dataset_id(dataset_id: str) -> str:
    """Validate uploaded dataset identifier to prevent path traversal."""
    cleaned = dataset_id.strip()
    if not VALID_DATASET_ID_RE.match(cleaned) or cleaned.startswith("_"):
        raise UploadValidationError(
            "Invalid dataset_id: use 1-64 alphanumeric, hyphen, or underscore characters."
        )
    return cleaned


def _inspect_file_columns(
    con: duckdb.DuckDBPyConnection,
    src_path: Path,
    suffix: str,
    slot_name: str,
) -> list[str]:
    """Read column names from Parquet or CSV via DuckDB without materializing rows."""
    try:
        if suffix == ".parquet":
            rows = con.execute(
                "DESCRIBE SELECT * FROM read_parquet(?)",
                [str(src_path)],
            ).fetchall()
        else:
            rows = con.execute(
                "DESCRIBE SELECT * FROM read_csv(?, header=true, auto_detect=true, "
                "nullstr=['', 'NULL', 'null'])",
                [str(src_path)],
            ).fetchall()
    except duckdb.Error as exc:
        raise UploadValidationError(f"Unable to parse uploaded {slot_name} file: {exc}") from exc
    return [str(r[0]) for r in rows]


def _validate_columns(columns: list[str], spec: SlotSpec) -> None:
    """Enforce privacy boundary (no prompt/completion text) and required schema columns."""
    for col in columns:
        if FORBIDDEN_COLUMN_RE.search(col):
            raise UploadValidationError(
                f"Uploaded {spec.slot} file contains forbidden column '{col}'. "
                "Raw prompt or completion text is not allowed."
            )
    col_set = set(columns)
    missing = sorted(spec.required_columns - col_set)
    if missing:
        preview = ", ".join(missing[:6])
        more = f" (+{len(missing) - 6} more)" if len(missing) > 6 else ""
        raise UploadValidationError(
            f"Uploaded {spec.slot} file is missing required columns: {preview}{more}"
        )


def _normalize_uploaded_file(
    con: duckdb.DuckDBPyConnection,
    raw_bytes: bytes,
    filename: str,
    spec: SlotSpec,
    tmp_dir: Path,
    dst_path: Path,
) -> None:
    """Validate uploaded bytes and write normalized Parquet or CSV to dst_path."""
    if not raw_bytes:
        raise UploadValidationError(f"Uploaded {spec.slot} file '{filename}' is empty.")

    suffix = Path(filename or "").suffix.lower()
    if suffix not in spec.allowed_suffixes:
        allowed = ", ".join(spec.allowed_suffixes)
        raise UploadValidationError(
            f"Unsupported format '{suffix or 'unknown'}' for {spec.slot}; expected {allowed}."
        )

    raw_tmp = tmp_dir / f"{spec.slot}{suffix}"
    raw_tmp.write_bytes(raw_bytes)

    columns = _inspect_file_columns(con, raw_tmp, suffix, spec.slot)
    _validate_columns(columns, spec)

    dst_path.parent.mkdir(parents=True, exist_ok=True)
    if spec.kind == "parquet":
        if suffix == ".parquet":
            shutil.copyfile(raw_tmp, dst_path)
        else:
            escaped_dst = str(dst_path).replace("'", "''")
            try:
                con.execute(
                    f"COPY (SELECT * FROM read_csv(?, header=true, auto_detect=true, "
                    f"nullstr=['', 'NULL', 'null'])) TO '{escaped_dst}' "
                    f"(FORMAT PARQUET, COMPRESSION ZSTD)",
                    [str(raw_tmp)],
                )
            except duckdb.Error as exc:
                raise UploadValidationError(
                    f"Failed converting CSV to Parquet for {spec.slot}: {exc}"
                ) from exc
    else:
        shutil.copyfile(raw_tmp, dst_path)


def stage_uploaded_dataset(
    uploads: dict[str, tuple[str, bytes]],
    upload_root: Path,
    fallback_data_dir: Path,
    dataset_id: str | None = None,
) -> tuple[str, Path]:
    """Validate uploaded files, fill unreplaced slots from fallback, and promote dataset dir."""
    if not uploads:
        raise UploadValidationError("Select at least one dataset file to upload.")

    resolved_id = (
        validate_dataset_id(dataset_id) if dataset_id else f"upload-{uuid.uuid4().hex[:12]}"
    )
    target_dir = upload_root / resolved_id
    staging_dir = upload_root / f"_staging_{uuid.uuid4().hex[:12]}"
    raw_tmp_dir = upload_root / f"_raw_{uuid.uuid4().hex[:12]}"

    staging_dir.mkdir(parents=True, exist_ok=True)
    raw_tmp_dir.mkdir(parents=True, exist_ok=True)

    try:
        con = duckdb.connect(":memory:")
        try:
            for slot_name, (filename, raw_bytes) in uploads.items():
                if slot_name not in SLOT_SPECS:
                    raise UploadValidationError(f"Unknown dataset slot: {slot_name}")
                spec = SLOT_SPECS[slot_name]
                _normalize_uploaded_file(
                    con=con,
                    raw_bytes=raw_bytes,
                    filename=filename,
                    spec=spec,
                    tmp_dir=raw_tmp_dir,
                    dst_path=staging_dir / spec.rel_path,
                )
        finally:
            con.close()

        # Populate any non-uploaded slots from previous dataset dir (if any) or baseline data/
        for slot_name, spec in SLOT_SPECS.items():
            if slot_name in uploads:
                continue
            dst_path = staging_dir / spec.rel_path
            prev_path = target_dir / spec.rel_path
            base_path = fallback_data_dir / spec.rel_path
            src_path = prev_path if prev_path.is_file() else base_path
            if not src_path.is_file():
                raise UploadValidationError(
                    f"Missing required {slot_name} file ({spec.rel_path}) and no baseline exists."
                )
            dst_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src_path, dst_path)

        if target_dir.exists():
            shutil.rmtree(target_dir)
        target_dir.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(staging_dir), str(target_dir))
        return resolved_id, target_dir
    finally:
        if staging_dir.exists():
            shutil.rmtree(staging_dir, ignore_errors=True)
        if raw_tmp_dir.exists():
            shutil.rmtree(raw_tmp_dir, ignore_errors=True)
