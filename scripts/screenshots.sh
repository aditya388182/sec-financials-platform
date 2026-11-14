#!/usr/bin/env bash
# Screenshots of every page (and the Airflow UI) with real data -> docs/screenshots/.
# Needs the web app (CYPRESS_BASE_URL, default ng serve on 127.0.0.1:4200), the API and Airflow (127.0.0.1:8088) running.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/web"
npx cypress run --browser electron --config 'specPattern=cypress/shots/**/*.cy.ts,retries=0'
mkdir -p "$ROOT/docs/screenshots"
for f in cypress/screenshots/pages.cy.ts/[01][0-9]-*.png cypress/screenshots/airflow.cy.ts/[01][0-9]-*.png; do
  cp "$f" "$ROOT/docs/screenshots/$(basename "$f")"
done
ls -1 "$ROOT/docs/screenshots"
