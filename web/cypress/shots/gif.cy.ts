// Frames for docs/demo.gif (make gif): search -> company -> as-of change. Viewport screenshots at each step.
const frame = (n: number) => cy.screenshot(`gif-${String(n).padStart(2, '0')}`, { capture: 'viewport', overwrite: true });

describe('demo gif frames', () => {
  it('search, company, as-of', () => {
    cy.viewport(1100, 760);
    cy.visit('/');
    frame(1);
    cy.get('[data-cy=search-input]').type('tys');
    cy.get('[data-cy=search-option]').should('contain', 'TSN');
    frame(2);
    cy.get('[data-cy=search-input]').type('{downarrow}{enter}');
    cy.get('[data-cy=company-name]').should('contain', 'TYSON');
    cy.get('[data-cy=chart-bars] canvas').should('be.visible');
    cy.wait(400);
    frame(3);
    cy.get('[data-cy=freq-toggle]').contains('Annual').click();
    cy.get('[data-cy=cell-net_income-2020-10-03]').should('contain', '$2.06B');
    cy.get('[data-cy=values-table]').scrollIntoView({ offset: { top: -120, left: 0 } });
    cy.wait(300);
    frame(4);
    cy.scrollTo('top');
    cy.contains('mat-label', 'As of date').click();
    cy.focused().type('12/01/2020{enter}');
    cy.get('[data-cy=cell-net_income-2020-10-03]').should('contain', '$2.14B');
    cy.wait(300);
    frame(5);
    cy.get('[data-cy=values-table]').scrollIntoView({ offset: { top: -120, left: 0 } });
    cy.get('[data-cy=cell-net_income-2020-10-03]').click();
    cy.get('[data-cy=footnote]').scrollIntoView({ offset: { top: -300, left: 0 } });
    cy.wait(300);
    frame(6);
  });
});
