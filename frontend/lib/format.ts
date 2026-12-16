import type { EvidenceValue } from "@/types/finops";

const CURRENCY_FMT = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const NUMBER_FMT = new Intl.NumberFormat("en-US", {
  maximumFractionDigits: 2,
});

const MONTH_NAMES = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
];

export function formatCurrency(value: number): string {
  return CURRENCY_FMT.format(value);
}

export function formatPercent(value: number, decimals = 1): string {
  return `${value.toFixed(decimals)}%`;
}

export function formatConfidence(value: number): string {
  return `${Math.round(value)}%`;
}

export function formatNumber(value: number): string {
  return NUMBER_FMT.format(value);
}

export function formatWindow(startIso: string, endIso: string): string {
  const start = new Date(startIso);
  const end = new Date(endIso);
  if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime())) {
    return "30-day window";
  }
  const sMonth = MONTH_NAMES[start.getUTCMonth()];
  const eMonth = MONTH_NAMES[end.getUTCMonth()];
  const sDay = start.getUTCDate();
  const eDay = end.getUTCDate();
  const year = end.getUTCFullYear();
  if (sMonth === eMonth && start.getUTCFullYear() === end.getUTCFullYear()) {
    return `${sMonth} ${sDay}–${eDay}, ${year}`;
  }
  return `${sMonth} ${sDay} – ${eMonth} ${eDay}, ${year}`;
}

export function formatAuditDate(iso: string): string {
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) {
    return iso;
  }
  const day = dt.getUTCDate();
  const month = MONTH_NAMES[dt.getUTCMonth()];
  const year = dt.getUTCFullYear();
  const hh = String(dt.getUTCHours()).padStart(2, "0");
  const mm = String(dt.getUTCMinutes()).padStart(2, "0");
  return `${day} ${month} ${year}, ${hh}:${mm} UTC`;
}

export function formatRelativeTime(iso: string | null): string {
  if (!iso) {
    return "Never run";
  }
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) {
    return iso;
  }
  const diffSec = Math.max(0, Math.floor((Date.now() - dt.getTime()) / 1000));
  if (diffSec < 60) {
    return "Just now";
  }
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) {
    return `${diffMin} min ago`;
  }
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) {
    return `${diffHr} hr ago`;
  }
  const diffDays = Math.floor(diffHr / 24);
  return `${diffDays}d ago`;
}

export function formatRuleLabel(ruleType: string): string {
  const labels: Record<string, string> = {
    ai_prompt_caching: "Prompt caching",
    ai_retry_loop_waste: "Retry & loop waste",
    ai_model_routing: "Model routing",
    ai_context_trimming: "Context trimming",
    ai_batch_offload: "Batch offload",
    ai_provisioned_throughput: "Provisioned throughput",
    infra_rightsizing: "Instance rightsizing",
    infra_family_migration: "Graviton migration",
    infra_schedule: "Off-hours scheduling",
    infra_commitment: "Savings Plan coverage",
    infra_consolidation: "Fleet consolidation",
  };
  return labels[ruleType] ?? ruleType;
}

export function formatEvidenceKey(key: string): string {
  return key
    .replace(/_/g, " ")
    .replace(/\bpct\b/gi, "%")
    .replace(/\busd\b/gi, "USD")
    .replace(/\bms\b/gi, "ms")
    .replace(/\bmu\b/gi, "MU")
    .replace(/\bcv\b/gi, "CV")
    .replace(/^\w/, (ch) => ch.toUpperCase());
}

export function formatEvidenceValue(key: string, value: EvidenceValue): string {
  if (value === null || value === undefined) {
    return "—";
  }
  if (typeof value === "boolean") {
    return value ? "Yes" : "No";
  }
  if (typeof value === "number") {
    if (key.endsWith("_usd") || key.endsWith("_cost") || key.endsWith("_spend")) {
      return formatCurrency(value);
    }
    if (key.endsWith("_pct") || key.includes("share")) {
      return formatPercent(value, 1);
    }
    return formatNumber(value);
  }
  if (Array.isArray(value)) {
    if (value.length === 0) {
      return "—";
    }
    return value
      .map((item) => {
        if (typeof item === "object" && item !== null) {
          return Object.entries(item)
            .map(([k, v]) => `${k}: ${v}`)
            .join(", ");
        }
        return String(item);
      })
      .join(" · ");
  }
  return String(value);
}
