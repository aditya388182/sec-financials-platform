import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialogModule } from '@angular/material/dialog';
import { catchError, map, of, startWith } from 'rxjs';
import type { HistoryResponse } from '../../api/types';
import { ApiService, Freq } from '../../core/api.service';
import { formatValue } from '../../shared/format';
import { StateComponent } from '../../shared/states.component';

export interface HistoryDialogData { ticker: string; metric: string; label: string; periodEnd: string; freq: Freq; unit: string }

type Load = { status: 'loading' } | { status: 'error' } | { status: 'done'; data: HistoryResponse };

/** Every reported version of one value, oldest first (the restatement view). */
@Component({
  selector: 'app-history-dialog',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [MatDialogModule, MatButtonModule, StateComponent],
  template: `
    <h2 mat-dialog-title>{{ data.label }} for the period ending {{ data.periodEnd }}: every reported version</h2>
    <mat-dialog-content>
      @switch (load().status) {
        @case ('loading') { <app-state kind="loading" /> }
        @case ('error') { <app-state kind="error" message="The history could not be loaded." /> }
      }
      @if (versions(); as vs) {
        <div class="table-wrap">
          <table class="data" data-cy="history-table">
            <caption class="sr-only">Versions of {{ data.label }}, oldest first</caption>
            <thead><tr><th scope="col">Filed</th><th scope="col">Form</th><th scope="col" class="num">Value</th><th scope="col">Tag</th><th scope="col">Filing</th></tr></thead>
            <tbody>
              @for (v of vs; track v.accn) {
                <tr>
                  <td>{{ v.filed }}</td><td>{{ v.form }}</td><td class="num">{{ fmt(v.value) }}</td>
                  <td><code>{{ v.tag_used }}</code>@if (v.derived) {<span class="badge derived">derived</span>}</td>
                  <td>@if (v.filing_url) {<a [href]="v.filing_url" target="_blank" rel="noopener">{{ v.accn }}</a>}</td>
                </tr>
              }
            </tbody>
          </table>
        </div>
      }
    </mat-dialog-content>
    <mat-dialog-actions align="end"><button mat-button mat-dialog-close type="button">Close</button></mat-dialog-actions>
  `,
})
export class HistoryDialog {
  protected readonly data = inject<HistoryDialogData>(MAT_DIALOG_DATA);
  private readonly api = inject(ApiService);
  protected readonly load = toSignal(
    this.api.history(this.data.ticker, this.data.metric, this.data.periodEnd, this.data.freq).pipe(
      map(d => ({ status: 'done', data: d }) as Load),
      startWith<Load>({ status: 'loading' }),
      catchError(() => of<Load>({ status: 'error' })),
    ),
    { initialValue: { status: 'loading' } as Load },
  );

  protected versions() {
    const l = this.load();
    return l.status === 'done' ? l.data.versions : null;
  }

  protected fmt(v: number | null): string {
    return formatValue(v, this.data.unit);
  }
}
