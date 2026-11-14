import { TestBed } from '@angular/core/testing';
import type { ChartConfiguration } from 'chart.js';
import { describe, expect, it, vi } from 'vitest';

const instances: { data: unknown; options: unknown; update: ReturnType<typeof vi.fn>; destroy: ReturnType<typeof vi.fn> }[] = [];

vi.mock('chart.js', () => {
  class Chart {
    static register = vi.fn();
    data: unknown;
    options: unknown;
    update = vi.fn();
    destroy = vi.fn();
    constructor(_el: unknown, cfg: { data: unknown; options: unknown }) {
      this.data = cfg.data;
      this.options = cfg.options;
      instances.push(this);
    }
  }
  const stub = {};
  return { Chart, BarController: stub, BarElement: stub, CategoryScale: stub, Filler: stub, Legend: stub, LinearScale: stub,
    LineController: stub, LineElement: stub, PointElement: stub, Tooltip: stub };
});

const { ChartComponent } = await import('./chart.component');

const cfg = (values: number[]): ChartConfiguration => ({ type: 'bar', data: { labels: values.map(String), datasets: [{ label: 'x', data: values }] } });

describe('ChartComponent', () => {
  it('creates one chart, updates it in place on new data and destroys it on teardown', () => {
    const fixture = TestBed.createComponent(ChartComponent);
    fixture.componentRef.setInput('config', cfg([1, 2]));
    fixture.componentRef.setInput('label', 'Revenue chart');
    fixture.detectChanges();
    expect(instances).toHaveLength(1);
    expect(fixture.nativeElement.querySelector('canvas').getAttribute('aria-label')).toBe('Revenue chart');

    fixture.componentRef.setInput('config', cfg([3, 4, 5]));
    fixture.detectChanges();
    expect(instances).toHaveLength(1);                     // no second chart
    expect(instances[0].update).toHaveBeenCalledTimes(1);
    expect((instances[0].data as { labels: string[] }).labels).toEqual(['3', '4', '5']);
    expect((instances[0].options as { animation: boolean }).animation).toBe(false);

    fixture.destroy();
    expect(instances[0].destroy).toHaveBeenCalledTimes(1);
  });
});
