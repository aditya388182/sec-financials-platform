import { ChangeDetectionStrategy, Component } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatToolbarModule } from '@angular/material/toolbar';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';

@Component({
  selector: 'app-root',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterOutlet, RouterLink, RouterLinkActive, MatToolbarModule, MatButtonModule],
  template: `
    <a class="skip" href="#main">Skip to content</a>
    <header>
      <mat-toolbar class="bar">
        <a class="brand" routerLink="/">SEC Financials</a>
        <nav aria-label="Main">
          <a mat-button routerLink="/" routerLinkActive="active" [routerLinkActiveOptions]="{ exact: true }" ariaCurrentWhenActive="page">Search</a>
          <a mat-button routerLink="/compare" routerLinkActive="active" ariaCurrentWhenActive="page">Compare</a>
          <a mat-button routerLink="/screener" routerLinkActive="active" ariaCurrentWhenActive="page">Screener</a>
          <a mat-button routerLink="/status" routerLinkActive="active" ariaCurrentWhenActive="page">Pipeline status</a>
          <a mat-button routerLink="/developers" routerLinkActive="active" ariaCurrentWhenActive="page">API</a>
        </nav>
      </mat-toolbar>
    </header>
    <main id="main" tabindex="-1"><router-outlet /></main>
    <footer class="page muted">Data: SEC EDGAR XBRL filings (US government work). Not investment advice.</footer>
  `,
  styles: [`
    .bar { gap: 16px; flex-wrap: wrap; height: auto; min-height: 64px; background: var(--secfin-surface); border-bottom: 1px solid var(--secfin-border); }
    .brand { font-weight: 700; color: var(--secfin-text); text-decoration: none; margin-right: 8px; }
    nav { display: flex; flex-wrap: wrap; }
    .active { text-decoration: underline; text-underline-offset: 4px; }
    .skip { position: absolute; left: -999px; top: 0; }
    .skip:focus { left: 8px; z-index: 10; background: #fff; padding: 8px; }
    main { min-height: 70vh; outline: none; }
    footer { font-size: 13px; }
  `],
})
export class App {}
