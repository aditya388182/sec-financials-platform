# secfin-web

Angular 22 frontend of the SEC Financials Platform (standalone components, signals, Angular Material 3, RxJS, Chart.js
through `src/app/shared/chart.component.ts`).

| Command | What |
|---|---|
| `npm start` | dev server on http://127.0.0.1:4200, proxying `/api` to the API on 127.0.0.1:8080 (`proxy.conf.json`) |
| `npx ng test --watch=false` | unit tests (Vitest, the Angular CLI default runner) |
| `npx ng lint` / `npm run typecheck` | angular-eslint (no `any`, template accessibility rules) and strict tsc |
| `npm run contract` | regenerate `src/app/api/schema.d.ts` from `../api/openapi.json` (use `make contract` from the repo root) |
| `npx cypress run` | e2e + cypress-axe (`CYPRESS_BASE_URL` selects the stack; `make e2e` runs it against compose) |

Layout: `src/app/api` (generated schema and aliases), `core` (API service, interceptor, stores), `shared` (chart, states,
formatting, CSV), `features/{search,company,compare,screener,status,api-keys}`, `nginx/` (production config), `cypress/`.
Types for requests and responses come only from the generated schema; `tools/contract` holds the generator (DECISIONS D-031).
