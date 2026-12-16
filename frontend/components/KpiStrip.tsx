"use client";

import { Info } from "lucide-react";
import { formatCurrency, formatPercent } from "@/lib/format";
import type { SummaryResponse } from "@/types/finops";

interface KpiStripProps {
  summary: SummaryResponse | null;
  loading: boolean;
  error: string | null;
  onRetry: () => void;
}

interface KpiCardSpec {
  key: string;
  testId: string;
  label: string;
  value: string;
  subLabel: string;
  tooltip: string;
  accentClass?: string;
}

export function KpiStrip({ summary, loading, error, onRetry }: KpiStripProps) {
  if (loading) {
    return (
      <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[0, 1, 2, 3].map((idx) => (
          <div
            key={idx}
            className="h-28 animate-pulse rounded-card border border-border bg-surface p-4"
          >
            <div className="h-3 w-28 rounded bg-white/10" />
            <div className="mt-4 h-7 w-36 rounded bg-white/10" />
            <div className="mt-3 h-3 w-44 rounded bg-white/10" />
          </div>
        ))}
      </section>
    );
  }

  if (error || !summary) {
    return (
      <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[
          { testId: "kpi-total-spend", label: "Total monthly spend" },
          { testId: "kpi-identified-savings", label: "Identified monthly savings" },
          { testId: "kpi-ai-waste", label: "AI token waste rate" },
          { testId: "kpi-accepted-savings", label: "Accepted savings" },
        ].map((card) => (
          <div
            key={card.testId}
            className="rounded-card border border-border bg-surface p-4"
          >
            <div className="text-xs font-medium text-text-muted">{card.label}</div>
            <div
              data-testid={card.testId}
              className="mt-2 font-mono text-2xl font-semibold tabular-nums text-text-primary"
            >
              —
            </div>
            <button
              type="button"
              onClick={onRetry}
              className="mt-2 text-xs text-ai-accent underline hover:opacity-80"
            >
              Retry
            </button>
          </div>
        ))}
      </section>
    );
  }

  const total = summary.total_monthly_spend;
  const infraPct = total > 0 ? Math.round((summary.infra_spend / total) * 100) : 0;
  const aiPct = total > 0 ? 100 - infraPct : 0;
  const counts = summary.recommendation_counts;

  const cards: KpiCardSpec[] = [
    {
      key: "total",
      testId: "kpi-total-spend",
      label: "Total monthly spend",
      value: formatCurrency(summary.total_monthly_spend),
      subLabel: `${infraPct}% infra · ${aiPct}% AI`,
      tooltip: "Sum of CUR operating spend over the window, normalized to 30 days",
    },
    {
      key: "identified",
      testId: "kpi-identified-savings",
      label: "Identified monthly savings",
      value: formatCurrency(summary.potential_monthly_savings),
      subLabel: `${formatPercent(summary.savings_pct_of_spend)} of spend · ${counts.pending} pending · ${counts.accepted} accepted · ${counts.rejected} rejected`,
      tooltip: "Sum of every active recommendation, including rejected items",
      accentClass: "text-success",
    },
    {
      key: "waste",
      testId: "kpi-ai-waste",
      label: "AI token waste rate",
      value: formatPercent(summary.ai_waste_percentage),
      subLabel: `${formatCurrency(summary.ai_waste_usd)}/mo in retries + uncached repeats`,
      tooltip: "Waste-only rules; excludes routing, batching, context trimming",
      accentClass: "text-ai-accent",
    },
    {
      key: "accepted",
      testId: "kpi-accepted-savings",
      label: "Accepted savings",
      value: formatCurrency(summary.accepted_monthly_savings),
      subLabel: `${counts.accepted} accepted`,
      tooltip: "Sum of accepted recommendations",
      accentClass: "text-success",
    },
  ];

  return (
    <section
      aria-label="Executive KPI summary"
      className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4"
    >
      {cards.map((card) => (
        <div
          key={card.key}
          className="rounded-card border border-border bg-surface p-4 transition-colors hover:border-white/15"
        >
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-medium text-text-muted">{card.label}</span>
            <span title={card.tooltip} className="cursor-help text-text-muted hover:text-text-primary">
              <Info className="h-3.5 w-3.5" />
            </span>
          </div>
          <div
            data-testid={card.testId}
            className={`mt-2 text-2xl font-semibold tracking-tight tabular-nums ${card.accentClass ?? "text-text-primary"}`}
          >
            {card.value}
          </div>
          <div className="mt-1.5 text-xs text-text-muted">{card.subLabel}</div>
        </div>
      ))}
    </section>
  );
}
