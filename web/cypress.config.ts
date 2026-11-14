import { defineConfig } from 'cypress';

export default defineConfig({
  e2e: {
    // ng serve (Phase 5) or the compose nginx (make e2e): CYPRESS_BASE_URL overrides.
    baseUrl: process.env['CYPRESS_BASE_URL'] ?? 'http://127.0.0.1:4200',
    specPattern: 'cypress/e2e/**/*.cy.ts',
    supportFile: 'cypress/support/e2e.ts',
    viewportWidth: 1280,
    viewportHeight: 900,
    video: Boolean(process.env['CI']), // CI uploads videos of failed runs

    screenshotOnRunFailure: true,
    defaultCommandTimeout: 10000,
    retries: { runMode: 1, openMode: 0 },
    setupNodeEvents(on) {
      on('task', {
        log(message: string) {
          console.log(message);
          return null;
        },
      });
    },
  },
});
