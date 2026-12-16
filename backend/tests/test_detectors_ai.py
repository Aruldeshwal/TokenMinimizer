"""Unit and reference tests for AI spend optimization detectors (R6-R11)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import duckdb

from backend.engine.detectors import (
    ai_batch_offload,
    ai_context_trimming,
    ai_model_routing,
    ai_prompt_caching,
    ai_provisioned_throughput,
    ai_retry_loop_waste,
)
from backend.engine.detectors.base import DetectionContext, get_enabled_rules, load_rules_config
from backend.engine.ingest import build_warehouse
from backend.engine.scoring import compute_priority, resolve_basis, sort_recommendations
from backend.tests.conftest import (
    REPO_ROOT,
    copy_reference_dataset,
    make_cur_row,
    make_gateway_row,
    write_test_dataset,
)

SONNET_ID = "anthropic.claude-3-5-sonnet-20241022-v2:0"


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


def test_p0_ai_detectors_match_reference_dataset_targets(tmp_path: Path) -> None:
    """All four P0 AI detectors match reference targets with zero spurious items."""
    data_dir = copy_reference_dataset(tmp_path / "ref_data")
    con = duckdb.connect(":memory:")
    ingest_res = build_warehouse(con=con, data_dir=data_dir, window_days=30)
    ctx = _ctx_from_ingest(ingest_res)

    cache_recs = ai_prompt_caching.detect(con, ctx)
    assert len(cache_recs) == 1
    assert cache_recs[0].service_name == "rag-support-bot"
    assert abs(cache_recs[0].estimated_monthly_savings - 4820.50) <= 4820.50 * 0.05
    assert abs(cache_recs[0].confidence_score - 92) <= 3
    assert cache_recs[0].performance_impact == "low"

    retry_recs = ai_retry_loop_waste.detect(con, ctx)
    assert len(retry_recs) == 1
    assert retry_recs[0].service_name == "rag-support-bot"
    assert abs(retry_recs[0].estimated_monthly_savings - 2464.30) <= 2464.30 * 0.05
    assert abs(retry_recs[0].confidence_score - 88) <= 3
    assert retry_recs[0].performance_impact == "low"

    trim_recs = ai_context_trimming.detect(con, ctx)
    assert len(trim_recs) == 1
    assert trim_recs[0].service_name == "rag-support-bot"
    assert abs(trim_recs[0].estimated_monthly_savings - 790.00) <= 790.00 * 0.05
    assert abs(trim_recs[0].confidence_score - 68) <= 3
    assert trim_recs[0].performance_impact == "medium"

    route_recs = sorted(ai_model_routing.detect(con, ctx), key=lambda r: r.service_name)
    assert len(route_recs) == 2
    doc_r, rag_r = route_recs[0], route_recs[1]
    assert doc_r.service_name == "doc-summarizer"
    assert abs(doc_r.estimated_monthly_savings - 2410.00) <= 2410.00 * 0.05
    assert abs(doc_r.confidence_score - 80) <= 3
    assert doc_r.performance_impact == "medium"

    assert rag_r.service_name == "rag-support-bot"
    assert abs(rag_r.estimated_monthly_savings - 610.00) <= 610.00 * 0.05
    assert abs(rag_r.confidence_score - 81) <= 3
    assert rag_r.performance_impact == "medium"


def test_prompt_caching_skips_short_prefix_and_already_cached_traffic(tmp_path: Path) -> None:
    """Prefixes <1024 tokens and workloads with >10% cache reads do not trigger caching."""
    start = datetime(2026, 11, 1, 0, 0, 0, tzinfo=UTC)
    gw_rows = []
    for i in range(200):
        day_ts = start + timedelta(days=i % 5, minutes=i * 5)
        # Short 700-token repeated prefix
        gw_rows.append(
            make_gateway_row(
                request_id=f"req_short_{i}",
                trace_id=f"tr_s_{i}",
                timestamp_utc=day_ts,
                tag_app="short-prefix-app",
                input_tokens=1000,
                prefix_tokens=700,
                context_tokens=300,
                prompt_prefix_hash="c" * 16,
                prompt_hash=f"{i:016x}",
            )
        )
        # Already well-cached 3000-token prefix (95% cache hits)
        cache_hit = 3000 if (i % 20) != 0 else 0
        gw_rows.append(
            make_gateway_row(
                request_id=f"req_cached_{i}",
                trace_id=f"tr_c_{i}",
                timestamp_utc=day_ts,
                tag_app="well-cached-app",
                input_tokens=50000,
                prefix_tokens=3000,
                context_tokens=47000,
                cache_read_tokens=cache_hit,
                prompt_prefix_hash="d" * 16,
                prompt_hash=f"f{i:015x}",
            )
        )

    cur_rows = [
        make_cur_row(
            line_item_usage_start_date=start,
            line_item_product_code="AmazonBedrock",
            line_item_usage_type=f"USE1-InputTokens-{SONNET_ID}",
            line_item_operation="InvokeModel",
            line_item_resource_id=None,
            pricing_unit="1K tokens",
            line_item_unblended_cost=50.0,
            product_instance_type=None,
            product_operating_system=None,
        )
    ]
    data_dir = write_test_dataset(tmp_path / "neg_cache", cur_rows, [], gw_rows)
    con = duckdb.connect(":memory:")
    ingest_res = build_warehouse(con=con, data_dir=data_dir, window_days=30)
    assert ai_prompt_caching.detect(con, _ctx_from_ingest(ingest_res)) == []


def test_model_routing_skips_large_outputs_and_high_variance(tmp_path: Path) -> None:
    """Large outputs (>150) and high output variance (CV >= 0.5) never trigger model routing."""
    start = datetime(2026, 11, 1, 0, 0, 0, tzinfo=UTC)
    gw_rows = []
    for i in range(100):
        ts = start + timedelta(hours=i % 24)
        # Large outputs (900 tokens)
        gw_rows.append(
            make_gateway_row(
                request_id=f"req_lg_{i}",
                trace_id=f"tr_lg_{i}",
                timestamp_utc=ts,
                tag_app="large-outputs-app",
                input_tokens=50000,
                context_tokens=50000,
                output_tokens=900,
                task_class="extraction",
            )
        )
        # High variance simple outputs (10 vs 149 tokens -> CV > 0.5)
        out_v = 10 if i % 2 == 0 else 149
        gw_rows.append(
            make_gateway_row(
                request_id=f"req_hv_{i}",
                trace_id=f"tr_hv_{i}",
                timestamp_utc=ts,
                tag_app="high-cv-app",
                input_tokens=50000,
                context_tokens=50000,
                output_tokens=out_v,
                task_class="extraction",
            )
        )

    cur_rows = [
        make_cur_row(
            line_item_usage_start_date=start,
            line_item_product_code="AmazonBedrock",
            line_item_usage_type=f"USE1-InputTokens-{SONNET_ID}",
            line_item_operation="InvokeModel",
            line_item_resource_id=None,
            pricing_unit="1K tokens",
            line_item_unblended_cost=40.0,
            product_instance_type=None,
            product_operating_system=None,
        )
    ]
    data_dir = write_test_dataset(tmp_path / "neg_route", cur_rows, [], gw_rows)
    con = duckdb.connect(":memory:")
    ingest_res = build_warehouse(con=con, data_dir=data_dir, window_days=30)
    assert ai_model_routing.detect(con, _ctx_from_ingest(ingest_res)) == []


def test_context_trimming_excludes_prefix_tokens_and_multistep_agents_are_not_retry_waste(
    tmp_path: Path,
) -> None:
    """Prefix tokens are excluded from trimming; distinct-prompt agent steps are not loops."""
    start = datetime(2026, 11, 1, 0, 0, 0, tzinfo=UTC)
    gw_rows = []
    for i in range(250):
        ts = start + timedelta(minutes=i * 10)
        # 50,000 prefix + 500 context -> context <= 2000 so trimming must not fire
        gw_rows.append(
            make_gateway_row(
                request_id=f"req_pf_{i}",
                trace_id="tr_agent_multistep" if i < 5 else f"tr_pf_{i}",
                timestamp_utc=ts if i >= 5 else start + timedelta(seconds=i * 2),
                tag_app="agent-app",
                input_tokens=50500,
                prefix_tokens=50000,
                context_tokens=500,
                output_tokens=100,
                agent_step_index=(i + 1) if i < 5 else 1,
                prompt_hash=f"{i:016x}",
            )
        )

    cur_rows = [
        make_cur_row(
            line_item_usage_start_date=start,
            line_item_product_code="AmazonBedrock",
            line_item_usage_type=f"USE1-InputTokens-{SONNET_ID}",
            line_item_operation="InvokeModel",
            line_item_resource_id=None,
            pricing_unit="1K tokens",
            line_item_unblended_cost=40.0,
            product_instance_type=None,
            product_operating_system=None,
        )
    ]
    data_dir = write_test_dataset(tmp_path / "neg_trim_retry", cur_rows, [], gw_rows)
    con = duckdb.connect(":memory:")
    ingest_res = build_warehouse(con=con, data_dir=data_dir, window_days=30)
    ctx = _ctx_from_ingest(ingest_res)
    assert ai_context_trimming.detect(con, ctx) == []
    assert ai_retry_loop_waste.detect(con, ctx) == []


def test_p1_ai_batch_and_provisioned_throughput_with_negative_controls(tmp_path: Path) -> None:
    """Batch offload and PT fire on reference targets and skip interactive/bursty fixtures."""
    data_dir = copy_reference_dataset(tmp_path / "ref_data")
    con = duckdb.connect(":memory:")
    ingest_res = build_warehouse(con=con, data_dir=data_dir, window_days=30)
    ctx = _ctx_from_ingest(ingest_res)

    batch_recs = ai_batch_offload.detect(con, ctx)
    assert len(batch_recs) == 1
    assert batch_recs[0].service_name == "doc-summarizer"
    assert abs(batch_recs[0].estimated_monthly_savings - 1270.00) <= 1270.00 * 0.05
    assert abs(batch_recs[0].confidence_score - 76) <= 3
    assert batch_recs[0].performance_impact == "medium"

    pt_recs = ai_provisioned_throughput.detect(con, ctx)
    assert len(pt_recs) == 1
    assert pt_recs[0].service_name == "rag-support-bot"
    assert abs(pt_recs[0].estimated_monthly_savings - 480.00) <= 480.00 * 0.05
    assert abs(pt_recs[0].confidence_score - 70) <= 3
    assert pt_recs[0].performance_impact == "medium"

    # Negative control: interactive-only and bursty hourly CV > 0.30
    start = datetime(2026, 11, 1, 0, 0, 0, tzinfo=UTC)
    gw_rows = []
    for h in range(550):
        ts = start + timedelta(hours=h)
        # Alternates wildly between 10k and 200k tokens/hr -> CV > 0.8
        in_tok = 200_000 if h % 5 == 0 else 10_000
        gw_rows.append(
            make_gateway_row(
                request_id=f"req_burst_{h}",
                trace_id=f"tr_burst_{h}",
                timestamp_utc=ts,
                tag_app="bursty-chat",
                input_tokens=in_tok,
                context_tokens=in_tok,
                output_tokens=100,
                traffic_class="interactive",
            )
        )
    cur_rows = [
        make_cur_row(
            line_item_usage_start_date=start,
            line_item_product_code="AmazonBedrock",
            line_item_usage_type=f"USE1-InputTokens-{SONNET_ID}",
            line_item_operation="InvokeModel",
            line_item_resource_id=None,
            pricing_unit="1K tokens",
            line_item_unblended_cost=200.0,
            product_instance_type=None,
            product_operating_system=None,
        )
    ]
    neg_dir = write_test_dataset(tmp_path / "neg_p1", cur_rows, [], gw_rows)
    con2 = duckdb.connect(":memory:")
    ingest2 = build_warehouse(con=con2, data_dir=neg_dir, window_days=30)
    ctx2 = _ctx_from_ingest(ingest2)
    assert ai_batch_offload.detect(con2, ctx2) == []
    assert ai_provisioned_throughput.detect(con2, ctx2) == []


def test_full_12_reference_recommendations_match_truth_table_and_invariants(tmp_path: Path) -> None:
    """Full run produces the exact 12 reference recommendations summing to $18,450 +-0.5%."""
    data_dir = copy_reference_dataset(tmp_path / "ref_data")
    con = duckdb.connect(":memory:")
    ingest_res = build_warehouse(con=con, data_dir=data_dir, window_days=30)
    ctx = _ctx_from_ingest(ingest_res)

    recs = []
    for fn in get_enabled_rules(ctx.rules).values():
        recs.extend(fn(con, ctx))
    recs = sort_recommendations(resolve_basis(recs), "priority")

    expected = [
        ("ai_prompt_caching", "rag-support-bot", SONNET_ID, 4820.50, 92, "low", 4434.86),
        ("ai_retry_loop_waste", "rag-support-bot", SONNET_ID, 2464.30, 88, "low", 2168.58),
        ("infra_schedule", "nightly-etl", "i-0c3d4e5f60718293a", 1735.70, 95, "low", 1648.92),
        ("ai_model_routing", "doc-summarizer", SONNET_ID, 2410.00, 80, "medium", 1542.40),
        (
            "infra_rightsizing",
            "checkout-api",
            "i-0a1c2b3d4e5f60001",
            1620.00,
            84,
            "medium",
            1088.64,
        ),
        ("infra_commitment", "account", "account:under_covered", 1240.00, 78, "low", 967.20),
        ("ai_batch_offload", "doc-summarizer", SONNET_ID, 1270.00, 76, "medium", 772.16),
        (
            "infra_family_migration",
            "checkout-api",
            "i-0b2d3c4e5f60718293",
            760.00,
            82,
            "low",
            623.20,
        ),
        ("ai_context_trimming", "rag-support-bot", SONNET_ID, 790.00, 68, "medium", 429.76),
        ("ai_model_routing", "rag-support-bot", SONNET_ID, 610.00, 81, "medium", 395.28),
        ("ai_provisioned_throughput", "rag-support-bot", SONNET_ID, 480.00, 70, "medium", 268.80),
        (
            "infra_consolidation",
            "nightly-etl",
            "c5-group-nightly-etl",
            249.50,
            74,
            "medium",
            147.70,
        ),
    ]

    assert len(recs) == 12
    total_savings = sum(r.estimated_monthly_savings for r in recs)
    assert abs(total_savings - 18450.00) <= 18450.00 * 0.005

    for rec, exp in zip(recs, expected, strict=True):
        rule_t, svc, res_id, exp_sav, exp_conf, exp_imp, exp_prio = exp
        assert (rec.rule_type, rec.service_name, rec.resource_identifier) == (rule_t, svc, res_id)
        assert abs(rec.estimated_monthly_savings - exp_sav) <= exp_sav * 0.05
        assert abs(rec.confidence_score - exp_conf) <= 3
        assert rec.performance_impact == exp_imp
        prio = compute_priority(
            rec.estimated_monthly_savings, rec.confidence_score, rec.performance_impact
        )
        assert abs(prio - exp_prio) <= exp_prio * 0.06
        assert rec.evidence
