import { Injectable, signal } from '@angular/core';
import { readStorage, writeStorage } from './storage';

export interface RecentCompany { ticker: string; name: string }
const KEY = 'secfin.recent';

function load(): RecentCompany[] {
  try {
    const parsed: unknown = JSON.parse(readStorage(KEY) ?? '[]');
    return Array.isArray(parsed)
      ? parsed.filter((x): x is RecentCompany => typeof x?.ticker === 'string' && typeof x?.name === 'string').slice(0, 6)
      : [];
  } catch {
    return [];
  }
}

@Injectable({ providedIn: 'root' })
export class RecentStore {
  readonly items = signal<RecentCompany[]>(load());

  add(c: RecentCompany): void {
    const next = [c, ...this.items().filter(x => x.ticker !== c.ticker)].slice(0, 6);
    this.items.set(next);
    writeStorage(KEY, JSON.stringify(next));
  }
}
