import { ChangeDetectionStrategy, Component, ElementRef, effect, input, OnDestroy, viewChild } from '@angular/core';
import {
  BarController, BarElement, CategoryScale, Chart, ChartConfiguration, Filler, Legend, LinearScale, LineController,
  LineElement, PointElement, Tooltip,
} from 'chart.js';

Chart.register(BarController, BarElement, LineController, LineElement, PointElement, CategoryScale, LinearScale, Legend,
  Tooltip, Filler);

/**
 * Small Chart.js wrapper owned by this repo (no third-party Angular chart package to wait on at upgrades).
 * Creates the chart once, updates data and options in place when the config input changes, destroys it on teardown.
 * `label` is the accessible name; `summary` is a text alternative for screen readers.
 */
@Component({
  selector: 'app-chart',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <figure class="chart">
      <div class="canvas-box"><canvas #canvas role="img" [attr.aria-label]="label()"></canvas></div>
      @if (summary()) {
        <figcaption class="sr-only">{{ summary() }}</figcaption>
      }
    </figure>
  `,
  styles: [`.chart { margin: 0; } .canvas-box { position: relative; height: 260px; }`],
})
export class ChartComponent implements OnDestroy {
  readonly config = input.required<ChartConfiguration>();
  readonly label = input.required<string>();
  readonly summary = input<string>('');
  private readonly canvas = viewChild.required<ElementRef<HTMLCanvasElement>>('canvas');
  chart: Chart | null = null;

  constructor() {
    effect(() => {
      const cfg = this.config();
      const el = this.canvas().nativeElement;
      const options = { responsive: true, maintainAspectRatio: false, animation: false as const, ...cfg.options };
      if (!this.chart) {
        this.chart = new Chart(el, { ...cfg, options });
      } else {
        this.chart.data = cfg.data;
        this.chart.options = options;
        this.chart.update();
      }
    });
  }

  ngOnDestroy(): void {
    this.chart?.destroy();
    this.chart = null;
  }
}
