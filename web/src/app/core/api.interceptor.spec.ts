import { HttpClient, HttpErrorResponse, HttpHeaders, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { MatSnackBar } from '@angular/material/snack-bar';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { apiInterceptor } from './api.interceptor';
import { ApiKeyStore } from './api-key.store';
import { problemMessage } from './problem';

describe('apiInterceptor', () => {
  let http: HttpClient;
  let ctrl: HttpTestingController;
  const open = vi.fn();

  beforeEach(() => {
    open.mockReset();
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withInterceptors([apiInterceptor])),
        provideHttpClientTesting(),
        { provide: MatSnackBar, useValue: { open } },
      ],
    });
    http = TestBed.inject(HttpClient);
    ctrl = TestBed.inject(HttpTestingController);
  });

  it('adds X-API-Key only for API calls when a key is saved', () => {
    TestBed.inject(ApiKeyStore).key.set('sfk_abc');
    http.get('/api/v1/metrics').subscribe();
    http.get('/assets/x.json').subscribe();
    expect(ctrl.expectOne('/api/v1/metrics').request.headers.get('X-API-Key')).toBe('sfk_abc');
    expect(ctrl.expectOne('/assets/x.json').request.headers.has('X-API-Key')).toBe(false);
  });

  it('shows a 429 Problem with the retry time and rethrows', () => {
    let seen: unknown;
    http.get('/api/v1/metrics').subscribe({ error: e => (seen = e) });
    ctrl.expectOne('/api/v1/metrics').flush(
      { title: 'Too many requests', detail: 'Rate limit of 60 requests per minute exceeded', code: 'RATE_LIMITED', retry_after_seconds: 30 },
      { status: 429, statusText: 'Too Many Requests', headers: { 'Retry-After': '30' } },
    );
    expect(open).toHaveBeenCalledWith('Rate limit of 60 requests per minute exceeded Try again in 30 s.', 'Dismiss', expect.anything());
    expect(seen).toBeInstanceOf(HttpErrorResponse);
  });

  it('lists every invalid field of a validation Problem', () => {
    http.get('/api/v1/screener').subscribe({ error: () => undefined });
    ctrl.expectOne('/api/v1/screener').flush(
      { detail: 'One or more parameters are invalid', code: 'VALIDATION_FAILED', errors: [{ field: 'limit', message: 'must be less than or equal to 50' }, { field: 'sic2', message: 'must be two digits' }] },
      { status: 400, statusText: 'Bad Request' },
    );
    expect(open.mock.calls[0][0]).toBe('One or more parameters are invalid: limit must be less than or equal to 50; sic2 must be two digits');
  });
});

describe('problemMessage', () => {
  it('explains network failures and non-Problem errors', () => {
    expect(problemMessage(new HttpErrorResponse({ status: 0 }))).toContain('Cannot reach the API');
    expect(problemMessage(new HttpErrorResponse({ status: 502, statusText: 'Bad Gateway', error: '<html>' })))
      .toBe('Request failed (502 Bad Gateway).');
  });

  it('falls back to the Retry-After header for 429 without retry_after_seconds', () => {
    const err = new HttpErrorResponse({ status: 429, error: { detail: 'Slow down.' }, headers: new HttpHeaders({ 'Retry-After': '5' }) });
    expect(problemMessage(err)).toBe('Slow down. Try again in 5 s.');
  });
});
