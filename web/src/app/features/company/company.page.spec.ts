import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideNativeDateAdapter } from '@angular/material/core';
import { provideRouter } from '@angular/router';
import { describe, expect, it } from 'vitest';
import type { CompanyProfile, FinancialsResponse } from '../../api/types';
import { CompanyPage } from './company.page';
import { kpis, periodRows } from './company.model';

const profile: CompanyProfile = {
  cik: 100493, ticker: 'TSN', name: 'TYSON FOODS, INC.', exchange: 'NYSE', sic: '2011', sic_description: 'Meat Packing Plants',
  fiscal_year_end: '1003', former_names: [], name_history: [], coverage: null,
};
const empty = (asOf: string | null): FinancialsResponse => ({ company: null, freq: 'quarterly', as_of: asOf, metrics: [] });

describe('CompanyPage', () => {
  it('reloads the financials with as_of when the date changes, and without it when cleared', async () => {
    TestBed.configureTestingModule({ providers: [provideHttpClient(), provideHttpClientTesting(), provideRouter([]), provideNativeDateAdapter()] });
    const http = TestBed.inject(HttpTestingController);
    const fixture = TestBed.createComponent(CompanyPage);
    fixture.componentRef.setInput('ticker', 'TSN');
    fixture.detectChanges();
    await fixture.whenStable();
    http.expectOne('/api/v1/companies/TSN').flush(profile);
    const first = http.expectOne(r => r.url === '/api/v1/companies/TSN/financials');
    expect(first.request.params.has('as_of')).toBe(false);
    first.flush(empty(null));

    (fixture.componentInstance as unknown as { setAsOf(d: Date | null): void }).setAsOf(new Date(2020, 11, 1));
    fixture.detectChanges();
    await fixture.whenStable();
    const second = http.expectOne(r => r.url === '/api/v1/companies/TSN/financials');
    expect(second.request.params.get('as_of')).toBe('2020-12-01');
    second.flush(empty('2020-12-01'));

    (fixture.componentInstance as unknown as { setAsOf(d: Date | null): void }).setAsOf(null);
    fixture.detectChanges();
    await fixture.whenStable();
    expect(http.expectOne(r => r.url === '/api/v1/companies/TSN/financials').request.params.has('as_of')).toBe(false);
  });
});

describe('company model', () => {
  it('builds newest-first rows and KPIs with year-over-year growth', () => {
    const pt = (end: string, label: string, v: number) => ({ period_end: end, fiscal_label: label, value: v } as never);
    const res = { metrics: [
      { metric: 'revenue', label: 'Revenue', unit: 'USD', points: [pt('2024-03-31', 'FY2024 Q1', 100), pt('2025-03-31', 'FY2025 Q1', 120)] },
      { metric: 'net_income', label: 'Net income', unit: 'USD', points: [pt('2025-03-31', 'FY2025 Q1', 12)] },
    ] } as unknown as FinancialsResponse;
    const rows = periodRows(res);
    expect(rows.map(r => r.label)).toEqual(['FY2025 Q1', 'FY2024 Q1']);
    const k = kpis(rows, 'quarterly');
    expect(k.revenueYoy).toBeCloseTo(0.2);
    expect(k.netMargin).toBeCloseTo(0.1);
  });
});
