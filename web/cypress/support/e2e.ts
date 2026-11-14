import 'cypress-axe';
import type { Result } from 'axe-core';

declare global {
  // eslint-disable-next-line @typescript-eslint/no-namespace
  namespace Cypress {
    interface Chainable {
      /** cypress-axe check that fails on any serious or critical violation and logs every violation found. */
      a11y(context?: string): Chainable<void>;
    }
  }
}

function report(violations: Result[]): void {
  cy.task('log', `${violations.length} accessibility violation(s)`);
  for (const v of violations) {
    cy.task('log', `[${v.impact}] ${v.id}: ${v.help} (${v.nodes.length} nodes) ${v.nodes.map(n => n.target.join(' ')).join(' | ')}`);
  }
}

Cypress.Commands.add('a11y', (context?: string) => {
  cy.injectAxe();
  cy.checkA11y(context ?? null, { includedImpacts: ['serious', 'critical'] }, report);
});
