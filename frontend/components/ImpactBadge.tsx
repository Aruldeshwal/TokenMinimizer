import type { PerformanceImpact } from "@/types/finops";

interface ImpactBadgeProps {
  impact: PerformanceImpact;
  summary?: string;
}

const IMPACT_STYLES: Record<PerformanceImpact, { label: string; cls: string }> = {
  low: {
    label: "Low risk",
    cls: "border-success/30 bg-success/10 text-success",
  },
  medium: {
    label: "Medium risk",
    cls: "border-warning/30 bg-warning/10 text-warning",
  },
  high: {
    label: "High risk",
    cls: "border-danger/30 bg-danger/10 text-danger",
  },
};

export function ImpactBadge({ impact, summary }: ImpactBadgeProps) {
  const style = IMPACT_STYLES[impact];
  return (
    <span
      title={summary}
      className={`inline-flex items-center rounded-badge border px-2 py-0.5 text-xs font-medium ${style.cls}`}
    >
      {style.label}
    </span>
  );
}
