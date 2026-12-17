"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertTriangle, Moon, Play, RefreshCw, Sun, Upload } from "lucide-react";
import { DatasetUploadModal } from "@/components/DatasetUploadModal";
import { FilterBar } from "@/components/FilterBar";
import { KpiStrip } from "@/components/KpiStrip";
import { RecommendationTable } from "@/components/RecommendationTable";
import { ReconciliationChip } from "@/components/ReconciliationChip";
import { SavingsByRuleChart } from "@/components/SavingsByRuleChart";
import { SpendChart } from "@/components/SpendChart";
import { Toast, type ToastMessage } from "@/components/Toast";
import { TradeoffDrawer } from "@/components/TradeoffDrawer";
import {
  fetchRecommendations,
  fetchSummary,
  getApiBaseUrl,
  postIngestRun,
} from "@/lib/api";
import {
  formatAuditDate,
  formatCurrency,
  formatRelativeTime,
  formatWindow,
} from "@/lib/format";
import type {
  DecisionResponse,
  FilterState,
  IngestUploadResponse,
  RecommendationItem,
  SummaryResponse,
} from "@/types/finops";

interface DashboardClientProps {
  initialSummary: SummaryResponse | null;
  initialRecommendations: RecommendationItem[];
  initialError: string | null;
  initialFilters: FilterState;
}

export function DashboardClient({
  initialSummary,
  initialRecommendations,
  initialError,
  initialFilters,
}: DashboardClientProps) {
  const [summary, setSummary] = useState<SummaryResponse | null>(initialSummary);
  const [items, setItems] = useState<RecommendationItem[]>(initialRecommendations);
  const [filters, setFilters] = useState<FilterState>(initialFilters);
  const [loadingData, setLoadingData] = useState(false);
  const [runningIngest, setRunningIngest] = useState(false);
  const [apiError, setApiError] = useState<string | null>(initialError);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [toast, setToast] = useState<ToastMessage | null>(null);
  const [lightTheme, setLightTheme] = useState(false);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [activeDatasetId, setActiveDatasetId] = useState<string | null>(null);
  const [activeUploadedSlots, setActiveUploadedSlots] = useState<string[]>([]);

  const showToast = useCallback((kind: "success" | "error", text: string) => {
    setToast({ id: Date.now(), kind, text });
  }, []);

  useEffect(() => {
    if (!toast) {
      return;
    }
    const timer = setTimeout(() => setToast(null), 5000);
    return () => clearTimeout(timer);
  }, [toast]);

  const toggleTheme = () => {
    setLightTheme((prev) => {
      const next = !prev;
      document.documentElement.classList.toggle("light", next);
      return next;
    });
  };

  const syncUrlParams = useCallback((next: FilterState) => {
    const params = new URLSearchParams();
    if (next.category !== "all") params.set("category", next.category);
    if (next.status !== "all") params.set("status", next.status);
    if (next.impact !== "all") params.set("impact", next.impact);
    if (next.service.trim()) params.set("service", next.service.trim());
    if (next.sort !== "priority") params.set("sort", next.sort);
    const qs = params.toString();
    const target = qs ? `${window.location.pathname}?${qs}` : window.location.pathname;
    window.history.replaceState(null, "", target);
  }, []);

  const refreshAll = useCallback(async (activeFilters: FilterState) => {
    setLoadingData(true);
    setApiError(null);
    try {
      const [sumRes, recRes] = await Promise.all([
        fetchSummary(),
        fetchRecommendations({
          category: activeFilters.category,
          status: activeFilters.status,
          impact: activeFilters.impact,
          sort: activeFilters.sort,
        }),
      ]);
      setSummary(sumRes);
      setItems(recRes.items);
    } catch (err) {
      setApiError(
        err instanceof Error ? err.message : "Failed to reach the analysis API."
      );
    } finally {
      setLoadingData(false);
    }
  }, []);

  const handleFilterChange = useCallback(
    (next: FilterState) => {
      const serverChanged =
        next.category !== filters.category ||
        next.status !== filters.status ||
        next.impact !== filters.impact ||
        next.sort !== filters.sort;
      setFilters(next);
      syncUrlParams(next);
      if (serverChanged) {
        void refreshAll(next);
      }
    },
    [filters, refreshAll, syncUrlParams]
  );

  const handleRunAnalysis = async () => {
    if (runningIngest) {
      return;
    }
    setRunningIngest(true);
    setApiError(null);
    try {
      const runRes = await postIngestRun({ datasetId: activeDatasetId });
      await refreshAll(filters);
      showToast(
        "success",
        `${runRes.recommendations_generated} recommendations · ${formatCurrency(
          runRes.total_potential_monthly_savings
        )} identified`
      );
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Ingestion failed.";
      showToast("error", msg);
    } finally {
      setRunningIngest(false);
    }
  };

  const handleUploadSuccess = async (res: IngestUploadResponse) => {
    setActiveDatasetId(res.dataset_id);
    setActiveUploadedSlots((prev) => Array.from(new Set([...prev, ...res.uploaded_slots])));
    setUploadOpen(false);
    setApiError(null);
    await refreshAll(filters);
    showToast(
      "success",
      `Analyzed custom data (${res.uploaded_slots.join(", ")}) · ${
        res.recommendations_generated
      } recommendations · ${formatCurrency(res.total_potential_monthly_savings)} identified`
    );
  };

  const handleResetToDemo = async () => {
    setRunningIngest(true);
    setApiError(null);
    try {
      const runRes = await postIngestRun();
      setActiveDatasetId(null);
      setActiveUploadedSlots([]);
      setUploadOpen(false);
      await refreshAll(filters);
      showToast(
        "success",
        `Restored demo dataset · ${runRes.recommendations_generated} recommendations · ${formatCurrency(
          runRes.total_potential_monthly_savings
        )} identified`
      );
    } finally {
      setRunningIngest(false);
    }
  };

  const handleDecisionSuccess = async (res: DecisionResponse, rec: RecommendationItem) => {
    await refreshAll(filters);
    const label = res.status === "accepted" ? "Accepted" : "Rejected";
    const detail =
      res.status === "accepted"
        ? `${formatCurrency(rec.estimated_monthly_savings)}/mo added to accepted savings`
        : "decision recorded in audit trail";
    showToast("success", `${label} · ${detail}`);
  };

  const filteredItems = useMemo(() => {
    const query = filters.service.trim().toLowerCase();
    if (!query) {
      return items;
    }
    return items.filter((r) => r.service_name.toLowerCase().includes(query));
  }, [items, filters.service]);

  const selectedRecommendation = useMemo(
    () => items.find((r) => r.id === selectedId) ?? null,
    [items, selectedId]
  );

  const isEmptyState =
    !apiError &&
    summary !== null &&
    summary.last_run_at === null &&
    items.length === 0;

  return (
    <div className="mx-auto max-w-[1400px] space-y-5 px-4 py-6 sm:px-6">
      {/* Header Bar */}
      <header className="flex flex-wrap items-center justify-between gap-4 rounded-card border border-border bg-surface px-5 py-4">
        <div className="flex flex-wrap items-center gap-3">
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-lg font-bold tracking-tight text-text-primary">
                TokenMinimizer
              </h1>
              <span className="rounded-badge border border-border bg-surface-elevated px-2 py-0.5 text-[11px] font-medium text-text-muted">
                Cloud & AI FinOps
              </span>
            </div>
            <p className="mt-0.5 text-xs text-text-muted">
              {summary
                ? `Billing window: ${formatWindow(summary.window.start, summary.window.end)} · CUR 2.0 + OTEL + Gateway`
                : "CUR 2.0 + OTEL Telemetry + AI Gateway"}
            </p>
          </div>
          {runningIngest && (
            <span className="rounded-badge border border-ai-accent/40 bg-ai-accent/15 px-2.5 py-1 text-xs font-medium text-ai-accent">
              Refreshing…
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-3">
          {summary && summary.last_run_at && (
            <span
              title={formatAuditDate(summary.last_run_at)}
              className="text-xs text-text-muted"
            >
              Last run {formatRelativeTime(summary.last_run_at)}
            </span>
          )}
          {summary && <ReconciliationChip summary={summary.reconciliation} />}
          {activeDatasetId && (
            <span
              data-testid="active-custom-dataset-badge"
              className="inline-flex items-center gap-1.5 rounded-badge border border-ai-accent/40 bg-ai-accent/10 px-2.5 py-1 text-[11px] font-medium text-ai-accent"
            >
              <span>Custom data ({activeUploadedSlots.join(", ")})</span>
              <button
                type="button"
                disabled={runningIngest}
                onClick={() => void handleResetToDemo()}
                className="underline hover:opacity-80 disabled:opacity-50"
              >
                Reset
              </button>
            </span>
          )}
          <button
            type="button"
            data-testid="upload-data-button"
            disabled={runningIngest}
            onClick={() => setUploadOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-badge border border-border bg-surface-elevated px-3 py-1.5 text-xs font-medium text-text-primary transition-colors hover:bg-white/5 disabled:cursor-not-allowed disabled:opacity-60"
          >
            <Upload className="h-3.5 w-3.5" />
            <span>Upload data</span>
          </button>
          <button
            type="button"
            data-testid="run-analysis"
            disabled={runningIngest}
            onClick={() => void handleRunAnalysis()}
            className="inline-flex items-center gap-2 rounded-badge bg-ai-accent px-3.5 py-1.5 text-xs font-semibold text-white transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-60"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${runningIngest ? "animate-spin" : ""}`} />
            <span>{runningIngest ? "Analyzing..." : "Re-run analysis"}</span>
          </button>
          <button
            type="button"
            onClick={toggleTheme}
            aria-label="Toggle color theme"
            className="rounded-badge border border-border p-1.5 text-text-muted hover:text-text-primary"
          >
            {lightTheme ? <Moon className="h-4 w-4" /> : <Sun className="h-4 w-4" />}
          </button>
        </div>
      </header>

      {/* API Unreachable Banner */}
      {apiError && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-card border border-danger/40 bg-danger/10 px-4 py-3 text-sm">
          <div>
            <div className="font-semibold text-danger">Cannot reach the analysis API</div>
            <div className="mt-0.5 text-xs text-text-muted">
              Base URL: <span className="font-mono">{getApiBaseUrl()}</span> · {apiError}
            </div>
          </div>
          <button
            type="button"
            onClick={() => void refreshAll(filters)}
            className="rounded-badge border border-danger/40 bg-surface px-3 py-1.5 text-xs font-medium text-text-primary hover:bg-white/10"
          >
            Retry
          </button>
        </div>
      )}

      {/* Partial Data Quality Warning Banner */}
      {summary && summary.reconciliation.warning_count > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-card border border-warning/35 bg-warning/10 px-4 py-2.5 text-xs">
          <div className="flex items-center gap-2 text-text-primary">
            <AlertTriangle className="h-4 w-4 shrink-0 text-warning" />
            <span>
              {summary.reconciliation.warning_count}{" "}
              {summary.reconciliation.warning_count === 1 ? "model" : "models"} with &gt;5% CUR
              reconciliation drift and {formatCurrency(summary.reconciliation.shadow_ai_spend)}{" "}
              unmatched shadow AI spend.
            </span>
          </div>
          <span className="text-text-muted">Click the reconciliation chip above for details.</span>
        </div>
      )}

      {isEmptyState ? (
        <section className="flex flex-col items-center justify-center rounded-card border border-border bg-surface px-6 py-20 text-center">
          <h2 className="text-lg font-semibold text-text-primary">No analysis yet</h2>
          <p className="mt-2 max-w-lg text-sm text-text-muted">
            Run the ingestion pipeline to join AWS CUR 2.0 billing records, hourly utilization
            telemetry, and AI gateway logs into ranked, evidence-backed cost optimizations.
          </p>
          <div className="mt-5 flex flex-wrap items-center justify-center gap-3">
            <button
              type="button"
              disabled={runningIngest}
              onClick={() => void handleRunAnalysis()}
              className="inline-flex items-center gap-2 rounded-badge bg-ai-accent px-4 py-2 text-sm font-semibold text-white hover:opacity-90 disabled:opacity-60"
            >
              <Play className="h-4 w-4" />
              <span>Run analysis</span>
            </button>
            <button
              type="button"
              disabled={runningIngest}
              onClick={() => setUploadOpen(true)}
              className="inline-flex items-center gap-2 rounded-badge border border-border bg-surface-elevated px-4 py-2 text-sm font-semibold text-text-primary hover:bg-white/5 disabled:opacity-60"
            >
              <Upload className="h-4 w-4" />
              <span>Upload custom files</span>
            </button>
          </div>
        </section>
      ) : (
        <>
          <KpiStrip
            summary={summary}
            loading={loadingData && !summary}
            error={apiError}
            onRetry={() => void refreshAll(filters)}
          />

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <SpendChart
              spendByService={summary?.spend_by_service ?? []}
              recommendations={items}
              loading={loadingData && !summary}
            />
            <SavingsByRuleChart
              savingsByRule={summary?.savings_by_rule ?? []}
              recommendations={items}
              loading={loadingData && !summary}
            />
          </div>

          <FilterBar filters={filters} onChange={handleFilterChange} />

          <RecommendationTable
            items={filteredItems}
            loading={loadingData && items.length === 0}
            sort={filters.sort}
            selectedId={selectedId}
            onSelectRow={(rec) => setSelectedId(rec.id)}
            onFilterService={(svc) => handleFilterChange({ ...filters, service: svc })}
            onSortSavings={() =>
              handleFilterChange({
                ...filters,
                sort: filters.sort === "savings" ? "priority" : "savings",
              })
            }
            onClearFilters={() =>
              handleFilterChange({
                category: "all",
                status: "all",
                impact: "all",
                service: "",
                sort: "priority",
              })
            }
          />
        </>
      )}

      <TradeoffDrawer
        recommendation={selectedRecommendation}
        onClose={() => setSelectedId(null)}
        onDecisionSuccess={handleDecisionSuccess}
        onErrorToast={(msg) => showToast("error", msg)}
      />

      <DatasetUploadModal
        open={uploadOpen}
        activeDatasetId={activeDatasetId}
        activeUploadedSlots={activeUploadedSlots}
        busy={runningIngest}
        onClose={() => setUploadOpen(false)}
        onUploadSuccess={handleUploadSuccess}
        onResetToDemo={handleResetToDemo}
      />

      <Toast toast={toast} onDismiss={() => setToast(null)} />
    </div>
  );
}
