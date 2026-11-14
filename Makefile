# sec-financials-platform. `make help` lists every target.
# Secrets: .env is loaded by scripts/with_env.sh into the command's environment only; it is never echoed.
SHELL := /bin/bash
.DEFAULT_GOAL := help

ROOT    := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
ENV     := $(ROOT)/scripts/with_env.sh
UVRUN   := uv run --project $(ROOT)/pipeline --frozen
PYTHON  := $(ENV) $(UVRUN) python

# Local defaults: moto S3 and dummy credentials, so nothing here can reach real AWS.
export S3_ENDPOINT_URL ?= http://127.0.0.1:5000
export AWS_ACCESS_KEY_ID ?= testing
export AWS_SECRET_ACCESS_KEY ?= testing
export AWS_REGION ?= us-east-1
export DATA_BUCKET ?= secfin-data
export SECFIN_PG_DSN ?= postgresql://secfin:secfin@127.0.0.1:5432/secfin
COMPOSE := docker compose -f $(ROOT)/deploy/compose.dev.yml
DATE    ?= $(shell date -u +%F)

.PHONY: help
help: ## List targets
	@grep -hE '^[a-zA-Z0-9_.-]+:.*## ' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*## "}; {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'

# ---------------------------------------------------------------- setup
.PHONY: toolchain sync
toolchain: ## Install the box toolchain (JDK, Node, uv/Python, Terraform, tflint, trivy, Cypress deps)
	./scripts/install_toolchain.sh

sync: ## Install pipeline Python deps from uv.lock
	cd pipeline && uv sync --frozen

# ---------------------------------------------------------------- SEC
.PHONY: probe
probe: ## Phase 0 SEC probe -> docs/probe_evidence.md (live SEC, <= 8 req/s)
	$(PYTHON) scripts/probe.py

.PHONY: infra-local universe backfill-extract fixture
infra-local: ## Start Postgres + moto and apply Flyway migrations (no API/web)
	$(COMPOSE) up -d --wait postgres moto
	$(COMPOSE) run --rm migrate

universe: ## Select the ~500-company universe from SEC frames -> pipeline/universe/universe.csv, results/universe.json
	$(ENV) $(UVRUN) secfin universe

backfill-extract: infra-local ## Full extract of the universe to moto S3 + local Parquet -> results/backfill.json
	$(ENV) $(UVRUN) secfin backfill-extract --date $(DATE)

fixture: ## Build the committed 5-company fixture (data/fixtures, pipeline/fixtures/sec) from archived responses
	$(ENV) $(UVRUN) python $(ROOT)/scripts/build_fixture.py --date $(DATE)

# ---------------------------------------------------------------- warehouse (DuckDB)
DBT_VENV := $(ROOT)/dbt/.venv
export DBT_BIN ?= $(DBT_VENV)/bin/dbt
.PHONY: dbt-venv load dbt dbt-fixture coverage crosscheck
dbt-venv: ## Create dbt's own virtualenv from dbt/requirements.lock
	test -x $(DBT_BIN) || (uv venv -q --python 3.12.16 $(DBT_VENV) && VIRTUAL_ENV=$(DBT_VENV) uv pip install -q -r $(ROOT)/dbt/requirements.lock)

load: ## Rebuild warehouse/dev.duckdb raw tables from every Parquet file in the lake
	$(ENV) $(UVRUN) secfin load --rebuild

dbt: dbt-venv ## dbt build on DuckDB (full universe) + snapshot rerun -> results/dbt.json
	$(ENV) $(UVRUN) secfin dbt

dbt-fixture: dbt-venv ## dbt build on the committed 5-company fixture (what CI runs) -> warehouse/ci.duckdb
	DUCKDB_PATH=$(ROOT)/warehouse/ci.duckdb $(UVRUN) secfin load --fixture $(ROOT)/data/fixtures
	DUCKDB_PATH=$(ROOT)/warehouse/ci.duckdb DBT_TARGET=ci $(UVRUN) secfin dbt --result-name dbt_fixture --result-command "make dbt-fixture"

coverage: ## Coverage report from the marts -> results/coverage.json
	$(ENV) $(UVRUN) secfin coverage

crosscheck: ## Compare a seeded sample of 100 values with SEC frames (live, <= 8 req/s) -> results/crosscheck.json
	$(ENV) $(UVRUN) secfin crosscheck

# ---------------------------------------------------------------- serving, publish, Airflow (compose)
DCOMPOSE := $(ENV) $(COMPOSE)
CONF ?= {}
# --logical-date only when DATE is given on the command line (it must be in the past); otherwise Airflow uses now.
LOGICAL = $(if $(filter command line,$(origin DATE)),--logical-date $(DATE)T06:00:00+00:00,)
.PHONY: publish publish-test images-pipeline airflow-up airflow-down run-once backfill run-daily airflow-run-json
publish: ## Atomic publish of warehouse/dev.duckdb marts to the compose Postgres
	$(ENV) $(UVRUN) secfin publish --dbt-summary results/dbt.json --coverage results/coverage.json

publish-test: dbt-fixture ## Kill-mid-publish, kill-in-swap and concurrent-read proofs -> results/publish_test.json
	cd pipeline && RESULTS_PUBLISH_TEST=1 uv run --frozen pytest -q tests/test_publish_proofs.py

images-pipeline: ## Build the pipeline (Airflow) image
	docker build -f airflow/Dockerfile -t secfin-pipeline:dev --build-arg GIT_COMMIT=$$(git rev-parse HEAD) .

airflow-up: images-pipeline ## Airflow api-server (UI 127.0.0.1:8088), scheduler, dag-processor (LocalExecutor) in compose
	$(DCOMPOSE) --profile airflow up -d --wait postgres moto airflow-apiserver airflow-scheduler airflow-dag-processor

airflow-down: ## Stop the Airflow services
	$(DCOMPOSE) --profile airflow stop airflow-apiserver airflow-scheduler airflow-dag-processor

run-once: ## Production entrypoint locally: run_once.sh in the pipeline image (DATE=..., CONF='{"backfill": true}')
	$(DCOMPOSE) --profile airflow run --rm -e DAG_CONF='$(CONF)' airflow-scheduler bash /opt/secfin/run_once.sh $(DATE)

backfill: ## Trigger a backfill DAG run (all CIKs changed) through the scheduler
	$(DCOMPOSE) --profile airflow exec airflow-scheduler airflow dags trigger sec_financials_daily $(LOGICAL) --conf '{"backfill": true}'

run-daily: ## Trigger one daily DAG run through the scheduler (optional past DATE=YYYY-MM-DD, CONF='{...}')
	$(DCOMPOSE) --profile airflow exec airflow-scheduler airflow dags trigger sec_financials_daily $(LOGICAL) --conf '$(CONF)'

airflow-run-json: ## results/airflow_run.json from the latest successful run in pipeline.runs
	$(ENV) $(UVRUN) python scripts/airflow_run_result.py

# ---------------------------------------------------------------- API (Spring Boot)
.PHONY: api-fixture test-api api-run api-walkthrough
api-fixture: dbt-fixture ## Regenerate the API test data from the real publisher (api/src/test/resources/db/serving_fixture.sql)
	./scripts/make_api_fixture.sh

test-api: ## ./mvnw verify: unit, slice, Testcontainers integration, jqwik, ArchUnit, JaCoCo
	cd api && ./mvnw -B -q verify

api-run: ## Run the API jar on 127.0.0.1:8080 against the compose Postgres
	cd api && ./mvnw -B -q -DskipTests package && java -jar target/secfin-api-0.1.0.jar

api-walkthrough: ## curl walkthrough (search, as_of, ETag 304, 429, bad cursor) -> docs/api_walkthrough.txt
	./scripts/api_walkthrough.sh | tee docs/api_walkthrough.txt

# ---------------------------------------------------------------- web (Angular)
.PHONY: web-install contract test-web lint-web e2e-dev screenshots
web-install: ## npm ci for the web app and the contract tool
	cd web && npm ci --no-audit --no-fund && npm --prefix tools/contract ci --no-audit --no-fund

contract: ## Regenerate api/openapi.json and web/src/app/api/schema.d.ts; fails if either differs from git
	cd api && ./mvnw -B -q test -Dtest=OpenApiExportTest
	cp api/target/openapi.json api/openapi.json
	cd web && npm run contract
	git diff --exit-code -- api/openapi.json web/src/app/api/schema.d.ts

test-web: ## Angular unit tests (Vitest via the Angular CLI)
	cd web && npx ng test --watch=false

lint-web: ## angular-eslint + strict type check
	cd web && npx ng lint && npm run typecheck

e2e-dev: ## Cypress + cypress-axe against ng serve (127.0.0.1:4200) and a local API
	cd web && npx cypress run --browser electron

screenshots: ## Page and Airflow screenshots -> docs/screenshots/ (app, API and Airflow must be running)
	./scripts/screenshots.sh

# ---------------------------------------------------------------- tests
.PHONY: test-pipeline test-live lint-pipeline
test-pipeline: ## pytest for the pipeline (recorded SEC fixtures, moto, Testcontainers Postgres)
	cd pipeline && uv run --frozen pytest -q

test-live: ## Live SEC contract tests (marker `live`; needs SEC_USER_AGENT)
	cd pipeline && $(ENV) uv run --frozen pytest -m live -q

lint-pipeline: ## ruff for the pipeline, scripts and DAGs
	cd pipeline && uv run --frozen ruff check src tests ../scripts ../airflow

# ---------------------------------------------------------------- clean
.PHONY: clean clean-python
clean: clean-python ## Remove build output (git clean of ignored build dirs only)
	git clean -fdX -- pipeline/.pytest_cache pipeline/.ruff_cache dbt/target dbt/logs api/target web/dist web/.angular

clean-python:
	find pipeline -name __pycache__ -type d -prune -exec rm -r {} +
