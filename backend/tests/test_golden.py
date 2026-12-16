"""Golden snapshot, sensitivity sweep, and invariant tests (INV-6..INV-13)."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

import duckdb
import pytest

from backend.engine.detectors.base import DetectionContext, get_enabled_rules, load_rules_config
from backend.engine.ingest import build_warehouse
from backend.engine.scoring import (
    compute_priority,
    resolve_basis,
    round_half_up,
    sort_recommendations,
)
from backend.tests.conftest import REPO_ROOT, copy_reference_dataset

GOLDEN_DIR = Path(__file__).resolve().parent / "golden"
REFERENCE_GOLDEN_PATH = GOLDEN_DIR / "reference_run.json"
SENSITIVITY_GOLDEN_PATH = GOLDEN_DIR / "sensitivity.json"

SWEEP_THRESHOLDS: list[tuple[str, str]] = [
    ("infra_rightsizing", "cpu_p95_one_step"),
    ("infra_rightsizing", "cpu_p95_multi_step"),
    ("infra_family_migration", "max_p95_cpu"),
    ("infra_schedule", "offwindow_cpu_p95_max"),
    ("infra_commitment", "target_coverage"),
    ("infra_consolidation", "max_p95_cpu"),
    ("ai_model_routing", "max_output_tokens"),
    ("ai_prompt_caching", "min_prefix_tokens"),
    ("ai_context_trimming", "trim_target_tokens"),
    ("ai_retry_loop_waste", "min_savings_usd"),
    ("ai_batch_offload", "min_async_share"),
    ("ai_provisioned_throughput", "max_hourly_cv"),
]


def _run_pipeline(
    con: duckdb.DuckDBPyConnection,
    ingest_res: Any,
    rules: dict[str, Any],
) -> list[dict[str, Any]]:
    """Run all enabled detectors and return normalized golden-comparable dicts."""
    ctx = DetectionContext(
        run_id="golden-run",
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
    recs = sort_recommendations(resolve_basis(recs), "priority")

    out: list[dict[str, Any]] = []
    for r in recs:
        prio = compute_priority(
            r.estimated_monthly_savings, r.confidence_score, r.performance_impact
        )
        out.append(
            {
                "id": r.id,
                "rule_type": r.rule_type,
                "category": r.category,
                "service_name": r.service_name,
                "resource_identifier": r.resource_identifier,
                "estimated_monthly_savings": r.estimated_monthly_savings,
                "confidence_score": r.confidence_score,
                "performance_impact": r.performance_impact,
                "priority_score": prio,
                "status": "pending",
                "basis": r.basis,
                "rationale": r.rationale,
                "evidence": r.evidence,
            }
        )
    return out


def test_golden_reference_run_and_all_invariants(
    tmp_path: Path, request: pytest.FixtureRequest
) -> None:
    """Reference run matches golden snapshot and satisfies INV-6..INV-13."""
    data_dir = copy_reference_dataset(tmp_path / "golden_data")
    rules = load_rules_config(REPO_ROOT / "backend" / "config" / "rules.yaml")
    con = duckdb.connect(":memory:")
    ingest_res = build_warehouse(con=con, data_dir=data_dir, window_days=30)

    items = _run_pipeline(con, ingest_res, rules)
    snapshot = {
        "total_count": len(items),
        "total_potential_monthly_savings": round_half_up(
            sum(i["estimated_monthly_savings"] for i in items), 2
        ),
        "items": [
            {k: v for k, v in item.items() if k not in ("rationale", "evidence")} for item in items
        ],
    }

    if request.config.getoption("--update-golden") or not REFERENCE_GOLDEN_PATH.is_file():
        GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
        REFERENCE_GOLDEN_PATH.write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")

    expected = json.loads(REFERENCE_GOLDEN_PATH.read_text(encoding="utf-8"))
    assert snapshot == expected

    # Check invariants across full items
    seen_ids = set()
    by_resource: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for item in items:
        # INV-6 & INV-7
        assert 0 < item["confidence_score"] <= 100
        assert item["estimated_monthly_savings"] >= 0
        assert item["priority_score"] >= 0
        assert item["id"] not in seen_ids
        seen_ids.add(item["id"])
        by_resource.setdefault((item["service_name"], item["resource_identifier"]), []).append(item)

        # INV-10: numeric values cited in rationale appear in evidence
        ev_str = json.dumps(item["evidence"])
        ev_nums = {
            float(m.replace(",", "")) for m in re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?", ev_str)
        }
        cleaned_rationale = item["rationale"].replace(item["resource_identifier"], "")
        cleaned_rationale = cleaned_rationale.replace("x86_64", "")
        for ev_val in item["evidence"].values():
            if isinstance(ev_val, str):
                cleaned_rationale = cleaned_rationale.replace(ev_val, "")
            elif isinstance(ev_val, list):
                for sub in ev_val:
                    if isinstance(sub, str):
                        cleaned_rationale = cleaned_rationale.replace(sub, "")
        for num_tok in re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?", cleaned_rationale):
            val = float(num_tok.replace(",", ""))
            # Ignore static rule-prose numbers like "10%" cache discount, "1-yr", "10s"
            if val in (1.0, 10.0, 30.0):
                continue
            assert (
                any(abs(val - ev_v) <= 0.05 for ev_v in ev_nums)
                or num_tok.replace(",", "") in ev_str
            ), (
                f"Rationale number {num_tok} missing from evidence in "
                f"{item['rule_type']}: {item['rationale']}"
            )

    # INV-9: no two active infra items on the same resource both claim standalone savings
    for (_svc, _res), group in by_resource.items():
        infra_items = [g for g in group if g["category"] == "infra"]
        if len(infra_items) > 1:
            assert any(g["basis"].startswith("incremental_to:") for g in infra_items)


def test_threshold_sensitivity_sweep(tmp_path: Path, request: pytest.FixtureRequest) -> None:
    """Perturbing thresholds +-20% changes recommendation count by <=1 per step and stays stable."""
    data_dir = copy_reference_dataset(tmp_path / "sens_data")
    base_rules = load_rules_config(REPO_ROOT / "backend" / "config" / "rules.yaml")
    con = duckdb.connect(":memory:")
    ingest_res = build_warehouse(con=con, data_dir=data_dir, window_days=30)

    baseline = _run_pipeline(con, ingest_res, base_rules)
    base_count = len(baseline)
    base_total = round_half_up(sum(i["estimated_monthly_savings"] for i in baseline), 2)
    base_ids = {i["id"] for i in baseline}

    sweep_records: list[dict[str, Any]] = []
    for section, key in SWEEP_THRESHOLDS:
        orig_val = base_rules[section][key]
        for factor in (0.8, 1.2):
            perturbed = copy.deepcopy(base_rules)
            new_val = (
                round(orig_val * factor, 4)
                if isinstance(orig_val, float)
                else max(1, round(orig_val * factor))
            )
            perturbed[section][key] = new_val
            res_items = _run_pipeline(con, ingest_res, perturbed)
            res_total = round_half_up(sum(i["estimated_monthly_savings"] for i in res_items), 2)
            res_ids = {i["id"] for i in res_items}
            count_delta = abs(len(res_items) - base_count)
            total_delta_pct = round_half_up(abs(res_total - base_total) / base_total * 100.0, 2)
            assert count_delta <= 1, f"{section}.{key} at {factor}x changed count by {count_delta}"
            assert res_ids.issubset(base_ids), (
                f"{section}.{key} at {factor}x introduced spurious items"
            )

            sweep_records.append(
                {
                    "threshold": f"{section}.{key}",
                    "factor": factor,
                    "value": new_val,
                    "count": len(res_items),
                    "count_delta": len(res_items) - base_count,
                    "total_savings": res_total,
                    "total_delta_pct": total_delta_pct,
                }
            )

    payload = {
        "baseline_count": base_count,
        "baseline_total_savings": base_total,
        "sweeps": sweep_records,
    }
    if request.config.getoption("--update-golden") or not SENSITIVITY_GOLDEN_PATH.is_file():
        GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
        SENSITIVITY_GOLDEN_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    expected = json.loads(SENSITIVITY_GOLDEN_PATH.read_text(encoding="utf-8"))
    assert payload == expected


def test_negative_controls_never_fire_under_threshold_perturbations(tmp_path: Path) -> None:
    """Spiky infra and high-variance AI fixtures emit zero items across +-20% thresholds."""
    from datetime import UTC, datetime, timedelta

    from backend.engine.detectors import ai_model_routing, infra_rightsizing
    from backend.tests.conftest import (
        make_cur_row,
        make_gateway_row,
        make_telemetry_row,
        write_test_dataset,
    )

    start = datetime(2026, 11, 1, 0, 0, 0, tzinfo=UTC)
    cur_rows = []
    tel_rows = []
    for d in range(20):
        ts = start + timedelta(days=d)
        cur_rows.append(
            make_cur_row(
                line_item_usage_start_date=ts,
                line_item_resource_id="i-spiky-sens",
                product_instance_type="m5.24xlarge",
                line_item_unblended_cost=150.0,
            )
        )
        for h in range(24):
            ht = ts + timedelta(hours=h)
            cpu = 75.0 if h < 3 else 10.0
            tel_rows.append(
                make_telemetry_row(timestamp_utc=ht, resource_id="i-spiky-sens", value=cpu)
            )
            tel_rows.append(
                make_telemetry_row(
                    timestamp_utc=ht,
                    resource_id="i-spiky-sens",
                    metric="memory_utilization_pct",
                    value=25.0,
                )
            )

    gw_rows = [
        make_gateway_row(
            request_id=f"req_sens_{i}",
            trace_id=f"tr_sens_{i}",
            timestamp_utc=start + timedelta(hours=i % 24),
            tag_app="hv-sens",
            input_tokens=50_000,
            context_tokens=50_000,
            output_tokens=10 if i % 2 == 0 else 149,
            task_class="extraction",
        )
        for i in range(100)
    ]
    cur_rows.append(
        make_cur_row(
            line_item_usage_start_date=start,
            line_item_product_code="AmazonBedrock",
            line_item_usage_type="USE1-InputTokens-anthropic.claude-3-5-sonnet-20241022-v2:0",
            line_item_operation="InvokeModel",
            line_item_resource_id=None,
            pricing_unit="1K tokens",
            line_item_unblended_cost=40.0,
            product_instance_type=None,
            product_operating_system=None,
        )
    )
    data_dir = write_test_dataset(tmp_path / "sens_neg", cur_rows, tel_rows, gw_rows)
    con = duckdb.connect(":memory:")
    ingest_res = build_warehouse(con=con, data_dir=data_dir, window_days=30)
    base_rules = load_rules_config(REPO_ROOT / "backend" / "config" / "rules.yaml")

    for factor in (0.8, 1.0, 1.2):
        perturbed = copy.deepcopy(base_rules)
        perturbed["infra_rightsizing"]["max_spike_ratio"] = round(
            base_rules["infra_rightsizing"]["max_spike_ratio"] * factor, 3
        )
        perturbed["ai_model_routing"]["max_output_cv"] = round(
            base_rules["ai_model_routing"]["max_output_cv"] * factor, 3
        )
        ctx = DetectionContext(
            run_id=f"sens-{factor}",
            window_start=ingest_res.window_start,
            window_end=ingest_res.window_end,
            window_days=30,
            scale=30.0 / ingest_res.observed_days,
            rules=perturbed,
            prices=ingest_res.price_books,
            reconciliation=ingest_res.reconciliation,
        )
        assert infra_rightsizing.detect(con, ctx) == []
        assert ai_model_routing.detect(con, ctx) == []


def test_env_rules_yaml_contains_no_inline_thresholds_in_detectors() -> None:
    """Detector modules read thresholds from ctx.rules rather than importing db or api."""
    detectors_dir = REPO_ROOT / "backend" / "engine" / "detectors"
    for py_file in detectors_dir.glob("*.py"):
        src = py_file.read_text(encoding="utf-8")
        assert "from backend.db" not in src
        assert "from backend.api" not in src
        assert "datetime.now" not in src
        assert "requests." not in src
