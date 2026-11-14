// Screenshots of every page with real data (make screenshots). Not part of the e2e suite.
const shot = (name: string) => cy.screenshot(name, { capture: 'fullPage', overwrite: true });

describe('page screenshots', () => {
  it('search', () => {
    cy.visit('/');
    cy.get('[data-cy=search-input]').type('micro');
    cy.get('[data-cy=search-option]').should('have.length.at.least', 1);
    shot('01-search');
  });

  it('company', () => {
    cy.visit('/company/AAPL');
    cy.get('[data-cy=chart-bars] canvas').should('be.visible');
    cy.get('[data-cy=values-table] tbody tr').should('have.length.at.least', 4);
    cy.wait(500);
    shot('02-company');
  });

  it('company as-of with history', () => {
    cy.visit('/company/TSN');
    cy.get('[data-cy=freq-toggle]').contains('Annual').click();
    cy.contains('mat-label', 'As of date').click();
    cy.focused().type('12/01/2020{enter}');
    cy.get('[data-cy=cell-net_income-2020-10-03]').should('contain', '$2.14B').click();
    cy.wait(500);
    shot('03-company-as-of');
    cy.get('[data-cy=asof-clear]').click();
    cy.get('[data-cy=cell-net_income-2020-10-03]').click();
    cy.get('[data-cy=history-open]').click();
    cy.get('[data-cy=history-table] tbody tr').should('have.length.at.least', 2);
    cy.screenshot('04-restatement-history', { overwrite: true });
  });

  it('compare', () => {
    cy.visit('/compare');
    cy.get('[data-cy=compare-chart] canvas').should('be.visible');
    cy.wait(500);
    shot('05-compare');
  });

  it('screener', () => {
    cy.visit('/screener');
    cy.get('[data-cy=screener-row]').should('have.length', 20);
    shot('06-screener');
  });

  it('pipeline status', () => {
    cy.visit('/status');
    cy.get('[data-cy=coverage-table] tbody tr').should('have.length', 12);
    shot('07-pipeline-status');
  });

  it('api', () => {
    cy.visit('/developers');
    shot('08-api');
  });
});
