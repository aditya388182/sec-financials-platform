// End-to-end flows against the running stack (real API and Postgres). Accessibility is checked on every page with
// cypress-axe: 0 serious or critical violations.

describe('search -> company -> chart', () => {
  it('finds a company with the keyboard and shows its charts and table', () => {
    cy.visit('/');
    cy.get('h1').should('contain', 'financials');
    cy.a11y();
    cy.get('[data-cy=search-input]').type('aapl');
    cy.get('[data-cy=search-option]').should('have.length.at.least', 1).first().should('contain', 'AAPL');
    cy.get('[data-cy=search-input]').type('{downarrow}{enter}');
    cy.location('pathname').should('eq', '/company/AAPL');
    cy.get('[data-cy=company-name]').should('contain', 'Apple');
    cy.get('[data-cy=chart-bars] canvas').should('be.visible');
    cy.get('[data-cy=values-table] tbody tr').should('have.length.at.least', 4);
    cy.get('[data-cy=kpi-revenue]').invoke('text').should('match', /\$\d/);
    cy.a11y();
  });

  it('opens the footnote and the history dialog for a restated value', () => {
    cy.visit('/company/TSN');
    cy.get('[data-cy=freq-toggle]').contains('Annual').click();
    cy.get('[data-cy=cell-net_income-2020-10-03]').should('contain', '$2.06B').click();
    cy.get('[data-cy=footnote]').should('contain', 'NetIncomeLoss').and('contain', 'first reported as $2.14B');
    cy.get('[data-cy=history-open]').click();
    cy.get('[data-cy=history-table] tbody tr').should('have.length.at.least', 2);
    cy.get('[data-cy=history-table]').should('contain', '10-K/A');
    cy.a11y('mat-dialog-container');
  });
});

describe('as-of date', () => {
  it('changes a value to what was known on that date', () => {
    cy.visit('/company/TSN');
    cy.get('[data-cy=freq-toggle]').contains('Annual').click();
    cy.get('[data-cy=cell-net_income-2020-10-03]').should('contain', '$2.06B');
    cy.contains('mat-label', 'As of date').click();
    cy.focused().should('have.attr', 'data-cy', 'asof-input').type('12/01/2020{enter}');
    cy.contains('Showing what was known on');
    cy.get('[data-cy=cell-net_income-2020-10-03]').should('contain', '$2.14B').and('not.contain', 'R');
    cy.get('[data-cy=asof-input]').clear().type('03/01/2021{enter}');
    cy.get('[data-cy=cell-net_income-2020-10-03]').should('contain', '$2.06B').and('contain', 'R');
    cy.get('[data-cy=asof-clear]').click();
    cy.contains('Showing what was known on').should('not.exist');
    cy.a11y();
  });
});

describe('compare', () => {
  it('compares 2-4 companies on one metric', () => {
    cy.visit('/compare');
    cy.get('[data-cy=compare-chart] canvas').should('be.visible');
    cy.get('[data-cy=compare-table] thead th').should('have.length', 4);
    cy.get('[data-cy=compare-tickers]').clear().type('AAPL, MSFT');
    cy.get('[data-cy=compare-run]').click();
    cy.get('[data-cy=compare-table] thead th').should('have.length', 3);
    cy.a11y();
  });
});

describe('screener', () => {
  it('pages with "load more" (keyset)', () => {
    cy.visit('/screener?limit=2');
    cy.get('[data-cy=screener-row]').should('have.length', 2);
    cy.get('[data-cy=screener-more]').click();
    cy.get('[data-cy=screener-row]').should('have.length', 4);
    cy.get('[data-cy=screener-row]').then(rows => {
      const tickers = [...rows].map(r => r.querySelector('a')?.textContent);
      expect(new Set(tickers).size).to.eq(4);
      const values = [...rows].map(r => r.querySelector('td.num')?.textContent ?? '');
      expect(values.every(v => v.startsWith('$'))).to.eq(true);
    });
    cy.a11y();
  });
});

describe('pipeline status and API pages', () => {
  it('shows runs, dbt results, coverage and the data version', () => {
    cy.visit('/status');
    cy.get('[data-cy=data-version]').invoke('text').should('match', /\d+/);
    cy.get('[data-cy=runs-table] tbody tr').should('have.length.at.least', 1);
    cy.get('[data-cy=coverage-table] tbody tr').should('have.length', 12);
    cy.get('[data-cy=dbt-tests]').should('contain', 'pass');
    cy.a11y();
  });

  it('creates an API key and shows it once', () => {
    cy.visit('/developers');
    cy.a11y();
    cy.contains('mat-label', 'Label').click();
    cy.focused().should('have.attr', 'data-cy', 'key-label').type('e2e test');
    cy.get('[data-cy=key-create]').click();
    cy.get('[data-cy=key-value]').invoke('text').should('match', /^sfk_/);
    cy.a11y();
  });
});

describe('errors are shown to the user', () => {
  it('shows a 429 with its retry time (stubbed)', () => {
    // a company no earlier test opened: responses are cacheable (max-age=60), so a cached one would bypass the stub
    cy.intercept('GET', '/api/v1/companies/NVDA', {
      statusCode: 429,
      headers: { 'content-type': 'application/problem+json', 'retry-after': '30' },
      body: { title: 'Too many requests', status: 429, detail: 'Rate limit of 60 requests per minute exceeded', code: 'RATE_LIMITED', retry_after_seconds: 30 },
    });
    cy.visit('/company/NVDA');
    cy.contains('Rate limit of 60 requests per minute exceeded Try again in 30 s.').should('be.visible');
    cy.contains('This company could not be loaded.');
    cy.a11y();
  });
});
