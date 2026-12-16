import { formatConfidence, formatCurrency, formatNumber, formatPercent } from "@/lib/format";
import type { EvidenceValue } from "@/types/finops";

export interface BeforeAfterRow {
  metric: string;
  current: string;
  afterChange: string;
}

function num(ev: Record<string, EvidenceValue>, key: string): number | null {
  const val = ev[key];
  return typeof val === "number" && Number.isFinite(val) ? val : null;
}

function str(ev: Record<string, EvidenceValue>, key: string): string | null {
  const val = ev[key];
  return typeof val === "string" && val.length > 0 ? val : null;
}

export function buildBeforeAfterRows(
  ruleType: string,
  ev: Record<string, EvidenceValue>,
  confidenceScore: number
): BeforeAfterRow[] {
  const rows: BeforeAfterRow[] = [];

  const curCost = num(ev, "current_monthly_cost") ?? num(ev, "ondemand_monthly_cost");
  const projCost = num(ev, "projected_monthly_cost") ?? num(ev, "provisioned_monthly_cost");
  if (curCost !== null || projCost !== null) {
    rows.push({
      metric: "Monthly cost",
      current: curCost !== null ? formatCurrency(curCost) : "—",
      afterChange: projCost !== null ? formatCurrency(projCost) : "—",
    });
  }

  switch (ruleType) {
    case "infra_rightsizing": {
      const curType = str(ev, "current_instance_type");
      const tgtType = str(ev, "target_instance_type");
      rows.push({
        metric: "Instance type",
        current: curType ?? "—",
        afterChange: tgtType ?? "—",
      });
      const p95Cpu = num(ev, "p95_cpu_pct");
      const projCpu = num(ev, "projected_p95_cpu_pct");
      rows.push({
        metric: "p95 CPU",
        current: p95Cpu !== null ? formatPercent(p95Cpu) : "—",
        afterChange: projCpu !== null ? formatPercent(projCpu) : "—",
      });
      const p95Mem = num(ev, "p95_mem_pct");
      const projMem = num(ev, "projected_p95_mem_pct");
      rows.push({
        metric: "p95 memory",
        current: p95Mem !== null ? formatPercent(p95Mem) : "—",
        afterChange: projMem !== null ? formatPercent(projMem) : "—",
      });
      break;
    }
    case "infra_family_migration": {
      rows.push({
        metric: "Instance family",
        current: str(ev, "current_instance_type") ?? "x86_64",
        afterChange: str(ev, "target_instance_type") ?? "Graviton arm64",
      });
      const p95Cpu = num(ev, "p95_cpu_pct");
      rows.push({
        metric: "p95 CPU",
        current: p95Cpu !== null ? formatPercent(p95Cpu) : "—",
        afterChange: p95Cpu !== null ? formatPercent(p95Cpu) : "—",
      });
      break;
    }
    case "infra_schedule": {
      const offHrs = num(ev, "off_hours_per_week");
      rows.push({
        metric: "Active schedule",
        current: "168 hrs/wk (24x7)",
        afterChange: offHrs !== null ? `${168 - offHrs} hrs/wk (${str(ev, "active_window") ?? "window"})` : "—",
      });
      const offReq = num(ev, "offwindow_request_share_pct");
      rows.push({
        metric: "Off-window traffic",
        current: offReq !== null ? formatPercent(offReq) : "—",
        afterChange: "0.0% (stopped)",
      });
      break;
    }
    case "infra_commitment": {
      const cov = num(ev, "coverage_pct");
      rows.push({
        metric: "SP coverage",
        current: cov !== null ? formatPercent(cov) : "—",
        afterChange: "80.0% target floor",
      });
      const proposed = num(ev, "proposed_hourly_commitment");
      rows.push({
        metric: "Hourly commitment",
        current: formatCurrency(0),
        afterChange: proposed !== null ? `${formatCurrency(proposed)}/hr` : "—",
      });
      break;
    }
    case "infra_consolidation": {
      const gSize = num(ev, "group_size");
      const tgtCount = num(ev, "target_count");
      rows.push({
        metric: "Fleet count",
        current: gSize !== null ? `${formatNumber(gSize)} instances` : "—",
        afterChange:
          tgtCount !== null
            ? `${formatNumber(tgtCount)}x ${str(ev, "target_instance_type") ?? ""}`.trim()
            : "—",
      });
      const combCpu = num(ev, "combined_p95_cpu_pct");
      rows.push({
        metric: "Combined p95 CPU",
        current: "—",
        afterChange: combCpu !== null ? formatPercent(combCpu) : "—",
      });
      break;
    }
    case "ai_prompt_caching": {
      const pfx = num(ev, "prefix_tokens");
      const rep = num(ev, "repeat_prefix_rate_pct");
      rows.push({
        metric: "Prefix caching",
        current: pfx !== null ? `${formatNumber(pfx)} tokens uncached` : "Disabled",
        afterChange: rep !== null ? `${formatPercent(rep)} repeat @ 10% input` : "Enabled (5m TTL)",
      });
      const p95Lat = num(ev, "p95_latency_ms");
      rows.push({
        metric: "p95 latency",
        current: p95Lat !== null ? `${formatNumber(p95Lat)} ms` : "—",
        afterChange: p95Lat !== null ? `~${formatNumber(Math.round(p95Lat * 0.65))} ms` : "—",
      });
      break;
    }
    case "ai_model_routing": {
      rows.push({
        metric: "Serving model",
        current: str(ev, "source_model") ?? "—",
        afterChange: str(ev, "target_model") ?? "—",
      });
      const share = num(ev, "simple_request_share_pct");
      rows.push({
        metric: "Routed share",
        current: "0.0%",
        afterChange: share !== null ? formatPercent(share) : "—",
      });
      break;
    }
    case "ai_context_trimming": {
      const p50Ctx = num(ev, "p50_context_tokens");
      const rec = num(ev, "recovery_factor");
      rows.push({
        metric: "p50 context tokens",
        current: p50Ctx !== null ? formatNumber(p50Ctx) : "—",
        afterChange:
          p50Ctx !== null && rec !== null
            ? formatNumber(Math.round(p50Ctx - Math.max(0, p50Ctx - 2000) * rec))
            : "—",
      });
      break;
    }
    case "ai_retry_loop_waste": {
      const retries = num(ev, "retry_attempts");
      const loops = num(ev, "loop_repeats");
      rows.push({
        metric: "Duplicate attempts",
        current:
          retries !== null && loops !== null
            ? `${formatNumber(retries)} retries · ${formatNumber(loops)} loops`
            : "—",
        afterChange: "0 (guarded)",
      });
      break;
    }
    case "ai_batch_offload": {
      const share = num(ev, "async_request_share_pct");
      rows.push({
        metric: "Async billing mode",
        current: share !== null ? `${formatPercent(share)} on-demand` : "On-demand",
        afterChange: "Bedrock Batch (50% off)",
      });
      break;
    }
    case "ai_provisioned_throughput": {
      const mus = num(ev, "required_mu");
      rows.push({
        metric: "Throughput mode",
        current: "On-demand",
        afterChange: mus !== null ? `${formatNumber(mus)} Model Units (1-mo)` : "Provisioned",
      });
      break;
    }
    default:
      break;
  }

  rows.push({
    metric: "Confidence",
    current: "—",
    afterChange: formatConfidence(confidenceScore),
  });

  return rows;
}
