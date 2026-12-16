"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { X } from "lucide-react";
import { ImpactBadge } from "@/components/ImpactBadge";
import { StatusPill } from "@/components/StatusPill";
import { ApiError, fetchRecommendationDetail, postDecision } from "@/lib/api";
import { buildBeforeAfterRows } from "@/lib/evidenceRows";
import {
  formatAuditDate,
  formatConfidence,
  formatCurrency,
  formatEvidenceKey,
  formatEvidenceValue,
} from "@/lib/format";
import type {
  DecisionResponse,
  RecommendationDetailResponse,
  RecommendationItem,
} from "@/types/finops";

interface TradeoffDrawerProps {
  recommendation: RecommendationItem | null;
  onClose: () => void;
  onDecisionSuccess: (res: DecisionResponse, rec: RecommendationItem) => Promise<void>;
  onErrorToast: (message: string) => void;
}

export function TradeoffDrawer({
  recommendation,
  onClose,
  onDecisionSuccess,
  onErrorToast,
}: TradeoffDrawerProps) {
  const [detail, setDetail] = useState<RecommendationDetailResponse | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [note, setNote] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [inlineError, setInlineError] = useState<string | null>(null);

  const closeBtnRef = useRef<HTMLButtonElement | null>(null);
  const drawerRef = useRef<HTMLDivElement | null>(null);
  const returnFocusRef = useRef<HTMLElement | null>(null);

  const recId = recommendation?.id ?? null;

  useEffect(() => {
    if (!recId) {
      setDetail(null);
      setNote("");
      setInlineError(null);
      return;
    }
    returnFocusRef.current = document.activeElement as HTMLElement | null;
    setInlineError(null);
    setNote("");
    setLoadingDetail(true);

    let cancelled = false;
    fetchRecommendationDetail(recId)
      .then((res) => {
        if (!cancelled) {
          setDetail(res);
          const latest = res.audit[res.audit.length - 1];
          if (latest?.note) {
            setNote(latest.note);
          }
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setInlineError(err instanceof Error ? err.message : "Failed to load audit details.");
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoadingDetail(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [recId]);

  useEffect(() => {
    if (recId) {
      closeBtnRef.current?.focus();
    } else if (returnFocusRef.current) {
      returnFocusRef.current.focus();
      returnFocusRef.current = null;
    }
  }, [recId]);

  const handleSubmitDecision = useCallback(
    async (decision: "accepted" | "rejected") => {
      if (!recommendation || submitting) {
        return;
      }
      setSubmitting(true);
      setInlineError(null);
      try {
        const res = await postDecision(recommendation.id, {
          decision,
          owner: "local-user",
          note: note.trim() ? note.trim() : null,
        });
        const refreshed = await fetchRecommendationDetail(recommendation.id);
        setDetail(refreshed);
        await onDecisionSuccess(res, recommendation);
      } catch (err) {
        if (err instanceof ApiError && err.code === "recommendation_resolved") {
          setInlineError(err.detail);
          try {
            const refreshed = await fetchRecommendationDetail(recommendation.id);
            setDetail(refreshed);
          } catch {
            // ignore secondary error
          }
        } else {
          const msg = err instanceof Error ? err.message : "Failed to record decision.";
          setInlineError(msg);
          onErrorToast(msg);
        }
      } finally {
        setSubmitting(false);
      }
    },
    [recommendation, submitting, note, onDecisionSuccess, onErrorToast]
  );

  useEffect(() => {
    if (!recId) {
      return;
    }
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
        return;
      }
      if (e.key === "Tab" && drawerRef.current) {
        const focusable = drawerRef.current.querySelectorAll<HTMLElement>(
          'button:not([disabled]), input:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
        );
        if (focusable.length > 0) {
          const first = focusable[0];
          const last = focusable[focusable.length - 1];
          if (e.shiftKey && document.activeElement === first) {
            e.preventDefault();
            last.focus();
          } else if (!e.shiftKey && document.activeElement === last) {
            e.preventDefault();
            first.focus();
          }
        }
      }
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA") {
        return;
      }
      if (e.key === "a") {
        e.preventDefault();
        void handleSubmitDecision("accepted");
      } else if (e.key === "r") {
        e.preventDefault();
        void handleSubmitDecision("rejected");
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [recId, onClose, handleSubmitDecision]);

  if (!recommendation) {
    return null;
  }

  const active = detail ?? recommendation;
  const beforeAfterRows = buildBeforeAfterRows(
    active.rule_type,
    active.evidence,
    active.confidence_score
  );
  const evidenceEntries = Object.entries(active.evidence);
  const confidenceBreakdown =
    typeof active.evidence.confidence_breakdown === "string"
      ? active.evidence.confidence_breakdown
      : null;

  return (
    <div
      className="fixed inset-0 z-40 flex justify-end bg-black/60"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-labelledby="drawer-title"
    >
      <div
        ref={drawerRef}
        data-testid="drawer"
        onClick={(e) => e.stopPropagation()}
        className="flex h-full w-full max-w-[540px] flex-col border-l border-border bg-surface shadow-2xl"
      >
        {/* Header */}
        <div className="flex items-start justify-between gap-4 border-b border-border px-6 py-4">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded bg-white/10 px-2 py-0.5 font-mono text-[11px] text-text-muted">
                {active.rule_type}
              </span>
              <span className="rounded border border-border px-2 py-0.5 text-xs font-medium text-text-primary">
                {active.service_name}
              </span>
              <StatusPill status={active.status} />
            </div>
            <h2 id="drawer-title" className="mt-2 text-base font-semibold text-text-primary">
              {active.title}
            </h2>
            <div className="mt-1 flex items-center gap-3 font-mono text-xs text-text-muted">
              <span className="truncate">{active.resource_identifier}</span>
              <span>·</span>
              <span>Priority {active.priority_score.toFixed(2)}</span>
            </div>
          </div>
          <button
            ref={closeBtnRef}
            type="button"
            onClick={onClose}
            aria-label="Close trade-off drawer"
            className="rounded p-1.5 text-text-muted hover:bg-white/10 hover:text-text-primary"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Scrollable body */}
        <div className="flex-1 space-y-6 overflow-y-auto px-6 py-5">
          {/* Trade-off summary */}
          <div className="grid grid-cols-3 gap-3">
            <div className="rounded-badge border border-border bg-surface-elevated p-3">
              <div className="text-[11px] text-text-muted">Estimated savings</div>
              <div className="mt-1 font-mono text-sm font-semibold tabular-nums text-success">
                Saves {formatCurrency(active.estimated_monthly_savings)}/mo
              </div>
            </div>
            <div className="rounded-badge border border-border bg-surface-elevated p-3">
              <div className="text-[11px] text-text-muted">Trade-off impact</div>
              <div className="mt-1">
                <ImpactBadge impact={active.performance_impact} summary={active.impact_summary} />
              </div>
            </div>
            <div className="rounded-badge border border-border bg-surface-elevated p-3">
              <div className="text-[11px] text-text-muted">Confidence</div>
              <div className="mt-1 font-mono text-sm font-semibold tabular-nums text-text-primary">
                {formatConfidence(active.confidence_score)}
              </div>
            </div>
          </div>

          {/* Before vs after */}
          <div>
            <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-text-muted">
              Before vs after change
            </h3>
            <div className="overflow-hidden rounded-badge border border-border">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-border bg-surface-elevated text-text-muted">
                  <tr>
                    <th className="px-3 py-2">Metric</th>
                    <th className="px-3 py-2">Current</th>
                    <th className="px-3 py-2">After change</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {beforeAfterRows.map((row) => (
                    <tr key={row.metric}>
                      <td className="px-3 py-2 text-text-muted">{row.metric}</td>
                      <td className="px-3 py-2 font-mono tabular-nums text-text-primary">
                        {row.current}
                      </td>
                      <td className="px-3 py-2 font-mono tabular-nums text-success">
                        {row.afterChange}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* Rationale & impact summary */}
          <div className="space-y-2 rounded-badge border border-border bg-surface-elevated p-4">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-text-muted">
              Rationale & expected effect
            </h3>
            <p className="text-sm leading-relaxed text-text-primary">{active.rationale}</p>
            <p className="text-xs text-text-muted">{active.impact_summary}</p>
          </div>

          {/* Full evidence */}
          <div>
            <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-text-muted">
              Evidence payload
            </h3>
            <dl className="divide-y divide-border rounded-badge border border-border bg-surface-elevated">
              {evidenceEntries.map(([key, val]) => (
                <div key={key} className="flex items-start justify-between gap-4 px-3 py-2 text-xs">
                  <dt className="text-text-muted">{formatEvidenceKey(key)}</dt>
                  <dd className="max-w-[60%] break-all text-right font-mono text-text-primary">
                    {formatEvidenceValue(key, val)}
                  </dd>
                </div>
              ))}
            </dl>
          </div>

          {/* Confidence breakdown */}
          <div className="rounded-badge border border-border bg-surface-elevated p-3 text-xs">
            <div className="font-semibold text-text-muted">Confidence derivation</div>
            <p className="mt-1 text-text-primary">
              {confidenceBreakdown ??
                `Score ${formatConfidence(active.confidence_score)} calibrated from rule base, observation window, workload stability, and CUR reconciliation drift caps.`}
            </p>
          </div>

          {/* Audit history */}
          <div>
            <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-text-muted">
              Decision audit history
            </h3>
            {loadingDetail && !detail ? (
              <div className="h-14 animate-pulse rounded bg-white/5" />
            ) : !detail || detail.audit.length === 0 ? (
              <div className="rounded-badge border border-border bg-surface-elevated px-3 py-3 text-xs text-text-muted">
                No decisions yet.
              </div>
            ) : (
              <ul className="space-y-2">
                {detail.audit.map((entry, idx) => (
                  <li
                    key={`${entry.created_at}-${idx}`}
                    className="rounded-badge border border-border bg-surface-elevated px-3 py-2.5 text-xs"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span
                        className={`font-semibold uppercase ${
                          entry.decision === "accepted" ? "text-success" : "text-text-muted"
                        }`}
                      >
                        {entry.decision}
                      </span>
                      <span className="font-mono text-[11px] text-text-muted">
                        {formatAuditDate(entry.created_at)}
                      </span>
                    </div>
                    <div className="mt-1 text-[11px] text-text-muted">Owner: {entry.owner}</div>
                    {entry.note && <p className="mt-1 text-text-primary">{entry.note}</p>}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>

        {/* Sticky Decision Footer */}
        <div className="border-t border-border bg-surface-elevated px-6 py-4">
          {inlineError && (
            <div className="mb-3 rounded-badge border border-danger/40 bg-danger/10 px-3 py-2 text-xs text-danger">
              {inlineError}
            </div>
          )}
          <div className="mb-3">
            <div className="mb-1 flex items-center justify-between text-xs text-text-muted">
              <label htmlFor="drawer-note-input">Owner note (optional)</label>
              <span className="font-mono tabular-nums">{note.length}/500</span>
            </div>
            <input
              id="drawer-note-input"
              data-testid="drawer-note"
              type="text"
              maxLength={500}
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="Document trade-off approval or quality concern..."
              className="w-full rounded-badge border border-border bg-surface px-3 py-2 text-xs text-text-primary placeholder:text-text-muted focus:outline-none focus:ring-2 focus:ring-ai-accent"
            />
          </div>
          <div className="flex items-center gap-3">
            <button
              type="button"
              data-testid="drawer-accept"
              disabled={submitting || active.status === "resolved"}
              onClick={() => void handleSubmitDecision("accepted")}
              className="flex-1 rounded-badge bg-success px-4 py-2 text-xs font-semibold text-black transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {submitting ? "Saving..." : "Accept recommendation"}
            </button>
            <button
              type="button"
              data-testid="drawer-reject"
              disabled={submitting || active.status === "resolved"}
              onClick={() => void handleSubmitDecision("rejected")}
              className="rounded-badge border border-border bg-surface px-4 py-2 text-xs font-medium text-text-primary transition-colors hover:bg-white/10 disabled:cursor-not-allowed disabled:opacity-50"
            >
              Reject
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
