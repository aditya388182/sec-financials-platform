import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { FormControl, ReactiveFormsModule } from '@angular/forms';
import { MatAutocompleteModule, MatAutocompleteSelectedEvent } from '@angular/material/autocomplete';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { Router, RouterLink } from '@angular/router';
import { catchError, debounceTime, distinctUntilChanged, map, Observable, of, startWith, switchMap, tap } from 'rxjs';
import type { CompanySummary } from '../../api/types';
import { ApiService } from '../../core/api.service';
import { RecentStore } from '../../core/recent.store';

export interface SearchState { status: 'idle' | 'loading' | 'done' | 'error'; items: CompanySummary[] }

/**
 * Typeahead: debounceTime(250) waits for the user to pause, distinctUntilChanged drops repeats, switchMap cancels the
 * in-flight request when a newer query arrives, so a slow stale response can never overwrite a newer one.
 */
export function typeahead(queries: Observable<string>, search: (q: string) => Observable<CompanySummary[]>): Observable<SearchState> {
  return queries.pipe(
    map(q => q.trim()),
    debounceTime(250),
    distinctUntilChanged(),
    switchMap(q => q.length === 0
      ? of<SearchState>({ status: 'idle', items: [] })
      : search(q).pipe(
        map(items => ({ status: 'done', items }) as SearchState),
        startWith<SearchState>({ status: 'loading', items: [] }),
        catchError(() => of<SearchState>({ status: 'error', items: [] })),
      )),
  );
}

@Component({
  selector: 'app-search-page',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ReactiveFormsModule, MatAutocompleteModule, MatFormFieldModule, MatInputModule, RouterLink],
  template: `
    <section class="page hero">
      <h1>Clean quarterly and annual financials for about 500 large US companies</h1>
      <p class="muted">Built daily from SEC EDGAR filings: restatements kept, point-in-time values, derived values flagged.</p>
      <mat-form-field appearance="outline" class="search">
        <mat-label>Search by ticker or company name</mat-label>
        <input matInput type="search" data-cy="search-input" [formControl]="query" [matAutocomplete]="auto"
               autocomplete="off" aria-describedby="search-hint" />
        <mat-hint id="search-hint">For example AAPL, Microsoft or Tyson. Use the arrow keys to choose.</mat-hint>
        <mat-autocomplete #auto="matAutocomplete" (optionSelected)="open($event)" [autoActiveFirstOption]="true">
          @for (c of state().items; track c.cik) {
            <mat-option [value]="c.ticker" data-cy="search-option">
              <strong>{{ c.ticker }}</strong> <span class="muted">{{ c.name }}</span>
            </mat-option>
          }
          @if (state().status === 'done' && state().items.length === 0) {
            <mat-option disabled>No companies match.</mat-option>
          }
        </mat-autocomplete>
      </mat-form-field>
      <p class="sr-only" aria-live="polite">
        @switch (state().status) {
          @case ('loading') { Searching… }
          @case ('done') { {{ state().items.length }} results }
          @case ('error') { Search failed. }
        }
      </p>
      @if (state().status === 'error') {
        <p class="err" role="alert">Search failed. Check the message at the bottom of the page and try again.</p>
      }

      @if (recent.items().length > 0) {
        <h2>Recent companies</h2>
        <ul class="recent">
          @for (r of recent.items(); track r.ticker) {
            <li><a [routerLink]="['/company', r.ticker]">{{ r.ticker }}</a> <span class="muted">{{ r.name }}</span></li>
          }
        </ul>
      }
      <h2>Try</h2>
      <ul class="recent">
        <li><a routerLink="/company/AAPL">AAPL</a> <span class="muted">52/53-week fiscal year</span></li>
        <li><a routerLink="/company/TSN">TSN</a> <span class="muted">restated in a 10-K/A; try the as-of date</span></li>
        <li><a routerLink="/company/META">META</a> <span class="muted">renamed from Facebook</span></li>
        <li><a routerLink="/company/WMT">WMT</a> <span class="muted">fiscal year ends in January</span></li>
      </ul>
    </section>
  `,
  styles: [`
    .hero h1 { font-size: 28px; line-height: 1.25; margin: 24px 0 8px; }
    .search { width: 100%; max-width: 640px; margin-top: 16px; }
    .recent { list-style: none; padding: 0; display: grid; gap: 6px; }
    .err { color: var(--secfin-negative); }
  `],
})
export class SearchPage {
  private readonly api = inject(ApiService);
  private readonly router = inject(Router);
  protected readonly recent = inject(RecentStore);
  protected readonly query = new FormControl('', { nonNullable: true });
  protected readonly last = signal<CompanySummary[]>([]);

  protected readonly state = toSignal(
    typeahead(this.query.valueChanges, q => this.api.searchCompanies(q, 8).pipe(map(p => p.items), tap(items => this.last.set(items)))),
    { initialValue: { status: 'idle', items: [] } as SearchState },
  );

  protected open(e: MatAutocompleteSelectedEvent): void {
    const ticker = String(e.option.value);
    const c = this.last().find(x => x.ticker === ticker);
    if (c?.ticker) {
      this.recent.add({ ticker: c.ticker, name: c.name ?? c.ticker });
    }
    void this.router.navigate(['/company', ticker]);
  }
}
