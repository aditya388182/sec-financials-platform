import { describe, expect, it } from 'vitest';
import { csvRows } from '../features/company/company.model';
import { toCsv } from './csv';

describe('toCsv', () => {
  it('quotes commas, quotes and newlines and leaves nulls empty', () => {
    const csv = toCsv(['name', 'value', 'note'], [['Meta Platforms, Inc.', 1.5, 'said "hi"'], ['x', null, 'a\nb']]);
    expect(csv).toBe('name,value,note\r\n"Meta Platforms, Inc.",1.5,"said ""hi"""\r\nx,,"a\nb"\r\n');
  });

  it('exports each metric with its derived, restated and tag columns', () => {
    const rows = [{ periodEnd: '2024-12-31', label: 'FY2024 Q4', cells: { revenue: {
      value: 10, derived: true, restated: false, tag_used: 'Revenues',
    } as never } }];
    const c = csvRows(rows, ['revenue']);
    expect(c.header).toEqual(['period_end', 'fiscal_label', 'revenue', 'revenue_derived', 'revenue_restated', 'revenue_tag']);
    expect(toCsv(c.header, c.rows).split('\r\n')[1]).toBe('2024-12-31,FY2024 Q4,10,true,false,Revenues');
  });
});
