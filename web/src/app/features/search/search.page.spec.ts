import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { map, Subject } from 'rxjs';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiService } from '../../core/api.service';
import { SearchState, typeahead } from './search.page';

describe('typeahead', () => {
  let http: HttpTestingController;
  let api: ApiService;

  beforeEach(() => {
    vi.useFakeTimers();
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting()] });
    http = TestBed.inject(HttpTestingController);
    api = TestBed.inject(ApiService);
  });

  afterEach(() => {
    http.verify();
    vi.useRealTimers();
  });

  it('debounces, cancels the stale request and keeps only the newest result', () => {
    const queries = new Subject<string>();
    const states: SearchState[] = [];
    typeahead(queries, q => api.searchCompanies(q).pipe(map(p => p.items))).subscribe(s => states.push(s));
    queries.next('a');
    queries.next('ap');
    vi.advanceTimersByTime(249);
    http.expectNone(r => r.url === '/api/v1/companies');      // still debouncing
    vi.advanceTimersByTime(1);
    const first = http.expectOne(r => r.params.get('q') === 'ap');
    queries.next('apple');
    vi.advanceTimersByTime(250);
    const second = http.expectOne(r => r.params.get('q') === 'apple');
    expect(first.cancelled).toBe(true);                        // switchMap unsubscribed the stale request
    second.flush({ items: [{ cik: 320193, ticker: 'AAPL', name: 'Apple Inc.', exchange: 'Nasdaq', sic_description: null }], next_cursor: null });
    const last = states.at(-1);
    expect(last?.status).toBe('done');
  });

  it('drops repeated queries and clears on empty input', () => {
    const queries = new Subject<string>();
    const states: SearchState[] = [];
    typeahead(queries, q => api.searchCompanies(q).pipe(map(p => p.items))).subscribe(s => states.push(s));
    queries.next('msft');
    vi.advanceTimersByTime(300);
    http.expectOne(r => r.params.get('q') === 'msft').flush({ items: [], next_cursor: null });
    queries.next('msft ');                                     // trimmed: same query, no new request
    vi.advanceTimersByTime(300);
    http.expectNone(r => r.url === '/api/v1/companies');
    queries.next('');
    vi.advanceTimersByTime(300);
    expect(states.at(-1)).toEqual({ status: 'idle', items: [] });
  });

  it('reports errors as a state instead of breaking the stream', () => {
    const queries = new Subject<string>();
    const states: SearchState[] = [];
    typeahead(queries, q => api.searchCompanies(q).pipe(map(p => p.items))).subscribe(s => states.push(s));
    queries.next('x');
    vi.advanceTimersByTime(300);
    http.expectOne(() => true).flush({ detail: 'boom' }, { status: 500, statusText: 'Server Error' });
    expect(states.at(-1)?.status).toBe('error');
    queries.next('xy');
    vi.advanceTimersByTime(300);
    http.expectOne(() => true).flush({ items: [], next_cursor: null });
    expect(states.at(-1)?.status).toBe('done');
  });
});
