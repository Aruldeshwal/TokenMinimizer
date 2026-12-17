"""Orchestration service for ingestion, recommendation upsert, decisions, and summaries."""

from __future__ import annotations

import csv
import json
import logging
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config.settings import settings
from backend.db.models import DecisionAudit, IngestionRun, Recommendation
from backend.engine.detectors.base import (
    DetectionContext,
    RecommendationCreate,
    _build_registry,
    get_enabled_rules,
    load_rules_config,
)
from backend.engine.ingest import build_warehouse
from backend.engine.scoring import (
    SpendTotals,
    aggregate_kpis,
    compute_priority,
    resolve_basis,
    round_half_up,
    sort_recommendations,
)
from backend.engine.upload import (
    UploadValidationError,
    stage_uploaded_dataset,
    validate_dataset_id,
)
from backend.schemas.decision import DecisionRequest, DecisionResponse
from backend.schemas.recommendation import (
    AuditSummaryItem,
    AuditTrailItem,
    AuditTrailResponse,
    RecommendationDetailResponse,
    RecommendationItem,
    RecommendationListResponse,
    ReferenceModelItem,
    ReferenceModelsResponse,
    ReferenceRulesResponse,
)
from backend.schemas.summary import (
    DataQualityBlock,
    IngestRunResponse,
    IngestUploadResponse,
    RecommendationCountsBlock,
    ReconciliationByModelItem,
    ReconciliationDetailResponse,
    ReconciliationSummaryBlock,
    ReconciliationWarningItem,
    RecordsProcessedBlock,
    RuleSavingsItem,
    ServiceSpendItem,
    ShadowSpendItem,
    SummaryResponse,
    WindowSummary,
)

logger = logging.getLogger(__name__)
REPO_ROOT = Path(__file__).resolve().parents[2]
_INGEST_LOCK = threading.Lock()
_STALE_LOCK_MINUTES = 15


class NotFoundError(LookupError):
    """Raised when a requested recommendation does not exist."""


class RunInProgressError(RuntimeError):
    """Raised when a concurrent ingestion run holds the run lock."""


class ResolvedRecommendationError(RuntimeError):
    """Raised when a decision is attempted on a resolved recommendation."""


class ValidationServiceError(ValueError):
    """Raised when request arguments fail domain validation (e.g. unknown rule ID)."""


def resolve_data_dir(override: Path | None = None) -> Path:
    """Resolve the data directory consistently from repo root or backend/."""
    if override is not None:
        return override.resolve()
    if settings.DATA_DIR.as_posix() == "data":
        return REPO_ROOT / "data"
    return settings.DATA_DIR.resolve()


def resolve_upload_root(override: Path | None = None) -> Path:
    """Return root directory where user-uploaded datasets are staged."""
    if override is not None:
        return override.resolve()
    return (REPO_ROOT / "state" / "uploads").resolve()


def resolve_uploaded_dataset_dir(dataset_id: str, upload_root: Path | None = None) -> Path:
    """Validate and resolve a previously uploaded dataset directory."""
    try:
        cleaned = validate_dataset_id(dataset_id)
    except UploadValidationError as exc:
        raise ValidationServiceError(str(exc)) from exc
    target = resolve_upload_root(upload_root) / cleaned
    if not target.is_dir():
        raise ValidationServiceError(f"Uploaded dataset '{cleaned}' was not found.")
    return target


def run_upload_ingestion(
    session: Session,
    uploads: dict[str, tuple[str, bytes]],
    dataset_id: str | None = None,
    rules_path: Path | None = None,
    window_days: int | None = None,
    rule_filter: list[str] | None = None,
    dry_run: bool = False,
    upload_root: Path | None = None,
    base_data_dir: Path | None = None,
) -> IngestUploadResponse:
    """Stage uploaded files, validate schemas/privacy, and run ingestion pipeline."""
    if window_days is not None and not (14 <= window_days <= 365):
        raise ValidationServiceError("window_days must be between 14 and 365.")
    try:
        resolved_id, dataset_dir = stage_uploaded_dataset(
            uploads=uploads,
            upload_root=resolve_upload_root(upload_root),
            fallback_data_dir=resolve_data_dir(base_data_dir),
            dataset_id=dataset_id,
        )
    except UploadValidationError as exc:
        raise ValidationServiceError(str(exc)) from exc

    run_res = run_ingestion(
        session=session,
        data_dir=dataset_dir,
        rules_path=rules_path,
        window_days=window_days,
        rule_filter=rule_filter,
        dry_run=dry_run,
    )
    return IngestUploadResponse(
        **run_res.model_dump(),
        dataset_id=resolved_id,
        uploaded_slots=sorted(uploads.keys()),
    )


def resolve_rules_path(override: Path | None = None) -> Path:
    """Resolve rules.yaml consistently from repo root or backend/."""
    if override is not None:
        return override.resolve()
    if settings.RULES_CONFIG.as_posix() in ("config/rules.yaml", "./config/rules.yaml"):
        return REPO_ROOT / "backend" / "config" / "rules.yaml"
    return settings.RULES_CONFIG.resolve()


def to_utc_iso(dt: datetime) -> str:
    """Format a datetime as UTC ISO-8601 with trailing Z."""
    dt = dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _compute_spend_by_service(
    con: duckdb.DuckDBPyConnection,
    scale: float,
) -> list[dict[str, Any]]:
    """Aggregate infra and attributed AI spend per service_name from DuckDB marts."""
    rows = con.execute(
        """
        WITH infra AS (
            SELECT
                tag_app AS service_name,
                SUM(effective_cost) AS infra_spend
            FROM stg_cur
            WHERE NOT is_ai
            GROUP BY tag_app
        ),
        ai_attr AS (
            SELECT
                tag_app AS service_name,
                SUM(attributed_cost_usd) AS ai_spend
            FROM mart_attribution_daily
            GROUP BY tag_app
        ),
        ai_shadow AS (
            SELECT
                'unattributed' AS service_name,
                COALESCE(SUM(shadow_spend_usd), 0.0) AS shadow_spend
            FROM mart_reconciliation_daily
        ),
        all_services AS (
            SELECT service_name FROM infra
            UNION
            SELECT service_name FROM ai_attr
            UNION
            SELECT service_name FROM ai_shadow WHERE shadow_spend > 0.0
        )
        SELECT
            s.service_name,
            COALESCE(i.infra_spend, 0.0) AS infra_spend,
            COALESCE(a.ai_spend, 0.0)
                + CASE
                    WHEN s.service_name = 'unattributed' THEN COALESCE(sh.shadow_spend, 0.0)
                    ELSE 0.0
                  END AS ai_spend
        FROM all_services AS s
        LEFT JOIN infra AS i ON s.service_name = i.service_name
        LEFT JOIN ai_attr AS a ON s.service_name = a.service_name
        LEFT JOIN ai_shadow AS sh ON s.service_name = sh.service_name
        ORDER BY (infra_spend + ai_spend) DESC, s.service_name ASC
        """
    ).fetchall()

    return [
        {
            "service_name": svc,
            "infra_spend": round_half_up(float(infra_val) * scale, 2),
            "ai_spend": round_half_up(float(ai_val) * scale, 2),
        }
        for svc, infra_val, ai_val in rows
    ]


def _rec_model_to_schema(rec: Recommendation) -> RecommendationItem:
    """Map an ORM Recommendation row to RecommendationItem."""
    return RecommendationItem(
        id=rec.id,
        category=rec.category,  # type: ignore[arg-type]
        rule_type=rec.rule_type,
        service_name=rec.service_name,
        resource_identifier=rec.resource_identifier,
        title=rec.title,
        estimated_monthly_savings=round_half_up(float(rec.estimated_monthly_savings), 2),
        performance_impact=rec.performance_impact,  # type: ignore[arg-type]
        impact_summary=rec.impact_summary,
        confidence_score=int(rec.confidence_score),
        priority_score=round_half_up(float(rec.priority_score), 2),
        status=rec.status,  # type: ignore[arg-type]
        basis=rec.basis,
        rationale=rec.rationale,
        evidence=json.loads(rec.evidence_json),
        created_at=to_utc_iso(rec.created_at),
        updated_at=to_utc_iso(rec.updated_at),
    )


def _upsert_recommendations(
    session: Session,
    generated: list[RecommendationCreate],
    run_id: str,
    now: datetime,
) -> tuple[int, int]:
    """Upsert generated recommendations and mark unseen active items resolved."""
    existing_map: dict[str, Recommendation] = {
        row.id: row for row in session.scalars(select(Recommendation)).all()
    }
    seen_ids: set[str] = set()

    for rec in generated:
        seen_ids.add(rec.id)
        savings_r = round_half_up(rec.estimated_monthly_savings, 2)
        priority_r = compute_priority(savings_r, rec.confidence_score, rec.performance_impact)
        evidence_str = json.dumps(rec.evidence, sort_keys=True)

        existing = existing_map.get(rec.id)
        if existing is None:
            session.add(
                Recommendation(
                    id=rec.id,
                    rule_type=rec.rule_type,
                    category=rec.category,
                    service_name=rec.service_name,
                    resource_identifier=rec.resource_identifier,
                    title=rec.title,
                    rationale=rec.rationale,
                    estimated_monthly_savings=savings_r,
                    performance_impact=rec.performance_impact,
                    impact_summary=rec.impact_summary,
                    confidence_score=rec.confidence_score,
                    priority_score=priority_r,
                    status="pending",
                    previous_status=None,
                    basis=rec.basis,
                    evidence_json=evidence_str,
                    first_seen_run_id=run_id,
                    last_seen_run_id=run_id,
                    created_at=now,
                    updated_at=now,
                )
            )
        else:
            # Refresh metrics while preserving status, basis, and audit rows
            existing.title = rec.title
            existing.rationale = rec.rationale
            existing.estimated_monthly_savings = savings_r
            existing.performance_impact = rec.performance_impact
            existing.impact_summary = rec.impact_summary
            existing.confidence_score = rec.confidence_score
            existing.priority_score = priority_r
            existing.evidence_json = evidence_str
            existing.last_seen_run_id = run_id
            existing.updated_at = now
            if existing.status == "resolved":
                existing.status = existing.previous_status or "pending"
                existing.previous_status = None

    resolved_count = 0
    for rec_id, active in existing_map.items():
        if rec_id not in seen_ids and active.status != "resolved":
            active.previous_status = active.status
            active.status = "resolved"
            active.updated_at = now
            resolved_count += 1

    return len(generated), resolved_count


def run_ingestion(
    session: Session,
    data_dir: Path | None = None,
    rules_path: Path | None = None,
    window_days: int | None = None,
    rule_filter: list[str] | None = None,
    dry_run: bool = False,
) -> IngestRunResponse:
    """Execute warehouse ingestion, run detectors, and atomically persist state."""
    eff_rules_path = resolve_rules_path(rules_path)
    rules_cfg = load_rules_config(eff_rules_path)
    all_rule_ids = set(_build_registry().keys())

    if rule_filter is not None:
        unknown = [r for r in rule_filter if r not in all_rule_ids]
        if unknown:
            raise ValidationServiceError(f"Unknown rule IDs: {', '.join(unknown)}")

    if not _INGEST_LOCK.acquire(blocking=False):
        raise RunInProgressError("An ingestion run is already in progress.")

    run_id = str(uuid.uuid4())
    now = datetime.now(UTC)
    run_row_created = False

    try:
        # Check DB-level stale or active running state
        active_runs = session.scalars(
            select(IngestionRun).where(IngestionRun.status == "running")
        ).all()
        stale_cutoff = now - timedelta(minutes=_STALE_LOCK_MINUTES)
        for ar in active_runs:
            started = ar.started_at
            if started.tzinfo is None:
                started = started.replace(tzinfo=UTC)
            if started > stale_cutoff:
                raise RunInProgressError("An ingestion run is already in progress.")
            ar.status = "failed"
            ar.finished_at = now
            ar.error_message = "Stale run lock reclaimed after timeout."

        if not dry_run:
            session.add(
                IngestionRun(
                    run_id=run_id,
                    started_at=now,
                    status="running",
                    records_processed_json="{}",
                    recommendations_generated=0,
                    reconciliation_json="{}",
                )
            )
            session.commit()
            run_row_created = True
        elif active_runs:
            session.commit()

        eff_data_dir = resolve_data_dir(data_dir)
        eff_window_days = int(window_days or rules_cfg.get("window_days", settings.WINDOW_DAYS))

        con = duckdb.connect(":memory:")
        try:
            ingest_res = build_warehouse(
                con=con, data_dir=eff_data_dir, window_days=eff_window_days
            )
            scale = 30.0 / max(1, ingest_res.observed_days)

            ctx = DetectionContext(
                run_id=run_id,
                window_start=ingest_res.window_start,
                window_end=ingest_res.window_end,
                window_days=eff_window_days,
                scale=scale,
                rules=rules_cfg,
                prices=ingest_res.price_books,
                reconciliation=ingest_res.reconciliation,
            )

            enabled_rules = get_enabled_rules(rules_cfg)
            if rule_filter is not None:
                filter_set = set(rule_filter)
                enabled_rules = {k: v for k, v in enabled_rules.items() if k in filter_set}

            generated: list[RecommendationCreate] = []
            for rule_type, detect_fn in enabled_rules.items():
                t_rule = time.perf_counter()
                found = detect_fn(con, ctx)
                generated.extend(found)
                logger.info(
                    "detector.completed",
                    extra={
                        "run_id": run_id,
                        "rule_type": rule_type,
                        "count": len(found),
                        "duration_ms": int((time.perf_counter() - t_rule) * 1000),
                    },
                )

            generated = resolve_basis(generated)
            spend_by_service = _compute_spend_by_service(con, scale=scale)
        finally:
            con.close()

        finished_at = datetime.now(UTC)
        window_block = WindowSummary(
            start=to_utc_iso(ingest_res.window_start),
            end=to_utc_iso(ingest_res.window_end),
            days=eff_window_days,
        )
        rec_summary_block = ReconciliationSummaryBlock(
            cur_ai_spend=ingest_res.reconciliation.cur_ai_spend,
            gateway_computed_spend=ingest_res.reconciliation.gateway_computed_spend,
            attributed_ai_spend=ingest_res.reconciliation.attributed_ai_spend,
            shadow_ai_spend=ingest_res.reconciliation.shadow_ai_spend,
            drift_usd=ingest_res.reconciliation.drift_usd,
            drift_pct=ingest_res.reconciliation.drift_pct,
            quality=ingest_res.reconciliation.quality,
            warning_count=ingest_res.reconciliation.warning_count,
        )
        dq_block = DataQualityBlock(
            quarantined_cur_rows=ingest_res.data_quality.quarantined_cur_rows,
            unpriced_requests=ingest_res.data_quality.unpriced_requests,
            unattributed_gateway_rows=ingest_res.data_quality.unattributed_gateway_rows,
            insufficient_history_resources=ingest_res.data_quality.insufficient_history_resources,
            orphan_telemetry_resources=ingest_res.data_quality.orphan_telemetry_resources,
            untagged_cur_spend_usd=ingest_res.data_quality.untagged_cur_spend_usd,
        )

        if dry_run:
            total_pot = round_half_up(sum(r.estimated_monthly_savings for r in generated), 2)
            return IngestRunResponse(
                run_id=run_id,
                status="completed",
                window=window_block,
                duration_ms=ingest_res.duration_ms,
                records_processed=RecordsProcessedBlock(
                    cur_rows=ingest_res.records_processed.cur_rows,
                    telemetry_rows=ingest_res.records_processed.telemetry_rows,
                    ai_gateway_rows=ingest_res.records_processed.ai_gateway_rows,
                ),
                recommendations_generated=len(generated),
                recommendations_resolved=0,
                total_potential_monthly_savings=total_pot,
                reconciliation=rec_summary_block,
                data_quality=dq_block,
            )

        gen_count, resolved_count = _upsert_recommendations(session, generated, run_id, finished_at)
        session.flush()
        active_recs = session.scalars(
            select(Recommendation).where(Recommendation.status != "resolved")
        ).all()
        total_potential = round_half_up(
            sum(float(r.estimated_monthly_savings) for r in active_recs), 2
        )

        run_row = session.get(IngestionRun, run_id)
        if run_row is not None:
            run_row.status = "completed"
            run_row.finished_at = finished_at
            run_row.records_processed_json = ingest_res.records_processed.model_dump_json()
            run_row.recommendations_generated = gen_count
            run_row.reconciliation_json = json.dumps(
                {
                    "window": window_block.model_dump(),
                    "spend": {
                        "infra_spend": round_half_up(ingest_res.infra_spend * scale, 2),
                        "ai_spend": round_half_up(ingest_res.ai_spend * scale, 2),
                        "total_monthly_spend": round_half_up(ingest_res.total_spend * scale, 2),
                        "spend_by_service": spend_by_service,
                    },
                    "reconciliation": ingest_res.reconciliation.model_dump(),
                    "data_quality": dq_block.model_dump(),
                }
            )
        session.commit()

        return IngestRunResponse(
            run_id=run_id,
            status="completed",
            window=window_block,
            duration_ms=ingest_res.duration_ms,
            records_processed=RecordsProcessedBlock(
                cur_rows=ingest_res.records_processed.cur_rows,
                telemetry_rows=ingest_res.records_processed.telemetry_rows,
                ai_gateway_rows=ingest_res.records_processed.ai_gateway_rows,
            ),
            recommendations_generated=gen_count,
            recommendations_resolved=resolved_count,
            total_potential_monthly_savings=total_potential,
            reconciliation=rec_summary_block,
            data_quality=dq_block,
        )
    except RunInProgressError:
        raise
    except Exception as exc:
        session.rollback()
        if run_row_created:
            failed_row = session.get(IngestionRun, run_id)
            if failed_row is not None:
                failed_row.status = "failed"
                failed_row.finished_at = datetime.now(UTC)
                failed_row.error_message = str(exc)
                session.commit()
        raise
    finally:
        _INGEST_LOCK.release()


def _latest_completed_run(session: Session) -> IngestionRun | None:
    """Return the most recent completed IngestionRun row, or None."""
    return session.scalars(
        select(IngestionRun)
        .where(IngestionRun.status == "completed")
        .order_by(IngestionRun.finished_at.desc(), IngestionRun.started_at.desc())
    ).first()


def get_summary(session: Session) -> SummaryResponse:
    """Build the executive KPI summary response from persisted DB state."""
    latest = _latest_completed_run(session)
    recs = session.scalars(select(Recommendation)).all()

    if latest is None:
        empty_window = WindowSummary(
            start="2026-11-01T00:00:00Z",
            end="2026-11-30T23:59:59Z",
            days=settings.WINDOW_DAYS,
        )
        empty_rec = ReconciliationSummaryBlock(
            cur_ai_spend=0.0,
            gateway_computed_spend=0.0,
            attributed_ai_spend=0.0,
            shadow_ai_spend=0.0,
            drift_usd=0.0,
            drift_pct=0.0,
            quality="ok",
            warning_count=0,
        )
        return SummaryResponse(
            window=empty_window,
            total_monthly_spend=0.0,
            infra_spend=0.0,
            ai_spend=0.0,
            potential_monthly_savings=0.0,
            accepted_monthly_savings=0.0,
            savings_pct_of_spend=0.0,
            ai_waste_usd=0.0,
            ai_waste_percentage=0.0,
            recommendation_counts=RecommendationCountsBlock(
                pending=0, accepted=0, rejected=0, resolved=0
            ),
            spend_by_service=[],
            savings_by_rule=[],
            reconciliation=empty_rec,
            last_run_at=None,
        )

    blob = json.loads(latest.reconciliation_json)
    window_block = WindowSummary(**blob["window"])
    spend_blob = blob["spend"]
    rec_blob = blob["reconciliation"]

    kpis = aggregate_kpis(
        recs,
        SpendTotals(
            infra_spend=float(spend_blob["infra_spend"]),
            ai_spend=float(spend_blob["ai_spend"]),
            total_monthly_spend=float(spend_blob["total_monthly_spend"]),
        ),
    )

    by_rule_acc: dict[tuple[str, str], float] = {}
    for r in recs:
        if r.status == "resolved":
            continue
        key = (r.rule_type, r.category)
        by_rule_acc[key] = by_rule_acc.get(key, 0.0) + float(r.estimated_monthly_savings)

    savings_by_rule = [
        RuleSavingsItem(
            rule_type=rule_type,
            category=cat,  # type: ignore[arg-type]
            savings=round_half_up(total, 2),
        )
        for (rule_type, cat), total in sorted(
            by_rule_acc.items(), key=lambda kv: (-kv[1], kv[0][0])
        )
    ]

    spend_by_service = [ServiceSpendItem(**item) for item in spend_blob.get("spend_by_service", [])]
    reconciliation_block = ReconciliationSummaryBlock(
        cur_ai_spend=rec_blob["cur_ai_spend"],
        gateway_computed_spend=rec_blob["gateway_computed_spend"],
        attributed_ai_spend=rec_blob["attributed_ai_spend"],
        shadow_ai_spend=rec_blob["shadow_ai_spend"],
        drift_usd=rec_blob["drift_usd"],
        drift_pct=rec_blob["drift_pct"],
        quality=rec_blob["quality"],
        warning_count=rec_blob["warning_count"],
    )

    return SummaryResponse(
        window=window_block,
        total_monthly_spend=kpis.total_monthly_spend,
        infra_spend=kpis.infra_spend,
        ai_spend=kpis.ai_spend,
        potential_monthly_savings=kpis.potential_monthly_savings,
        accepted_monthly_savings=kpis.accepted_monthly_savings,
        savings_pct_of_spend=kpis.savings_pct_of_spend,
        ai_waste_usd=kpis.ai_waste_usd,
        ai_waste_percentage=kpis.ai_waste_percentage,
        recommendation_counts=RecommendationCountsBlock(
            pending=kpis.recommendation_counts.pending,
            accepted=kpis.recommendation_counts.accepted,
            rejected=kpis.recommendation_counts.rejected,
            resolved=kpis.recommendation_counts.resolved,
        ),
        spend_by_service=spend_by_service,
        savings_by_rule=savings_by_rule,
        reconciliation=reconciliation_block,
        last_run_at=to_utc_iso(latest.finished_at or latest.started_at),
    )


def list_recommendations(
    session: Session,
    category: str | None = None,
    status: str | None = None,
    impact: str | None = None,
    service: str | None = None,
    rule_type: str | None = None,
    sort: str = "priority",
    limit: int = 200,
) -> RecommendationListResponse:
    """Query, filter, and deterministically sort persisted recommendations."""
    stmt = select(Recommendation)
    if category is not None:
        stmt = stmt.where(Recommendation.category == category)
    if status is not None and status != "all":
        stmt = stmt.where(Recommendation.status == status)
    if impact is not None:
        stmt = stmt.where(Recommendation.performance_impact == impact)
    if rule_type is not None:
        stmt = stmt.where(Recommendation.rule_type == rule_type)

    rows = list(session.scalars(stmt).all())
    if service:
        needle = service.lower()
        rows = [r for r in rows if needle in r.service_name.lower()]

    ordered = sort_recommendations(rows, sort_by=sort)
    total = len(ordered)
    items = [_rec_model_to_schema(r) for r in ordered[:limit]]
    return RecommendationListResponse(total=total, items=items)


def get_recommendation_detail(session: Session, rec_id: str) -> RecommendationDetailResponse:
    """Return a single recommendation with its audit trail and run provenance."""
    rec = session.get(Recommendation, rec_id)
    if rec is None:
        raise NotFoundError(f"Recommendation {rec_id} not found.")

    base = _rec_model_to_schema(rec)
    audit = [
        AuditSummaryItem(
            decision=entry.decision,  # type: ignore[arg-type]
            owner=entry.owner,
            note=entry.note,
            created_at=to_utc_iso(entry.created_at),
        )
        for entry in rec.audit_entries
    ]
    return RecommendationDetailResponse(
        **base.model_dump(),
        audit=audit,
        first_seen_run_id=rec.first_seen_run_id,
        last_seen_run_id=rec.last_seen_run_id,
    )


def decide_recommendation(
    session: Session,
    rec_id: str,
    req: DecisionRequest,
) -> DecisionResponse:
    """Apply an accept/reject decision with idempotency and append-only audit snapshot."""
    rec = session.get(Recommendation, rec_id)
    if rec is None:
        raise NotFoundError(f"Recommendation {rec_id} not found.")
    if rec.status == "resolved":
        raise ResolvedRecommendationError("Resolved recommendations cannot be decided.")

    latest_audit = rec.audit_entries[-1] if rec.audit_entries else None
    norm_note = req.note
    is_idempotent = (
        rec.status == req.decision
        and latest_audit is not None
        and (latest_audit.note or "") == (norm_note or "")
    )

    if not is_idempotent:
        now = datetime.now(UTC)
        snapshot = {
            "estimated_monthly_savings": round_half_up(float(rec.estimated_monthly_savings), 2),
            "confidence_score": int(rec.confidence_score),
            "priority_score": round_half_up(float(rec.priority_score), 2),
            "status": rec.status,
            "basis": rec.basis,
        }
        rec.status = req.decision
        rec.updated_at = now
        session.add(
            DecisionAudit(
                recommendation_id=rec.id,
                decision=req.decision,
                owner=req.owner,
                note=norm_note,
                recommendation_snapshot_json=json.dumps(snapshot, sort_keys=True),
                created_at=now,
            )
        )
        session.commit()
        session.refresh(rec)

    accepted_rows = session.scalars(
        select(Recommendation).where(Recommendation.status == "accepted")
    ).all()
    accepted_total = round_half_up(
        sum(float(r.estimated_monthly_savings) for r in accepted_rows), 2
    )

    return DecisionResponse(
        id=rec.id,
        status=rec.status,  # type: ignore[arg-type]
        owner=req.owner,
        note=norm_note,
        updated_at=to_utc_iso(rec.updated_at),
        accepted_monthly_savings=accepted_total,
    )


def get_recommendation_audit(session: Session, rec_id: str) -> AuditTrailResponse:
    """Return chronological append-only audit entries for a recommendation."""
    rec = session.get(Recommendation, rec_id)
    if rec is None:
        raise NotFoundError(f"Recommendation {rec_id} not found.")

    items = [
        AuditTrailItem(
            decision=entry.decision,  # type: ignore[arg-type]
            owner=entry.owner,
            note=entry.note,
            recommendation_snapshot=json.loads(entry.recommendation_snapshot_json),
            created_at=to_utc_iso(entry.created_at),
        )
        for entry in rec.audit_entries
    ]
    return AuditTrailResponse(items=items)


def get_reconciliation(
    session: Session,
    quality: str | None = None,
    limit: int = 50,
) -> ReconciliationDetailResponse:
    """Return account-wide reconciliation summary, warnings, model breakdown, and shadow spend."""
    latest = _latest_completed_run(session)
    if latest is None:
        return ReconciliationDetailResponse(
            summary=ReconciliationSummaryBlock(
                cur_ai_spend=0.0,
                gateway_computed_spend=0.0,
                attributed_ai_spend=0.0,
                shadow_ai_spend=0.0,
                drift_usd=0.0,
                drift_pct=0.0,
                quality="ok",
                warning_count=0,
            ),
            warnings=[],
            by_model=[],
            shadow_spend=[],
        )

    rec_blob = json.loads(latest.reconciliation_json)["reconciliation"]
    by_model = [ReconciliationByModelItem(**m) for m in rec_blob.get("by_model", [])]
    if quality is not None:
        by_model = [m for m in by_model if m.quality == quality]

    return ReconciliationDetailResponse(
        summary=ReconciliationSummaryBlock(
            cur_ai_spend=rec_blob["cur_ai_spend"],
            gateway_computed_spend=rec_blob["gateway_computed_spend"],
            attributed_ai_spend=rec_blob["attributed_ai_spend"],
            shadow_ai_spend=rec_blob["shadow_ai_spend"],
            drift_usd=rec_blob["drift_usd"],
            drift_pct=rec_blob["drift_pct"],
            quality=rec_blob["quality"],
            warning_count=rec_blob["warning_count"],
        ),
        warnings=[ReconciliationWarningItem(**w) for w in rec_blob.get("warnings", [])],
        by_model=by_model[:limit],
        shadow_spend=[ShadowSpendItem(**s) for s in rec_blob.get("shadow_spend", [])],
    )


def get_reference_models(data_dir: Path | None = None) -> ReferenceModelsResponse:
    """Load and return model pricing entries from data/reference/model_pricing.csv."""
    path = resolve_data_dir(data_dir) / "reference" / "model_pricing.csv"
    if not path.is_file():
        return ReferenceModelsResponse(items=[])
    items: list[ReferenceModelItem] = []
    with path.open("r", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            items.append(
                ReferenceModelItem(
                    model_id=row["model_id"],
                    display_name=row["display_name"],
                    family=row["family"],
                    tier=row["tier"],
                    input_usd_per_1k=float(row["input_usd_per_1k"]),
                    output_usd_per_1k=float(row["output_usd_per_1k"]),
                    cache_read_usd_per_1k=float(row["cache_read_usd_per_1k"]),
                    cache_write_usd_per_1k=float(row["cache_write_usd_per_1k"]),
                    supports_prompt_cache=row["supports_prompt_cache"].strip().lower() == "true",
                    supports_batch=row["supports_batch"].strip().lower() == "true",
                    context_window_tokens=int(row["context_window_tokens"]),
                    provisioned_mu_usd_month=(
                        float(row["provisioned_mu_usd_month"])
                        if row.get("provisioned_mu_usd_month")
                        else None
                    ),
                    mu_tokens_per_min=(
                        int(float(row["mu_tokens_per_min"]))
                        if row.get("mu_tokens_per_min")
                        else None
                    ),
                )
            )
    return ReferenceModelsResponse(items=items)


def get_reference_rules(rules_path: Path | None = None) -> ReferenceRulesResponse:
    """Return effective read-only thresholds from rules.yaml."""
    cfg = load_rules_config(resolve_rules_path(rules_path))
    return ReferenceRulesResponse(
        window_days=int(cfg.get("window_days", 30)),
        min_observation_days=int(cfg.get("min_observation_days", 14)),
        max_recommendations_per_rule=int(cfg.get("max_recommendations_per_rule", 25)),
        rules=cfg,
    )
