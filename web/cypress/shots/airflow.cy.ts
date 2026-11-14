// Airflow UI (compose, 127.0.0.1:8088): DAG run history and the graph of the successful full run.
describe('airflow screenshots', () => {
  it('dag runs', () => {
    cy.visit('http://127.0.0.1:8088/dags/sec_financials_daily/runs');
    cy.contains('sec_financials_daily', { timeout: 30000 });
    cy.wait(3000);
    cy.screenshot('09-airflow-runs', { capture: 'viewport', overwrite: true });
  });

  it('dag graph', () => {
    cy.visit('http://127.0.0.1:8088/dags/sec_financials_daily');
    cy.contains('sec_financials_daily', { timeout: 30000 });
    cy.wait(3000);
    cy.screenshot('10-airflow-dag', { capture: 'viewport', overwrite: true });
  });
});
