import type { FinancialsResponse, Point } from '../../api/types';
import type { CsvValue } from '../../shared/csv';

export interface PeriodRow { periodEnd: string; label: string; cells: Record<string, Point | undefined> }

/** One row per period end (newest first) with the point of every metric for that period. */
export function periodRows(res: FinancialsResponse): PeriodRow[] {
  const rows = new Map<string, PeriodRow>();
  for (const s of res.metrics) {
    for (const p of s.points) {
      if (!p.period_end || !s.metric) continue;
      const row = rows.get(p.period_end) ?? { periodEnd: p.period_end, label: p.fiscal_label ?? p.period_end, cells: {} };
      row.cells[s.metric] = p;
      rows.set(p.period_end, row);
    }
  }
  return [...rows.values()].sort((a, b) => b.periodEnd.localeCompare(a.periodEnd));
}

export function value(row: PeriodRow | undefined, metric: string): number | null {
  return row?.cells[metric]?.value ?? null;
}

export function ratio(num: number | null, den: number | null): number | null {
  return num === null || den === null || den === 0 ? null : num / den;
}

export interface Kpis {
  label: string | null; revenue: number | null; netIncome: number | null; grossMargin: number | null;
  operatingMargin: number | null; netMargin: number | null; revenueYoy: number | null;
}

/** KPIs from the newest period that has revenue; YoY compares with the same fiscal period one year earlier. */
export function kpis(rows: PeriodRow[], freq: 'quarterly' | 'annual'): Kpis {
  const latest = rows.find(r => value(r, 'revenue') !== null);
  const empty: Kpis = { label: null, revenue: null, netIncome: null, grossMargin: null, operatingMargin: null, netMargin: null, revenueYoy: null };
  if (!latest) return empty;
  const rev = value(latest, 'revenue');
  const quarter = latest.label.split(' ')[1] ?? '';
  const fy = Number(latest.label.slice(2, 6));
  const priorLabel = freq === 'annual' ? `FY${fy - 1}` : `FY${fy - 1} ${quarter}`;
  const prior = rows.find(r => r.label === priorLabel);
  const prev = value(prior, 'revenue');
  return {
    label: latest.label,
    revenue: rev,
    netIncome: value(latest, 'net_income'),
    grossMargin: ratio(value(latest, 'gross_profit'), rev),
    operatingMargin: ratio(value(latest, 'operating_income'), rev),
    netMargin: ratio(value(latest, 'net_income'), rev),
    revenueYoy: prev === null || rev === null || prev === 0 ? null : (rev - prev) / Math.abs(prev),
  };
}

export function csvRows(rows: PeriodRow[], metrics: string[]): { header: string[]; rows: CsvValue[][] } {
  return {
    header: ['period_end', 'fiscal_label', ...metrics.flatMap(m => [m, `${m}_derived`, `${m}_restated`, `${m}_tag`])],
    rows: rows.map(r => [r.periodEnd, r.label, ...metrics.flatMap(m => {
      const p = r.cells[m];
      return [p?.value ?? null, p?.derived ?? null, p?.restated ?? null, p?.tag_used ?? null];
    })]),
  };
}
