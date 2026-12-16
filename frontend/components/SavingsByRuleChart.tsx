"use client";

import { useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { formatCurrency, formatRuleLabel } from "@/lib/format";
import type { RecommendationCategory, RecommendationItem, RuleSavingsItem } from "@/types/finops";

interface SavingsByRuleChartProps {
  savingsByRule: RuleSavingsItem[];
  recommendations: RecommendationItem[];
  loading: boolean;
}

const RULE_PURPOSE: Record<string, string> = {
  ai_prompt_caching: "Enable 5-min prompt caching for repeated prefixes",
  ai_retry_loop_waste: "Eliminate retries and identical-prompt loops",
  ai_model_routing: "Route short structured tasks to economy/balanced models",
  ai_context_trimming: "Trim redundant retrieved context on short outputs",
  ai_batch_offload: "Move async requests to 50%-discounted batch pricing",
  ai_provisioned_throughput: "Reserve Model Units for steady high-volume throughput",
  infra_rightsizing: "Downsize over-provisioned compute using p95 headroom",
  infra_family_migration: "Migrate architecture-compatible x86 workloads to Graviton",
  infra_schedule: "Stop idle non-production resources outside active hours",
  infra_commitment: "Cover steady p10 compute floor with 1-yr Savings Plans",
  infra_consolidation: "Consolidate under-utilized instances into fewer nodes",
};

interface RuleDatum {
  ruleType: string;
  label: string;
  category: RecommendationCategory;
  savings: number;
  count: number;
  purpose: string;
}

export function SavingsByRuleChart({
  savingsByRule,
  recommendations,
  loading,
}: SavingsByRuleChartProps) {
  const [tableView, setTableView] = useState(false);

  const countByRule = new Map<string, number>();
  for (const rec of recommendations) {
    if (rec.status !== "resolved") {
      countByRule.set(rec.rule_type, (countByRule.get(rec.rule_type) ?? 0) + 1);
    }
  }

  const data: RuleDatum[] = [...savingsByRule]
    .sort((a, b) => b.savings - a.savings)
    .map((item) => ({
      ruleType: item.rule_type,
      label: formatRuleLabel(item.rule_type),
      category: item.category,
      savings: item.savings,
      count: countByRule.get(item.rule_type) ?? 0,
      purpose: RULE_PURPOSE[item.rule_type] ?? item.rule_type,
    }));

  const totalSavings = data.reduce((acc, d) => acc + d.savings, 0);

  return (
    <section
      aria-label={`Savings by rule, total ${formatCurrency(totalSavings)}`}
      className="flex min-h-[300px] flex-col rounded-card border border-border bg-surface p-4"
    >
      <div className="mb-3 flex items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold text-text-primary">Savings by rule</h2>
          <p className="text-xs text-text-muted">
            Purple: AI workloads · Teal: Cloud infrastructure
          </p>
        </div>
        <button
          type="button"
          onClick={() => setTableView((v) => !v)}
          className="rounded-badge border border-border px-2.5 py-1 text-xs text-text-muted hover:text-text-primary"
        >
          {tableView ? "View as chart" : "View as table"}
        </button>
      </div>

      {loading ? (
        <div className="h-[220px] animate-pulse rounded bg-white/5" />
      ) : data.length === 0 ? (
        <div className="flex h-[220px] items-center justify-center text-xs text-text-muted">
          No recommendations in this window.
        </div>
      ) : tableView ? (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-border text-text-muted">
              <tr>
                <th className="py-2 pr-2">Rule</th>
                <th className="py-2 pr-2">Category</th>
                <th className="py-2 text-right">Monthly savings</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {data.map((d) => (
                <tr key={d.ruleType}>
                  <td className="py-2 pr-2">{d.label}</td>
                  <td className="py-2 pr-2 uppercase text-text-muted">{d.category}</td>
                  <td className="py-2 text-right font-mono tabular-nums text-success">
                    {formatCurrency(d.savings)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="h-[220px] w-full">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart
              data={data}
              layout="vertical"
              margin={{ top: 4, right: 16, left: 8, bottom: 4 }}
            >
              <CartesianGrid stroke="rgba(255,255,255,0.06)" horizontal={false} />
              <XAxis
                type="number"
                tickFormatter={(v: number) => `$${Math.round(v / 1000)}k`}
                tick={{ fill: "#8B9BB0", fontSize: 11 }}
                axisLine={{ stroke: "rgba(255,255,255,0.08)" }}
                tickLine={false}
              />
              <YAxis
                type="category"
                dataKey="label"
                width={132}
                tick={{ fill: "#8B9BB0", fontSize: 11 }}
                axisLine={false}
                tickLine={false}
              />
              <Tooltip
                cursor={{ fill: "rgba(255,255,255,0.04)" }}
                content={({ active, payload }) => {
                  if (!active || !payload || payload.length === 0) {
                    return null;
                  }
                  const d = payload[0].payload as RuleDatum;
                  return (
                    <div className="max-w-xs rounded-badge border border-border bg-surface p-3 text-xs shadow-xl">
                      <div className="font-semibold text-text-primary">{d.label}</div>
                      <div className="mt-1 text-text-muted">{d.purpose}</div>
                      <div className="mt-1.5 flex items-center justify-between gap-4">
                        <span className="font-mono font-semibold text-success">
                          {formatCurrency(d.savings)}/mo
                        </span>
                        <span className="text-text-muted">
                          {d.count} {d.count === 1 ? "item" : "items"}
                        </span>
                      </div>
                    </div>
                  );
                }}
              />
              <Bar dataKey="savings" radius={[0, 4, 4, 0]}>
                {data.map((entry) => (
                  <Cell
                    key={entry.ruleType}
                    fill={entry.category === "ai" ? "#7C5CFF" : "#2AA1AF"}
                  />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </section>
  );
}
