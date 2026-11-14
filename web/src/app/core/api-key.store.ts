import { Injectable, signal } from '@angular/core';
import { readStorage, writeStorage } from './storage';

const KEY = 'secfin.apiKey';

@Injectable({ providedIn: 'root' })
export class ApiKeyStore {
  readonly key = signal<string | null>(readStorage(KEY));

  save(value: string | null): void {
    this.key.set(value);
    writeStorage(KEY, value);
  }
}
