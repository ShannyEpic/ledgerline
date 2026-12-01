import type { Unit } from "./api";

export const METRIC_LABELS: Record<string, string> = {
  revenue: "Revenue",
  gross_profit: "Gross Profit",
  gross_margin_pct: "Gross Margin %",
  ebitda: "EBITDA",
  ebitda_margin_pct: "EBITDA Margin %",
  net_income: "Net Income",
  operating_cash_flow: "Operating Cash Flow",
  capex: "CapEx",
  cash_balance: "Cash",
  total_debt: "Total Debt",
  arr: "ARR",
  headcount: "Headcount",
  customer_count: "Customers",
};

export const METRIC_ORDER = Object.keys(METRIC_LABELS);

export const METRIC_UNITS: Record<string, Unit> = {
  gross_margin_pct: "percent",
  ebitda_margin_pct: "percent",
  headcount: "count",
  customer_count: "count",
};
export const unitOf = (metric: string): Unit => METRIC_UNITS[metric] ?? "currency";

export function formatValue(value: number, unit: Unit, compact = true): string {
  if (unit === "percent") return `${value.toFixed(1)}%`;
  if (unit === "count") return Math.round(value).toLocaleString("en-US");
  const abs = Math.abs(value);
  const sign = value < 0 ? "-" : "";
  if (compact) {
    if (abs >= 1e9) return `${sign}$${(abs / 1e9).toFixed(2)}B`;
    if (abs >= 1e6) return `${sign}$${(abs / 1e6).toFixed(2)}M`;
    if (abs >= 1e3) return `${sign}$${(abs / 1e3).toFixed(0)}K`;
  }
  return `${sign}$${abs.toLocaleString("en-US", { maximumFractionDigits: 0 })}`;
}

export const FLAG_TEXT: Record<string, string> = {
  citation_not_found: "Quote not found in document",
  page_corrected: "Cited page was wrong (auto-corrected)",
  value_not_in_quote: "Number not present in quote",
  unit_mismatch: "Unit differs from taxonomy",
  conflicting_values: "Document reports conflicting values",
  margin_inconsistent: "Margin disagrees with profit / revenue",
  suspicious_scale: "Implausibly small — scale may be missing",
  percent_out_of_range: "Percentage outside ±100",
};

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

export function timeAgo(iso: string): string {
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return `${Math.floor(s / 86400)}d ago`;
}
