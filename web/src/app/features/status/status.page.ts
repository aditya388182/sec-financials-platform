import { DatePipe, DecimalPipe } from '@angular/common';
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { toObservable, toSignal } from '@angular/core/rxjs-interop';
import { catchError, forkJoin, map, of, startWith, switchMap } from 'rxjs';
import type { CoverageResponse, PipelineStatus } from '../../api/types';
import { ApiService } from '../../core/api.service';
import { StateComponent } from '../../shared/states.component';

type Load = { status: 'loading' } | { status: 'error' } | { status: 'done'; s: PipelineStatus; c: CoverageResponse };

function num(o: Record<string, unknown> | null | undefined, k: string): number | null {
  const v = o?.[k];
  return typeof v === 'number' ? v : null;
}

@Component({
  selector: 'app-status-page',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [DatePipe, DecimalPipe, StateComponent],
  template: `
    <section class="page grid">
      <h1>Pipeline status</h1>
      @switch (load().status) {
        @case ('loading') { <app-state kind="loading" /> }
        @case ('error') { <app-state kind="error" message="The status could not be loaded." (retry)="reload.set(reload() + 1)" /> }
      }
      @if (status(); as s) {
        <div class="tiles">
          <div class="card"><div class="muted">Current data version</div><div class="big" data-cy="data-version">{{ s.data_version }}</div><div class="muted small">published {{ s.published_at | date: 'medium' }}</div></div>
          <div class="card"><div class="muted">Freshness</div><div class="big">{{ s.freshness?.hours_since_last_success ?? '—' }} h</div><div class="muted small">since the last successful run</div></div>
          <div class="card"><div class="muted">dbt tests (last publish)</div>
            <div class="big" data-cy="dbt-tests">{{ test('pass') }} pass · {{ test('warn') }} warn · {{ test('fail') }} fail</div>
            <div class="muted small">{{ unit('pass') }} unit tests pass · warehouse {{ s.warehouse_target }}</div></div>
          <div class="card"><div class="muted">Coverage, last 12 quarters</div><div class="big">{{ coverage()?.universe_coverage_pct ?? '—' }}%</div><div class="muted small">of company-quarters across 12 metrics</div></div>
        </div>

        <div class="card table-wrap">
          <h2>Last {{ s.runs.length }} runs</h2>
          <table class="data" data-cy="runs-table">
            <caption class="sr-only">Pipeline runs, newest first</caption>
            <thead><tr><th scope="col">Started (UTC)</th><th scope="col">Mode</th><th scope="col">Status</th><th scope="col" class="num">Duration</th><th scope="col" class="num">Changed companies</th><th scope="col" class="num">SEC requests</th><th scope="col" class="num">Facts</th><th scope="col">Error</th></tr></thead>
            <tbody>
              @for (r of s.runs; track r.run_id) {
                <tr>
                  <td>{{ r.started_at | date: 'yyyy-MM-dd HH:mm' : 'UTC' }}</td><td>{{ r.mode }}</td>
                  <td><span class="status" [class]="r.status">{{ statusText(r.status) }}</span></td>
                  <td class="num">{{ r.duration_seconds === null ? '—' : r.duration_seconds + ' s' }}</td>
                  <td class="num">{{ r.changed_ciks ?? '—' }}</td><td class="num">{{ r.requests ?? '—' }}</td>
                  <td class="num">{{ facts(r.rows) | number }}</td>
                  <td class="err-cell">{{ r.error }}</td>
                </tr>
              } @empty { <tr><td colspan="8" class="muted">No runs recorded yet.</td></tr> }
            </tbody>
          </table>
        </div>

        @if (coverage(); as c) {
          <div class="card table-wrap">
            <h2>Coverage by metric</h2>
            <table class="data" data-cy="coverage-table">
              <caption class="sr-only">Share of company-quarters with a value, last 12 calendar quarters</caption>
              <thead><tr><th scope="col">Metric</th><th scope="col" class="num">Coverage</th><th scope="col" class="num">Company-quarters</th><th scope="col" class="num">Derived quarters</th><th scope="col" class="num">Companies with a tag switch</th></tr></thead>
              <tbody>
                @for (m of c.per_metric; track m.metric) {
                  <tr>
                    <th scope="row">{{ m.metric }}</th>
                    <td class="num"><span class="bar" [style.width.px]="(m.coverage_pct ?? 0)" aria-hidden="true"></span> {{ m.coverage_pct }}%</td>
                    <td class="num">{{ m.quarters_present | number }} / {{ m.quarters_expected | number }}</td>
                    <td class="num">{{ m.derived_quarters | number }}</td><td class="num">{{ m.tag_switches }}</td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
        }
      }
    </section>
  `,
  styles: [`
    .tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; }
    .big { font-size: 22px; font-weight: 650; margin: 4px 0; }
    .small { font-size: 12px; }
    h2 { font-size: 17px; margin: 0 0 8px; }
    .status { padding: 0 6px; border-radius: 8px; border: 1px solid currentColor; }
    .status.success { color: var(--secfin-positive); } .status.failed { color: var(--secfin-negative); }
    .status.no_new_filings { color: var(--secfin-muted); } .status.running { color: var(--secfin-accent); }
    .bar { display: inline-block; height: 8px; background: var(--secfin-accent); border-radius: 4px; vertical-align: middle; }
    .err-cell { max-width: 320px; font-size: 12px; color: var(--secfin-negative); }
  `],
})
export class StatusPage {
  private readonly api = inject(ApiService);
  protected readonly reload = signal(0);
  protected readonly load = toSignal(toObservable(this.reload).pipe(
    switchMap(() => forkJoin({ s: this.api.status(), c: this.api.coverage() }).pipe(
      map(({ s, c }) => ({ status: 'done', s, c }) as Load),
      startWith<Load>({ status: 'loading' }),
      catchError(() => of<Load>({ status: 'error' })),
    )),
  ), { initialValue: { status: 'loading' } as Load });

  protected readonly status = computed(() => { const l = this.load(); return l.status === 'done' ? l.s : null; });
  protected readonly coverage = computed(() => { const l = this.load(); return l.status === 'done' ? l.c : null; });

  protected test(k: string): number | string {
    return num(this.status()?.dbt?.tests, k) ?? '—';
  }

  protected unit(k: string): number | string {
    return num(this.status()?.dbt?.unit_tests, k) ?? '—';
  }

  protected facts(rows: Record<string, unknown> | null): number | null {
    return num(rows, 'fact_rows');
  }

  protected statusText(s: string | null): string {
    return s === 'no_new_filings' ? 'no new filings' : (s ?? '');
  }
}
