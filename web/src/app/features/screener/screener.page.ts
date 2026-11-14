import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatSelectModule } from '@angular/material/select';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { catchError, of } from 'rxjs';
import type { Metric, ScreenerItem } from '../../api/types';
import { ApiService } from '../../core/api.service';
import { formatValue } from '../../shared/format';
import { StateComponent } from '../../shared/states.component';

@Component({
  selector: 'app-screener-page',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [FormsModule, RouterLink, MatFormFieldModule, MatInputModule, MatSelectModule, MatButtonModule, StateComponent],
  template: `
    <section class="page grid">
      <h1>Screener</h1>
      <p class="muted">Filter companies by their latest annual value. Amounts in US dollars (EPS in dollars per share).</p>
      <form class="card row" (ngSubmit)="search()" aria-label="Screener filters">
        <mat-form-field appearance="outline" subscriptSizing="dynamic">
          <mat-label>Metric</mat-label>
          <mat-select name="metric" data-cy="screener-metric" [ngModel]="metric()" (ngModelChange)="metric.set($event)">
            @for (m of metricList(); track m.metric) { <mat-option [value]="m.metric">{{ m.label }}</mat-option> }
          </mat-select>
        </mat-form-field>
        <mat-form-field appearance="outline" subscriptSizing="dynamic">
          <mat-label>Minimum</mat-label>
          <input matInput type="number" name="min" data-cy="screener-min" [ngModel]="min()" (ngModelChange)="min.set($event)" />
        </mat-form-field>
        <mat-form-field appearance="outline" subscriptSizing="dynamic">
          <mat-label>Maximum</mat-label>
          <input matInput type="number" name="max" [ngModel]="max()" (ngModelChange)="max.set($event)" />
        </mat-form-field>
        <mat-form-field appearance="outline" subscriptSizing="dynamic">
          <mat-label>2-digit SIC (optional)</mat-label>
          <input matInput name="sic2" inputmode="numeric" maxlength="2" [ngModel]="sic2()" (ngModelChange)="sic2.set($event)" />
        </mat-form-field>
        <button mat-flat-button type="submit" data-cy="screener-run">Apply</button>
      </form>
      @if (error()) { <app-state kind="error" message="The screener could not be loaded." (retry)="search()" /> }
      @if (loading() && items().length === 0) { <app-state kind="loading" /> }
      @if (!loading() && !error() && items().length === 0) { <app-state kind="empty" message="No companies match these filters." /> }
      @if (items().length > 0) {
        <div class="card table-wrap">
          <table class="data" data-cy="screener-table">
            <caption class="sr-only">Companies ordered by latest annual value, highest first</caption>
            <thead><tr><th scope="col">#</th><th scope="col">Company</th><th scope="col">SIC</th><th scope="col">Fiscal year</th><th scope="col" class="num">Value</th></tr></thead>
            <tbody>
              @for (r of items(); track r.cik; let i = $index) {
                <tr data-cy="screener-row">
                  <td>{{ i + 1 }}</td>
                  <td><a [routerLink]="['/company', r.ticker]">{{ r.ticker }}</a> <span class="muted">{{ r.name }}</span></td>
                  <td>{{ r.sic2 }}</td><td>{{ r.fiscal_label }}</td>
                  <td class="num">{{ fmt(r.value) }}@if (r.derived) {<span class="badge derived">derived</span>}</td>
                </tr>
              }
            </tbody>
          </table>
          <p class="muted" role="status">{{ items().length }} shown</p>
          @if (next()) {
            <button mat-stroked-button type="button" (click)="more()" [disabled]="loading()" data-cy="screener-more">Load more</button>
          }
        </div>
      }
    </section>
  `,
})
export class ScreenerPage {
  private readonly api = inject(ApiService);
  protected readonly metric = signal('revenue');
  protected readonly min = signal<number | null>(null);
  protected readonly max = signal<number | null>(null);
  protected readonly sic2 = signal('');
  protected readonly items = signal<ScreenerItem[]>([]);
  protected readonly next = signal<string | null>(null);
  protected readonly loading = signal(false);
  protected readonly error = signal(false);
  private unit: string | null = 'USD';
  /** Page size: 20, or ?limit=1..50 (the e2e suite pages through the 5-company fixture with ?limit=2). */
  private readonly pageSize = Math.min(50, Math.max(1, Number(inject(ActivatedRoute).snapshot.queryParamMap.get('limit')) || 20));

  protected readonly metricList = toSignal(this.api.metrics().pipe(catchError(() => of<Metric[]>([]))), { initialValue: [] as Metric[] });

  constructor() {
    this.search();
  }

  protected fmt(v: number | null): string {
    return formatValue(v, this.unit);
  }

  protected search(): void {
    this.items.set([]);
    this.next.set(null);
    this.fetch(null);
  }

  protected more(): void {
    this.fetch(this.next());
  }

  /** Keyset paging: the next page starts after the last row's (value, cik); rows are appended, never re-fetched. */
  private fetch(cursor: string | null): void {
    this.loading.set(true);
    this.error.set(false);
    this.api.screener({ metric: this.metric(), min: this.min(), max: this.max(), sic2: this.sic2() || null, limit: this.pageSize, cursor })
      .subscribe({
        next: page => {
          this.unit = page.unit;
          this.items.update(cur => [...cur, ...page.items]);
          this.next.set(page.next_cursor);
          this.loading.set(false);
        },
        error: () => {
          this.loading.set(false);
          this.error.set(true);
        },
      });
  }
}
