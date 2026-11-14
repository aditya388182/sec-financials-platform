// Layout check: no page-level horizontal scroll at desktop and phone widths (wide tables scroll inside their card).
const pages = ['/', '/company/TSN', '/compare', '/screener', '/status', '/developers'];

for (const [w, h] of [[1100, 760], [390, 844]] as const) {
  describe(`no horizontal page scroll at ${w}px`, () => {
    for (const p of pages) {
      it(p, () => {
        cy.viewport(w, h);
        cy.visit(p);
        cy.get('main').should('exist');
        cy.wait(1500);
        cy.document().then(doc => {
          const vw = doc.documentElement.clientWidth;
          const wide = [...doc.querySelectorAll<HTMLElement>('body *')]
            .filter(el => el.getBoundingClientRect().right > vw + 1 && !el.closest('.table-wrap, .cdk-overlay-container'))
            .slice(0, 5)
            .map(el => `${el.tagName.toLowerCase()}.${[...el.classList].join('.')} right=${Math.round(el.getBoundingClientRect().right)}`);
          cy.task('log', `${w}px ${p}: scrollWidth=${doc.documentElement.scrollWidth} clientWidth=${vw} ${wide.join(' | ')}`);
          expect(doc.documentElement.scrollWidth, wide.join(' | ')).to.be.at.most(vw);
        });
      });
    }
  });
}
