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
import { formatCurrency } from "@/lib/format";
import type { RecommendationItem, ServiceSpendItem } from "@/types/finops";

interface SpendChartProps {
  spendByService: ServiceSpendItem[];
  recommendations: RecommendationItem[];
  loading: boolean;
}

interface ChartDatum {
  serviceKey: string;
  label: string;
  current: number;
  projected: number;
  delta: number;
  recCount: number;
  isUnattributed: boolean;
}

export function SpendChart({ spendByService, recommendations, loading }: SpendChartProps) {
  const [tableView, setTableView] = useState(false);

  const activeByService = new Map<string, { savings: number; count: number }>();
  for (const rec of recommendations) {
    if (rec.status === "pending" || rec.status === "accepted") {
      const prev = activeByService.get(rec.service_name) ?? { savings: 0, count: 0 };
      activeByService.set(rec.service_name, {
        savings: prev.savings + rec.estimated_monthly_savings,
        count: prev.count + 1,
      });
    }
  }

  const data: ChartDatum[] = spendByService.map((item) => {
    const current = Number((item.infra_spend + item.ai_spend).toFixed(2));
    const agg = activeByService.get(item.service_name) ?? { savings: 0, count: 0 };
    const projected = Math.max(0, Number((current - agg.savings).toFixed(2)));
    return {
      serviceKey: item.service_name,
      label: item.service_name === "unattributed" ? "Untagged / shadow AI" : item.service_name,
      current,
      projected,
      delta: Number((current - projected).toFixed(2)),
      recCount: agg.count,
      isUnattributed: item.service_name === "unattributed",
    };
  });

  const totalCurrent = data.reduce((acc, d) => acc + d.current, 0);

  return (
    <section
      aria-label={`Spend vs projected by service, total ${formatCurrency(totalCurrent)}`}
      className="flex min-h-[300px] flex-col rounded-card border border-border bg-surface p-4"
    >
      <div className="mb-3 flex items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold text-text-primary">
            Spend vs projected by service
          </h2>
          <p className="text-xs text-text-muted">
            Current 30-day run rate vs projected after pending and accepted savings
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
          No spend data in this window.
        </div>
      ) : tableView ? (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-border text-text-muted">
              <tr>
                <th className="py-2 pr-2">Service</th>
                <th className="py-2 pr-2 text-right">Current</th>
                <th className="py-2 pr-2 text-right">Projected</th>
                <th className="py-2 text-right">Delta</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {data.map((d) => (
                <tr key={d.serviceKey}>
                  <td className="py-2 pr-2">{d.label}</td>
                  <td className="py-2 pr-2 text-right font-mono tabular-nums">
                    {formatCurrency(d.current)}
                  </td>
                  <td className="py-2 pr-2 text-right font-mono tabular-nums text-success">
                    {formatCurrency(d.projected)}
                  </td>
                  <td className="py-2 text-right font-mono tabular-nums">
                    -{formatCurrency(d.delta)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="h-[220px] w-full">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data} margin={{ top: 8, right: 12, left: 4, bottom: 8 }}>
              <CartesianGrid stroke="rgba(255,255,255,0.06)" vertical={false} />
              <XAxis
                dataKey="label"
                tick={{ fill: "#8B9BB0", fontSize: 11 }}
                axisLine={{ stroke: "rgba(255,255,255,0.08)" }}
                tickLine={false}
              />
              <YAxis
                tickFormatter={(v: number) => `$${Math.round(v / 1000)}k`}
                tick={{ fill: "#8B9BB0", fontSize: 11 }}
                axisLine={false}
                tickLine={false}
                width={48}
              />
              <Tooltip
                cursor={{ fill: "rgba(255,255,255,0.04)" }}
                content={({ active, payload }) => {
                  if (!active || !payload || payload.length === 0) {
                    return null;
                  }
                  const d = payload[0].payload as ChartDatum;
                  return (
                    <div className="rounded-badge border border-border bg-surface p-3 text-xs shadow-xl">
                      <div className="font-semibold text-text-primary">{d.label}</div>
                      <div className="mt-1 space-y-0.5 text-text-muted">
                        <div>
                          Current:{" "}
                          <span className="font-mono text-text-primary">
                            {formatCurrency(d.current)}
                          </span>
                        </div>
                        <div>
                          Projected:{" "}
                          <span className="font-mono text-success">
                            {formatCurrency(d.projected)}
                          </span>
                        </div>
                        <div>
                          Savings delta:{" "}
                          <span className="font-mono text-success">
                            -{formatCurrency(d.delta)}
                          </span>
                        </div>
                        <div>Active recommendations: {d.recCount}</div>
                      </div>
                    </div>
                  );
                }}
              />
              <Bar dataKey="current" name="Current spend" radius={[4, 4, 0, 0]}>
                {data.map((entry) => (
                  <Cell
                    key={`cur-${entry.serviceKey}`}
                    fill={entry.isUnattributed ? "#64748B" : "#3B4A63"}
                  />
                ))}
              </Bar>
              <Bar dataKey="projected" name="Projected spend" radius={[4, 4, 0, 0]}>
                {data.map((entry) => (
                  <Cell
                    key={`proj-${entry.serviceKey}`}
                    fill={entry.isUnattributed ? "#94A3B8" : "#2FBF71"}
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
