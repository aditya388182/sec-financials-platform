import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';
import type {
  CompanyPage, CompanyProfile, CompareResponse, CoverageResponse, FinancialsResponse, HistoryResponse, KeyRequest,
  KeyResponse, Metric, PipelineStatus, ScreenerPage,
} from '../api/types';

export type Freq = 'quarterly' | 'annual';

function params(values: Record<string, string | number | null | undefined>): HttpParams {
  let p = new HttpParams();
  for (const [k, v] of Object.entries(values)) {
    if (v !== null && v !== undefined && v !== '') {
      p = p.set(k, String(v));
    }
  }
  return p;
}

/** Typed access to /api/v1. Request and response types come only from the generated OpenAPI schema. */
@Injectable({ providedIn: 'root' })
export class ApiService {
  private readonly http = inject(HttpClient);
  private readonly base = '/api/v1';

  searchCompanies(q: string, limit = 8, cursor?: string | null): Observable<CompanyPage> {
    return this.http.get<CompanyPage>(`${this.base}/companies`, { params: params({ q, limit, cursor }) });
  }

  company(ticker: string): Observable<CompanyProfile> {
    return this.http.get<CompanyProfile>(`${this.base}/companies/${encodeURIComponent(ticker)}`);
  }

  financials(ticker: string, opts: { metrics?: string[]; freq: Freq; asOf?: string | null; from?: string | null; to?: string | null }):
    Observable<FinancialsResponse> {
    return this.http.get<FinancialsResponse>(`${this.base}/companies/${encodeURIComponent(ticker)}/financials`, {
      params: params({ metrics: opts.metrics?.join(','), freq: opts.freq, as_of: opts.asOf, from: opts.from, to: opts.to }),
    });
  }

  history(ticker: string, metric: string, periodEnd: string, freq: Freq): Observable<HistoryResponse> {
    return this.http.get<HistoryResponse>(`${this.base}/companies/${encodeURIComponent(ticker)}/financials/history`, {
      params: params({ metric, period_end: periodEnd, freq }),
    });
  }

  compare(tickers: string[], metric: string, freq: Freq): Observable<CompareResponse> {
    return this.http.get<CompareResponse>(`${this.base}/compare`, { params: params({ tickers: tickers.join(','), metric, freq }) });
  }

  screener(q: { metric: string; min?: number | null; max?: number | null; sic2?: string | null; limit?: number; cursor?: string | null }):
    Observable<ScreenerPage> {
    return this.http.get<ScreenerPage>(`${this.base}/screener`, { params: params(q) });
  }

  metrics(): Observable<Metric[]> {
    return this.http.get<Metric[]>(`${this.base}/metrics`);
  }

  status(): Observable<PipelineStatus> {
    return this.http.get<PipelineStatus>(`${this.base}/pipeline/status`);
  }

  coverage(): Observable<CoverageResponse> {
    return this.http.get<CoverageResponse>(`${this.base}/coverage`);
  }

  createKey(body: KeyRequest): Observable<KeyResponse> {
    return this.http.post<KeyResponse>(`${this.base}/keys`, body);
  }
}
