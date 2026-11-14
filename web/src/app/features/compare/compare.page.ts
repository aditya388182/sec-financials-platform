import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatButtonToggleModule } from '@angular/material/button-toggle';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import type { ChartConfiguration } from 'chart.js';
import { catchError, map, of, startWith, Subject, switchMap } from 'rxjs';
import type { CompareResponse, Metric } from '../../api/types';
import { ApiService, Freq } from '../../core/api.service';
import { ChartComponent } from '../../shared/chart.component';
import { formatValue } from '../../shared/format';
import { StateComponent } from '../../shared/states.component';

type Load = { status: 'idle' } | { status: 'loading' } | { status: 'error' } | { status: 'done'; data: CompareResponse };
const COLORS = ['#0b57d0', '#e8710a', '#0f6d3a', '#a3261b'];
const DASHES = [[], [6, 3], [2, 2], [10, 4, 2, 4]];

@Component({
  selector: 'app-compare-page',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [FormsModule, MatFormFieldModule, MatInputModule, MatSelectModule, MatButtonModule, MatButtonToggleModule,
    ChartComponent, StateComponent],
  template: `
    <section class="page grid">
      <h1>Compare companies</h1>
      <form class="card row" (ngSubmit)="run()" aria-label="Compare form">
        <mat-form-field appearance="outline" subscriptSizing="dynamic">
          <mat-label>Tickers (2 to 4, comma separated)</mat-label>
          <input matInput name="tickers" data-cy="compare-tickers" [ngModel]="tickers()" (ngModelChange)="tickers.set($event)" required />
        </mat-form-field>
        <mat-form-field appearance="outline" subscriptSizing="dynamic">
          <mat-label>Metric</mat-label>
          <mat-select name="metric" data-cy="compare-metric" [ngModel]="metric()" (ngModelChange)="metric.set($event)">
            @for (m of metricList(); track m.metric) { <mat-option [value]="m.metric">{{ m.label }}</mat-option> }
          </mat-select>
        </mat-form-field>
        <mat-button-toggle-group aria-label="Frequency" [value]="freq()" (change)="freq.set($event.value)">
          <mat-button-toggle value="quarterly">Quarterly</mat-button-toggle>
          <mat-button-toggle value="annual">Annual</mat-button-toggle>
        </mat-button-toggle-group>
        <button mat-flat-button type="submit" data-cy="compare-run">Compare</button>
      </form>
      @if (inputError()) { <p class="err" role="alert">{{ inputError() }}</p> }
      @switch (load().status) {
        @case ('idle') { <app-state kind="empty" message="Enter 2 to 4 tickers and press Compare." /> }
        @case ('loading') { <app-state kind="loading" /> }
        @case ('error') { <app-state kind="error" message="The comparison could not be loaded." (retry)="run()" /> }
      }
      @if (result(); as r) {
        <div class="card">
          <h2>{{ r.label }} ({{ r.freq }})</h2>
          <app-chart [config]="chart()" [label]="'Line chart comparing ' + r.label + ' for ' + names()" data-cy="compare-chart" />
        </div>
        <div class="card table-wrap">
          <table class="data" data-cy="compare-table">
            <caption class="sr-only">{{ r.label }} by period</caption>
            <thead><tr><th scope="col">Period end</th>@for (s of r.series; track s.company?.cik) {<th scope="col" class="num">{{ s.company?.ticker }}</th>}</tr></thead>
            <tbody>
              @for (row of table(); track row.end) {
                <tr><th scope="row">{{ row.end }}</th>@for (v of row.values; track $index) {<td class="num">{{ fmt(v) }}</td>}</tr>
              }
            </tbody>
          </table>
        </div>
      }
    </section>
  `,
  styles: [`.err { color: var(--secfin-negative); }`],
})
export class ComparePage {
  private readonly api = inject(ApiService);
  protected readonly tickers = signal('AAPL, MSFT, META');
  protected readonly metric = signal('revenue');
  protected readonly freq = signal<Freq>('quarterly');
  protected readonly inputError = signal<string | null>(null);
  private readonly submit = new Subject<{ tickers: string[]; metric: string; freq: Freq }>();

  protected readonly metricList = toSignal(this.api.metrics().pipe(catchError(() => of<Metric[]>([]))), { initialValue: [] as Metric[] });

  protected readonly load = toSignal(this.submit.pipe(
    switchMap(q => this.api.compare(q.tickers, q.metric, q.freq).pipe(
      map(data => ({ status: 'done', data }) as Load),
      startWith<Load>({ status: 'loading' }),
      catchError(() => of<Load>({ status: 'error' })),
    )),
  ), { initialValue: { status: 'idle' } as Load });

  protected readonly result = computed(() => { const l = this.load(); return l.status === 'done' ? l.data : null; });
  protected readonly names = computed(() => (this.result()?.series ?? []).map(s => s.company?.ticker).join(', '));

  private readonly ends = computed(() => {
    const all = new Set<string>();
    for (const s of this.result()?.series ?? []) for (const p of s.points) if (p.period_end) all.add(p.period_end);
    return [...all].sort().slice(-16);
  });

  protected readonly table = computed(() => {
    const series = this.result()?.series ?? [];
    return [...this.ends()].reverse().map(end => ({ end, values: series.map(s => s.points.find(p => p.period_end === end)?.value ?? null) }));
  });

  protected readonly chart = computed<ChartConfiguration>(() => {
    const ends = this.ends();
    const r = this.result();
    return {
      type: 'line',
      data: {
        labels: ends,
        datasets: (r?.series ?? []).map((s, i) => ({
          label: s.company?.ticker ?? '', borderColor: COLORS[i], borderDash: DASHES[i],
          data: ends.map(e => s.points.find(p => p.period_end === e)?.value ?? null),
        })),
      },
      options: { spanGaps: true, scales: { y: { ticks: { callback: v => formatValue(Number(v), r?.unit) } } } },
    };
  });

  constructor() {
    queueMicrotask(() => this.run());
  }

  protected fmt(v: number | null): string {
    return formatValue(v, this.result()?.unit);
  }

  protected run(): void {
    const list = this.tickers().split(',').map(t => t.trim().toUpperCase()).filter(Boolean);
    if (list.length < 2 || list.length > 4) {
      this.inputError.set('Enter between 2 and 4 tickers.');
      return;
    }
    this.inputError.set(null);
    this.submit.next({ tickers: list, metric: this.metric(), freq: this.freq() });
  }
}
