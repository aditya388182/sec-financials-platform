import { ChangeDetectionStrategy, Component, input, output } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatProgressBarModule } from '@angular/material/progress-bar';

/** Loading, empty and error states, used on every page. */
@Component({
  selector: 'app-state',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatProgressBarModule, MatButtonModule],
  template: `
    @switch (kind()) {
      @case ('loading') {
        <div role="status" aria-live="polite">
          <mat-progress-bar mode="indeterminate" aria-label="Loading" />
          <p class="muted">{{ message() || 'Loading…' }}</p>
        </div>
      }
      @case ('empty') {
        <p class="muted" role="status">{{ message() || 'Nothing to show.' }}</p>
      }
      @case ('error') {
        <div class="error" role="alert">
          <p><strong>Something went wrong.</strong> {{ message() }}</p>
          <button mat-stroked-button type="button" (click)="retry.emit()">Try again</button>
        </div>
      }
    }
  `,
  styles: [`.error { border: 1px solid var(--secfin-negative); border-radius: 8px; padding: 12px; background: #fff5f4; }`],
})
export class StateComponent {
  readonly kind = input.required<'loading' | 'empty' | 'error'>();
  readonly message = input<string>('');
  readonly retry = output<void>();
}
