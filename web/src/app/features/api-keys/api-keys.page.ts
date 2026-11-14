import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import type { KeyResponse } from '../../api/types';
import { ApiKeyStore } from '../../core/api-key.store';
import { ApiService } from '../../core/api.service';

@Component({
  selector: 'app-api-keys-page',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [FormsModule, MatFormFieldModule, MatInputModule, MatButtonModule],
  template: `
    <section class="page grid">
      <h1>API</h1>
      <div class="card">
        <h2>Rate limits</h2>
        <ul>
          <li>Without a key: <strong>60 requests per minute</strong> per IP address.</li>
          <li>With an <code>X-API-Key</code> header: <strong>600 requests per minute</strong> per key. At most 3 keys per IP per day.</li>
          <li>Every response has <code>X-RateLimit-Limit</code> and <code>X-RateLimit-Remaining</code>; over the limit you get 429 with <code>Retry-After</code>.</li>
        </ul>
        <p>Full reference: <a href="/api/docs" target="_blank" rel="noopener">Swagger UI</a> · <a href="/api/v1/openapi.json" target="_blank" rel="noopener">OpenAPI JSON</a></p>
      </div>
      <form class="card" (ngSubmit)="create()" aria-label="Create an API key">
        <h2>Create a key</h2>
        <mat-form-field appearance="outline" class="wide">
          <mat-label>Label (what the key is for)</mat-label>
          <input matInput name="label" data-cy="key-label" maxlength="60" required [ngModel]="label()" (ngModelChange)="label.set($event)" />
        </mat-form-field>
        <button mat-flat-button type="submit" [disabled]="busy() || !label().trim()" data-cy="key-create">Create key</button>
        @if (created(); as k) {
          <div class="key" role="status" data-cy="key-created">
            <p><strong>Your key (shown only once):</strong></p>
            <p class="row"><code data-cy="key-value">{{ k.key }}</code>
              <button mat-stroked-button type="button" (click)="copy(k.key ?? '')">{{ copied() ? 'Copied' : 'Copy' }}</button></p>
            <p class="muted">{{ k.note }} This browser now sends it with every request.</p>
          </div>
        }
        @if (store.key()) {
          <p class="muted">A key is saved in this browser. <button mat-button type="button" (click)="store.save(null)">Forget it</button></p>
        }
      </form>
      <div class="card">
        <h2>Examples</h2>
        <pre><code>curl -s '{{ origin }}/api/v1/companies?q=apple'
curl -s '{{ origin }}/api/v1/companies/AAPL/financials?metrics=revenue,net_income&freq=quarterly'
curl -s '{{ origin }}/api/v1/companies/TSN/financials?metrics=net_income&freq=annual&as_of=2020-12-01'
curl -s -H 'X-API-Key: YOUR_KEY' '{{ origin }}/api/v1/screener?metric=revenue&limit=10'
curl -s -i -H 'If-None-Match: "ETAG"' '{{ origin }}/api/v1/companies/AAPL'   # 304 when unchanged</code></pre>
      </div>
    </section>
  `,
  styles: [`.wide { width: 100%; max-width: 420px; } h2 { font-size: 17px; margin: 0 0 8px; }
    .key { margin-top: 12px; background: var(--secfin-warn-bg); padding: 12px; border-radius: 8px; }
    code { word-break: break-all; } pre { overflow-x: auto; background: #f1f3f6; padding: 12px; border-radius: 8px; }`],
})
export class ApiKeysPage {
  private readonly api = inject(ApiService);
  protected readonly store = inject(ApiKeyStore);
  protected readonly label = signal('');
  protected readonly busy = signal(false);
  protected readonly created = signal<KeyResponse | null>(null);
  protected readonly copied = signal(false);
  protected readonly origin = globalThis.location?.origin ?? '';

  protected create(): void {
    this.busy.set(true);
    this.api.createKey({ label: this.label().trim() }).subscribe({
      next: k => {
        this.created.set(k);
        if (k.key) this.store.save(k.key);
        this.busy.set(false);
      },
      error: () => this.busy.set(false), // the interceptor already told the user why
    });
  }

  protected copy(key: string): void {
    void navigator.clipboard?.writeText(key).then(() => this.copied.set(true), () => this.copied.set(false));
  }
}
