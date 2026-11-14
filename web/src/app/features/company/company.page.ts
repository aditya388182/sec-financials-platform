import { ChangeDetectionStrategy, Component, computed, inject, input, signal } from '@angular/core';
import { toObservable, toSignal } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatDatepickerModule } from '@angular/material/datepicker';
import { MatDialog } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { RouterLink } from '@angular/router';
import type { ChartConfiguration } from 'chart.js';
import { catchError, combineLatest, map, of, startWith, switchMap } from 'rxjs';
import type { CompanyProfile, FinancialsResponse, Point } from '../../api/types';
import { ApiService, Freq } from '../../core/api.service';
import { RecentStore } from '../../core/recent.store';
import { ChartComponent } from '../../shared/chart.component';
import { downloadCsv, toCsv } from '../../shared/csv';
import { formatPct, formatValue, isoDate } from '../../shared/format';
import { StateComponent } from '../../shared/states.component';
import { csvRows, kpis, PeriodRow, periodRows, ratio, value } from './company.model';
import { HistoryDialog, HistoryDialogData } from './history-dialog';

type Load<T> = { status: 'loading' } | { status: 'error' } | { status: 'done'; data: T };

const TABLE_METRICS = ['revenue', 'cost_of_revenue', 'gross_profit', 'operating_income', 'net_income', 'eps_diluted',
  'operating_cash_flow', 'cash', 'total_assets', 'total_liabilities', 'stockholders_equity', 'liabilities_and_equity'];

interface Selected { row: PeriodRow; metric: string; label: string; unit: string; point: Point }

@Component({
  selector: 'app-company-page',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [FormsModule, RouterLink, MatButtonModule, MatButtonToggleModule, MatDatepickerModule, MatFormFieldModule,
    MatInputModule, ChartComponent, StateComponent],
  templateUrl: './company.page.html',
  styleUrl: './company.page.scss',
})
export class CompanyPage {
  readonly ticker = input.required<string>();
  private readonly api = inject(ApiService);
  private readonly dialog = inject(MatDialog);
  private readonly recent = inject(RecentStore);

  protected readonly freq = signal<Freq>('quarterly');
  protected readonly asOf = signal<Date | null>(null);
  protected readonly selected = signal<Selected | null>(null);
  private readonly reload = signal(0);
  protected readonly maxDate = new Date();

  protected readonly profile = toSignal(toObservable(computed(() => ({ t: this.ticker(), r: this.reload() }))).pipe(
    switchMap(({ t }) => this.api.company(t).pipe(
      map(data => {
        if (data.ticker && data.name) this.recent.add({ ticker: data.ticker, name: data.name });
        return { status: 'done', data } as Load<CompanyProfile>;
      }),
      startWith<Load<CompanyProfile>>({ status: 'loading' }),
      catchError(() => of<Load<CompanyProfile>>({ status: 'error' })),
    )),
  ), { initialValue: { status: 'loading' } as Load<CompanyProfile> });

  /** Reloads whenever ticker, frequency or the as-of date changes; switchMap drops stale responses. */
  protected readonly financials = toSignal(combineLatest([
    toObservable(this.ticker), toObservable(this.freq), toObservable(this.asOf), toObservable(this.reload),
  ]).pipe(
    switchMap(([t, freq, asOf]) => this.api.financials(t, { freq, asOf: isoDate(asOf) }).pipe(
      map(data => ({ status: 'done', data }) as Load<FinancialsResponse>),
      startWith<Load<FinancialsResponse>>({ status: 'loading' }),
      catchError(() => of<Load<FinancialsResponse>>({ status: 'error' })),
    )),
  ), { initialValue: { status: 'loading' } as Load<FinancialsResponse> });

  protected readonly data = computed(() => { const f = this.financials(); return f.status === 'done' ? f.data : null; });
  protected readonly company = computed(() => { const p = this.profile(); return p.status === 'done' ? p.data : null; });
  protected readonly rows = computed(() => { const d = this.data(); return d ? periodRows(d) : []; });
  protected readonly tableRows = computed(() => this.rows().slice(0, this.freq() === 'quarterly' ? 12 : 10));
  protected readonly kpi = computed(() => kpis(this.rows(), this.freq()));
  protected readonly units = computed(() => {
    const u: Record<string, { label: string; unit: string }> = {};
    for (const s of this.data()?.metrics ?? []) if (s.metric) u[s.metric] = { label: s.label ?? s.metric, unit: s.unit ?? 'USD' };
    return u;
  });
  protected readonly metrics = TABLE_METRICS;

  private readonly chronological = computed(() => [...this.rows()].reverse().slice(-(this.freq() === 'quarterly' ? 16 : 12)));

  protected readonly barsConfig = computed<ChartConfiguration>(() => {
    const rows = this.chronological();
    return {
      type: 'bar',
      data: {
        labels: rows.map(r => r.label),
        datasets: [
          { label: 'Revenue', data: rows.map(r => value(r, 'revenue')), backgroundColor: '#0b57d0' },
          { label: 'Net income', data: rows.map(r => value(r, 'net_income')), backgroundColor: '#e8710a' },
        ],
      },
      options: { scales: { y: { ticks: { callback: v => formatValue(Number(v), 'USD') } } } },
    };
  });

  protected readonly marginsConfig = computed<ChartConfiguration>(() => {
    const rows = this.chronological();
    const series = (m: string) => rows.map(r => { const x = ratio(value(r, m), value(r, 'revenue')); return x === null ? null : x * 100; });
    return {
      type: 'line',
      data: {
        labels: rows.map(r => r.label),
        datasets: [
          { label: 'Gross margin %', data: series('gross_profit'), borderColor: '#0b57d0', pointStyle: 'circle' },
          { label: 'Operating margin %', data: series('operating_income'), borderColor: '#0f6d3a', pointStyle: 'rect', borderDash: [6, 3] },
          { label: 'Net margin %', data: series('net_income'), borderColor: '#a3261b', pointStyle: 'triangle', borderDash: [2, 2] },
        ],
      },
      options: { spanGaps: true, scales: { y: { ticks: { callback: v => `${v}%` } } } },
    };
  });

  protected readonly growthConfig = computed<ChartConfiguration>(() => {
    const all = this.rows();
    const rows = this.chronological();
    const lag = this.freq() === 'quarterly' ? 4 : 1;
    const growth = rows.map(r => {
      const i = all.indexOf(r);
      const prev = all[i + lag];
      const cur = value(r, 'revenue');
      const p = value(prev, 'revenue');
      return cur === null || p === null || p === 0 ? null : ((cur - p) / Math.abs(p)) * 100;
    });
    return {
      type: 'line',
      data: { labels: rows.map(r => r.label), datasets: [{ label: 'Revenue growth vs a year earlier %', data: growth, borderColor: '#5b3cc4' }] },
      options: { spanGaps: true, scales: { y: { ticks: { callback: v => `${v}%` } } } },
    };
  });

  protected readonly chartSummary = computed(() => {
    const k = this.kpi();
    return k.label ? `Latest period ${k.label}: revenue ${formatValue(k.revenue, 'USD')}, net income ${formatValue(k.netIncome, 'USD')}.` : '';
  });

  protected fmt(v: number | null | undefined, metric: string): string {
    return formatValue(v ?? null, this.units()[metric]?.unit ?? 'USD');
  }

  protected readonly pct = formatPct;

  protected setFreq(f: Freq): void {
    this.freq.set(f);
    this.selected.set(null);
  }

  protected setAsOf(d: Date | null): void {
    this.asOf.set(d);
    this.selected.set(null);
  }

  protected retry(): void {
    this.reload.update(n => n + 1);
  }

  protected select(row: PeriodRow, metric: string): void {
    const point = row.cells[metric];
    const u = this.units()[metric];
    if (point && u) this.selected.set({ row, metric, label: u.label, unit: u.unit, point });
  }

  protected openHistory(s: Selected): void {
    const data: HistoryDialogData = { ticker: this.ticker(), metric: s.metric, label: s.label, periodEnd: s.row.periodEnd,
      freq: this.freq(), unit: s.unit };
    this.dialog.open(HistoryDialog, { data, width: '760px', maxWidth: '95vw' });
  }

  protected exportCsv(): void {
    const c = csvRows(this.rows(), TABLE_METRICS);
    const asOf = isoDate(this.asOf());
    downloadCsv(`${this.ticker()}-${this.freq()}${asOf ? `-asof-${asOf}` : ''}.csv`, toCsv(c.header, c.rows));
  }
}
