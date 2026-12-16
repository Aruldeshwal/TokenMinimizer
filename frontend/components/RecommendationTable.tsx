"use client";

import { useEffect, useState } from "react";
import { ArrowDown } from "lucide-react";
import { ConfidenceBar } from "@/components/ConfidenceBar";
import { ImpactBadge } from "@/components/ImpactBadge";
import { StatusPill } from "@/components/StatusPill";
import { formatCurrency } from "@/lib/format";
import type { RecommendationItem, SortField } from "@/types/finops";

interface RecommendationTableProps {
  items: RecommendationItem[];
  loading: boolean;
  sort: SortField;
  selectedId: string | null;
  onSelectRow: (rec: RecommendationItem) => void;
  onFilterService: (service: string) => void;
  onSortSavings: () => void;
  onClearFilters: () => void;
}

export function RecommendationTable({
  items,
  loading,
  sort,
  selectedId,
  onSelectRow,
  onFilterService,
  onSortSavings,
  onClearFilters,
}: RecommendationTableProps) {
  const [focusedIndex, setFocusedIndex] = useState<number>(-1);

  useEffect(() => {
    setFocusedIndex(-1);
  }, [items.length]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (selectedId) {
        return;
      }
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") {
        return;
      }
      if (items.length === 0) {
        return;
      }
      if (e.key === "j") {
        e.preventDefault();
        setFocusedIndex((prev) => Math.min(items.length - 1, prev + 1));
      } else if (e.key === "k") {
        e.preventDefault();
        setFocusedIndex((prev) => Math.max(0, prev <= 0 ? 0 : prev - 1));
      } else if (e.key === "Enter" && focusedIndex >= 0 && focusedIndex < items.length) {
        e.preventDefault();
        onSelectRow(items[focusedIndex]);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [items, focusedIndex, selectedId, onSelectRow]);

  if (loading) {
    return (
      <div className="rounded-card border border-border bg-surface p-4">
        <div className="space-y-3">
          {[0, 1, 2, 3, 4].map((idx) => (
            <div key={idx} className="h-12 animate-pulse rounded bg-white/5" />
          ))}
        </div>
      </div>
    );
  }

  if (items.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center rounded-card border border-border bg-surface py-14 text-center">
        <p className="text-sm font-medium text-text-primary">
          No recommendations match these filters
        </p>
        <p className="mt-1 text-xs text-text-muted">
          Adjust category, status, or search terms to view optimization opportunities.
        </p>
        <button
          type="button"
          onClick={onClearFilters}
          className="mt-4 rounded-badge border border-border bg-surface-elevated px-3 py-1.5 text-xs font-medium text-text-primary hover:bg-white/10"
        >
          Clear filters
        </button>
      </div>
    );
  }

  return (
    <div className="overflow-x-auto rounded-card border border-border bg-surface">
      <table className="w-full border-collapse text-left text-sm">
        <thead className="border-b border-border bg-surface-elevated text-xs font-medium text-text-muted">
          <tr>
            <th className="px-4 py-3">Service / Resource</th>
            <th className="px-4 py-3">Recommendation</th>
            <th className="px-4 py-3 text-right">
              <button
                type="button"
                onClick={onSortSavings}
                className="inline-flex items-center gap-1 font-medium text-text-muted hover:text-text-primary"
              >
                <span>Est. monthly savings</span>
                {(sort === "savings" || sort === "priority") && (
                  <ArrowDown className="h-3 w-3 text-success" />
                )}
              </button>
            </th>
            <th className="px-4 py-3">Perf / quality impact</th>
            <th className="px-4 py-3">Confidence</th>
            <th className="px-4 py-3">Status</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {items.map((rec, idx) => {
            const isSelected = selectedId === rec.id || focusedIndex === idx;
            const isResolved = rec.status === "resolved";
            return (
              <tr
                key={rec.id}
                data-testid={`table-row-${rec.id}`}
                tabIndex={0}
                onClick={() => onSelectRow(rec)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    onSelectRow(rec);
                  }
                }}
                className={`cursor-pointer transition-colors hover:bg-white/5 focus:outline-none focus:ring-2 focus:ring-inset focus:ring-ai-accent ${
                  isSelected ? "bg-white/[0.06]" : ""
                } ${isResolved ? "opacity-60" : ""}`}
              >
                <td className="px-4 py-3 align-top">
                  <div className="flex flex-col items-start gap-1">
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        onFilterService(rec.service_name);
                      }}
                      title={`Filter by ${rec.service_name}`}
                      className={`rounded-badge border px-2 py-0.5 text-xs font-medium transition-colors ${
                        rec.category === "ai"
                          ? "border-ai-accent/35 bg-ai-accent/15 text-ai-accent hover:bg-ai-accent/25"
                          : "border-infra-accent/35 bg-infra-accent/15 text-infra-accent hover:bg-infra-accent/25"
                      }`}
                    >
                      {rec.service_name}
                    </button>
                    <span
                      title={rec.resource_identifier}
                      className="max-w-[200px] truncate font-mono text-[11px] text-text-muted"
                    >
                      {rec.resource_identifier}
                    </span>
                  </div>
                </td>
                <td className="max-w-md px-4 py-3 align-top">
                  <div className="line-clamp-2 text-sm font-medium text-text-primary">
                    {rec.title}
                  </div>
                  <div className="mt-1 flex flex-wrap items-center gap-1.5">
                    <span className="rounded bg-white/5 px-1.5 py-0.5 font-mono text-[11px] text-text-muted">
                      {rec.rule_type}
                    </span>
                    {rec.basis !== "standalone" && (
                      <span className="rounded border border-border px-1.5 py-0.5 font-mono text-[10px] text-text-muted">
                        {rec.basis}
                      </span>
                    )}
                  </div>
                </td>
                <td className="px-4 py-3 text-right align-top font-mono text-sm font-semibold tabular-nums text-success">
                  {formatCurrency(rec.estimated_monthly_savings)}
                </td>
                <td className="px-4 py-3 align-top">
                  <ImpactBadge impact={rec.performance_impact} summary={rec.impact_summary} />
                </td>
                <td className="px-4 py-3 align-top">
                  <ConfidenceBar score={rec.confidence_score} />
                </td>
                <td className="px-4 py-3 align-top">
                  <StatusPill status={rec.status} />
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
