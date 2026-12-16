import type { RecommendationStatus } from "@/types/finops";

interface StatusPillProps {
  status: RecommendationStatus;
}

const STATUS_STYLES: Record<RecommendationStatus, { label: string; cls: string }> = {
  pending: {
    label: "Pending",
    cls: "border-border bg-surface-elevated text-text-primary",
  },
  accepted: {
    label: "Accepted",
    cls: "border-success/35 bg-success/15 text-success",
  },
  rejected: {
    label: "Rejected",
    cls: "border-border bg-white/5 text-text-muted",
  },
  resolved: {
    label: "Resolved",
    cls: "border-border/60 bg-transparent text-text-muted opacity-70",
  },
};

export function StatusPill({ status }: StatusPillProps) {
  const style = STATUS_STYLES[status];
  return (
    <span
      className={`inline-flex items-center rounded-badge border px-2 py-0.5 text-xs font-medium ${style.cls}`}
    >
      {style.label}
    </span>
  );
}
