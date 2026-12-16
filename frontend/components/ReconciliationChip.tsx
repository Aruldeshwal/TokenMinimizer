"use client";

import { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, ShieldAlert, X } from "lucide-react";
import { fetchReconciliation } from "@/lib/api";
import { formatCurrency, formatPercent } from "@/lib/format";
import type {
  DriftQuality,
  ReconciliationDetailResponse,
  ReconciliationSummaryBlock,
} from "@/types/finops";

interface ReconciliationChipProps {
  summary: ReconciliationSummaryBlock;
}

const QUALITY_META: Record<
  DriftQuality,
  { label: string; badgeCls: string; Icon: typeof CheckCircle2 }
> = {
  ok: {
    label: "OK",
    badgeCls: "border-success/35 bg-success/10 text-success hover:bg-success/20",
    Icon: CheckCircle2,
  },
  warning: {
    label: "Warning",
    badgeCls: "border-warning/35 bg-warning/10 text-warning hover:bg-warning/20",
    Icon: AlertTriangle,
  },
  critical: {
    label: "Critical",
    badgeCls: "border-danger/35 bg-danger/10 text-danger hover:bg-danger/20",
    Icon: ShieldAlert,
  },
};

export function ReconciliationChip({ summary }: ReconciliationChipProps) {
  const [open, setOpen] = useState(false);
  const [detail, setDetail] = useState<ReconciliationDetailResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const meta = QUALITY_META[summary.quality];
  const Icon = meta.Icon;

  useEffect(() => {
    if (!open) {
      return;
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  const handleOpen = async () => {
    setOpen(true);
    setLoading(true);
    setError(null);
    try {
      const res = await fetchReconciliation();
      setDetail(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load reconciliation details.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <>
      <button
        type="button"
        data-testid="reconciliation-chip"
        onClick={handleOpen}
        title={`CUR AI: ${formatCurrency(summary.cur_ai_spend)} | Gateway: ${formatCurrency(
          summary.gateway_computed_spend
        )} | Shadow: ${formatCurrency(summary.shadow_ai_spend)}`}
        className={`inline-flex items-center gap-1.5 rounded-badge border px-2.5 py-1.5 text-xs font-medium transition-colors ${meta.badgeCls}`}
      >
        <Icon className="h-3.5 w-3.5" />
        <span className="tabular-nums">
          {meta.label} · {formatPercent(summary.drift_pct, 2)} drift
        </span>
      </button>

      {open && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4"
          onClick={() => setOpen(false)}
          role="dialog"
          aria-modal="true"
          aria-labelledby="recon-modal-title"
        >
          <div
            className="max-h-[85vh] w-full max-w-2xl overflow-y-auto rounded-card border border-border bg-surface p-6 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-4 border-b border-border pb-4">
              <div>
                <h2 id="recon-modal-title" className="text-base font-semibold text-text-primary">
                  CUR vs AI Gateway Reconciliation
                </h2>
                <p className="mt-1 text-xs text-text-muted">
                  Gateway-computed costs reconciled daily against AWS CUR Bedrock actuals.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setOpen(false)}
                aria-label="Close reconciliation modal"
                className="rounded p-1.5 text-text-muted hover:bg-white/10 hover:text-text-primary"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {loading ? (
              <div className="space-y-3 py-6">
                <div className="h-16 animate-pulse rounded bg-white/10" />
                <div className="h-32 animate-pulse rounded bg-white/10" />
              </div>
            ) : error ? (
              <div className="my-4 rounded-badge border border-danger/40 bg-danger/10 p-3 text-sm text-danger">
                {error}
              </div>
            ) : detail ? (
              <div className="mt-4 space-y-5">
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                  <div className="rounded-badge border border-border bg-surface-elevated p-3">
                    <div className="text-[11px] text-text-muted">CUR Bedrock total</div>
                    <div className="mt-1 font-mono text-sm font-semibold tabular-nums">
                      {formatCurrency(detail.summary.cur_ai_spend)}
                    </div>
                  </div>
                  <div className="rounded-badge border border-border bg-surface-elevated p-3">
                    <div className="text-[11px] text-text-muted">Gateway computed</div>
                    <div className="mt-1 font-mono text-sm font-semibold tabular-nums">
                      {formatCurrency(detail.summary.gateway_computed_spend)}
                    </div>
                  </div>
                  <div className="rounded-badge border border-border bg-surface-elevated p-3">
                    <div className="text-[11px] text-text-muted">Unexplained drift</div>
                    <div className="mt-1 font-mono text-sm font-semibold tabular-nums">
                      {formatCurrency(detail.summary.drift_usd)} (
                      {formatPercent(detail.summary.drift_pct, 2)})
                    </div>
                  </div>
                  <div className="rounded-badge border border-border bg-surface-elevated p-3">
                    <div className="text-[11px] text-text-muted">Shadow AI spend</div>
                    <div className="mt-1 font-mono text-sm font-semibold tabular-nums text-warning">
                      {formatCurrency(detail.summary.shadow_ai_spend)}
                    </div>
                  </div>
                </div>

                {detail.warnings.length > 0 && (
                  <div className="rounded-badge border border-warning/40 bg-warning/10 p-3 text-xs text-text-primary">
                    <div className="font-semibold text-warning">
                      Model-level drift warnings ({detail.warnings.length})
                    </div>
                    <ul className="mt-1 list-inside list-disc space-y-0.5 text-text-muted">
                      {detail.warnings.map((w) => (
                        <li key={w.model_id}>
                          <span className="font-mono text-text-primary">{w.model_id}</span>:{" "}
                          {formatPercent(w.drift_pct, 2)} drift ({w.quality}) — service confidence
                          capped.
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                <div>
                  <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-text-muted">
                    Per-Model Reconciliation
                  </h3>
                  <div className="overflow-x-auto rounded-badge border border-border">
                    <table className="w-full text-left text-xs">
                      <thead className="border-b border-border bg-surface-elevated text-text-muted">
                        <tr>
                          <th className="px-3 py-2">Model</th>
                          <th className="px-3 py-2 text-right">CUR Cost</th>
                          <th className="px-3 py-2 text-right">Gateway</th>
                          <th className="px-3 py-2 text-right">Drift</th>
                          <th className="px-3 py-2">Quality</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border">
                        {detail.by_model.map((m) => (
                          <tr key={m.model_id}>
                            <td className="px-3 py-2 font-mono text-[11px]">{m.model_id}</td>
                            <td className="px-3 py-2 text-right font-mono tabular-nums">
                              {formatCurrency(m.cur_cost)}
                            </td>
                            <td className="px-3 py-2 text-right font-mono tabular-nums">
                              {formatCurrency(m.gateway_cost)}
                            </td>
                            <td className="px-3 py-2 text-right font-mono tabular-nums">
                              {formatCurrency(m.drift_usd)} ({formatPercent(m.drift_pct, 2)})
                            </td>
                            <td className="px-3 py-2">
                              <span
                                className={`rounded px-1.5 py-0.5 text-[11px] font-medium ${
                                  m.quality === "ok"
                                    ? "bg-success/15 text-success"
                                    : m.quality === "warning"
                                      ? "bg-warning/15 text-warning"
                                      : "bg-danger/15 text-danger"
                                }`}
                              >
                                {m.quality}
                              </span>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>

                {detail.shadow_spend.length > 0 && (
                  <div>
                    <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-text-muted">
                      Shadow AI Spend (Unmatched Bedrock Calls)
                    </h3>
                    <div className="space-y-2">
                      {detail.shadow_spend.map((s) => (
                        <div
                          key={s.model_id}
                          className="flex items-center justify-between rounded-badge border border-border bg-surface-elevated px-3 py-2 text-xs"
                        >
                          <div>
                            <div className="font-mono text-text-primary">{s.model_id}</div>
                            <div className="text-[11px] text-text-muted">
                              CUR Bedrock usage with zero AI gateway logs ({s.reason})
                            </div>
                          </div>
                          <div className="font-mono font-semibold tabular-nums text-warning">
                            {formatCurrency(s.cur_cost)}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            ) : null}
          </div>
        </div>
      )}
    </>
  );
}
