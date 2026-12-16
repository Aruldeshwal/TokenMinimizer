import { formatConfidence } from "@/lib/format";

interface ConfidenceBarProps {
  score: number;
}

export function ConfidenceBar({ score }: ConfidenceBarProps) {
  const clamped = Math.max(0, Math.min(100, Math.round(score)));
  const barColor =
    clamped >= 85
      ? "bg-success"
      : clamped >= 70
        ? "bg-warning"
        : "bg-danger";
  const textColor =
    clamped >= 85
      ? "text-success"
      : clamped >= 70
        ? "text-warning"
        : "text-danger";

  return (
    <div className="flex items-center gap-2.5" aria-label={`Confidence ${clamped}%`}>
      <div className="h-1.5 w-16 overflow-hidden rounded-full bg-white/10">
        <div
          className={`h-full rounded-full transition-all ${barColor}`}
          style={{ width: `${clamped}%` }}
        />
      </div>
      <span className={`font-mono text-xs font-medium tabular-nums ${textColor}`}>
        {formatConfidence(clamped)}
      </span>
    </div>
  );
}
