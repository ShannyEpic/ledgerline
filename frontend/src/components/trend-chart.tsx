"use client";

import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { SeriesPoint } from "@/lib/api";
import { formatValue, unitOf } from "@/lib/format";

const COLORS = ["#0d6e5a", "#2563eb", "#d97706", "#9333ea", "#dc2626", "#0891b2", "#4d7c0f"];

/** One line per company, x = period end. */
export function TrendChart({ metric, points }: { metric: string; points: SeriesPoint[] }) {
  const unit = unitOf(metric);
  const companies = [...new Set(points.map((p) => p.company_name))];
  const byDate = new Map<string, Record<string, number | string>>();
  for (const p of points) {
    const row = byDate.get(p.period_end) ?? { period_end: p.period_end };
    row[p.company_name] = p.value;
    byDate.set(p.period_end, row);
  }
  const data = [...byDate.values()].sort((a, b) =>
    String(a.period_end).localeCompare(String(b.period_end)),
  );

  return (
    <ResponsiveContainer width="100%" height={300}>
      <LineChart data={data} margin={{ top: 8, right: 16, bottom: 0, left: 8 }}>
        <CartesianGrid stroke="#e2e8f0" vertical={false} />
        <XAxis
          dataKey="period_end"
          tick={{ fontSize: 12, fill: "#64748b" }}
          tickFormatter={(d: string) =>
            new Date(d + "T00:00:00").toLocaleDateString("en-US", { month: "short", year: "2-digit" })
          }
        />
        <YAxis
          tick={{ fontSize: 12, fill: "#64748b" }}
          width={72}
          tickFormatter={(v: number) => formatValue(v, unit)}
        />
        <Tooltip
          formatter={(v) => formatValue(Number(v), unit, false)}
          labelFormatter={(d) => `Period ending ${d}`}
        />
        <Legend wrapperStyle={{ fontSize: 12 }} />
        {companies.map((c, i) => (
          <Line
            key={c}
            type="monotone"
            dataKey={c}
            stroke={COLORS[i % COLORS.length]}
            strokeWidth={2}
            dot={{ r: 3 }}
            connectNulls
          />
        ))}
      </LineChart>
    </ResponsiveContainer>
  );
}
