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

.PHONY: backfill-extract-local
backfill-extract-local: ## Full extract into data/lake only (no Docker, no S3, no Postgres) -> results/backfill.json
	LAKE_BACKEND=local $(ENV) $(UVRUN) secfin backfill-extract --date $(DATE) --ignore-state

.PHONY: reflatten
reflatten: ## Flatten DATE's saved raw files again (no SEC requests), correct results/backfill.json
	LAKE_BACKEND=local $(ENV) $(UVRUN) secfin reflatten --date $(DATE)

fixture: ## Build the committed 5-company fixture (data/fixtures, pipeline/fixtures/sec) from archived responses
	$(ENV) $(UVRUN) python $(ROOT)/scripts/build_fixture.py --date $(DATE)

# ---------------------------------------------------------------- warehouse (DuckDB)
DBT_VENV := $(ROOT)/dbt/.venv
export DBT_BIN ?= $(DBT_VENV)/bin/dbt
.PHONY: dbt-venv load-warehouse dbt dbt-fixture coverage crosscheck
dbt-venv: ## Create dbt's own virtualenv from dbt/requirements.lock
	test -x $(DBT_BIN) || (uv venv -q --python 3.12.16 $(DBT_VENV) && VIRTUAL_ENV=$(DBT_VENV) uv pip install -q -r $(ROOT)/dbt/requirements.lock)

load-warehouse: ## Rebuild warehouse/dev.duckdb raw tables from every Parquet file in the lake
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

publish-test-api: ## Kill-mid-publish against the compose API: still 200 with the old X-Data-Version -> results/publish_test_api.json
	$(DCOMPOSE) up -d --wait api
	cd pipeline && RESULTS_PUBLISH_TEST=1 SECFIN_API_URL=http://127.0.0.1:8080 DUCKDB_PATH=$(ROOT)/warehouse/dev.duckdb uv run --frozen pytest -q tests/test_publish_api.py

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
	mkdir -p reports && cd web && set -o pipefail && npx ng test --watch=false 2>&1 | tee ../reports/web-unit.log

lint-web: ## angular-eslint + strict type check
	cd web && npx ng lint && npm run typecheck

e2e-dev: ## Cypress + cypress-axe against ng serve (127.0.0.1:4200) and a local API
	mkdir -p reports && cd web && npx cypress run --browser electron --reporter junit --reporter-options 'mochaFile=../reports/cypress-[hash].xml'

screenshots: ## Page and Airflow screenshots -> docs/screenshots/ (app, API and Airflow must be running)
	./scripts/screenshots.sh

# ---------------------------------------------------------------- containers
E2E := docker compose -f $(ROOT)/deploy/compose.e2e.yml
.PHONY: images dev dev-down e2e e2e-up e2e-down
images: images-pipeline ## Build all three images (api, web, pipeline) for linux/amd64
	docker build -t secfin-api:dev api
	docker build -t secfin-web:dev web

dev: images ## Compose stack with the fixture published: web on 127.0.0.1:8081, API on 127.0.0.1:8080
	$(DCOMPOSE) up -d --wait postgres moto
	$(DCOMPOSE) run --rm migrate
	$(DCOMPOSE) run --rm seed
	$(DCOMPOSE) up -d --wait api web
	@echo "web: http://127.0.0.1:8081  api: http://127.0.0.1:8080/api/docs"

dev-down: ## Stop the compose stack (volumes are kept)
	$(DCOMPOSE) --profile airflow down

e2e-up: ## Start the e2e stack (fixture data) with web on 127.0.0.1:8082
	$(E2E) up -d --wait web

e2e-down: ## Remove the e2e stack
	$(E2E) down -v

e2e: images ## Cypress + cypress-axe against the e2e compose stack
	$(E2E) up -d --wait web
	mkdir -p reports && cd web && CYPRESS_BASE_URL=http://127.0.0.1:8082 npx cypress run --browser electron --reporter junit --reporter-options 'mochaFile=../reports/cypress-[hash].xml'; rc=$$?; cd $(ROOT) && $(E2E) down -v; exit $$rc

LOAD_RATE ?= 30
LOAD_SECONDS ?= 60
.PHONY: load
load: images ## Gatling (Java DSL) against the e2e stack, labelled local -> results/api_latency.json
	SECFIN_RATE_ANON=100000000 $(E2E) up -d --wait web
	cd api && ./mvnw -B -q -Pload gatling:test -DbaseUrl=http://127.0.0.1:8082 -Drate=$(LOAD_RATE) -Dseconds=$(LOAD_SECONDS) | tee target/gatling-console.log
	$(UVRUN) python scripts/load_result.py api/target/gatling-console.log $(LOAD_RATE) $(LOAD_SECONDS) http://127.0.0.1:8082
	$(E2E) down -v

# ---------------------------------------------------------------- frozen input (every warehouse loads the same files)
# Newest frozen input unless FROZEN=data/frozen/<date> is given.
FROZEN ?= $(lastword $(sort $(wildcard $(ROOT)/data/frozen/*)))
.PHONY: freeze frozen-duckdb rebuild-data
freeze: ## Copy the DATE run's Parquet + universe to data/frozen/DATE with sha256 checksums (never overwrites)
	LAKE_BACKEND=local $(ENV) $(UVRUN) secfin freeze --date $(DATE)

frozen-duckdb: dbt-venv ## Fresh warehouse/dev.duckdb from the frozen input -> results/dbt.json, coverage.json
	rm -f $(ROOT)/warehouse/dev.duckdb
	$(ENV) $(UVRUN) secfin load --frozen $(FROZEN)
	$(ENV) $(UVRUN) secfin dbt --result-command "make frozen-duckdb"
	$(ENV) $(UVRUN) secfin coverage

rebuild-data: ## SEC extract (live) -> freeze -> DuckDB build -> cross-check. No Docker. Needs SEC_USER_AGENT
	$(MAKE) backfill-extract-local DATE=$(DATE)
	$(MAKE) freeze DATE=$(DATE)
	$(MAKE) frozen-duckdb FROZEN=$(ROOT)/data/frozen/$(DATE)
	$(MAKE) crosscheck

# ---------------------------------------------------------------- BigQuery (needs `gcloud auth application-default login`)
BQRUN := $(ENV) uv run --project $(ROOT)/pipeline --frozen --extra bigquery
.PHONY: dbt-venv-bigquery bigquery-load bigquery-dbt bigquery-cost bigquery
dbt-venv-bigquery: dbt-venv ## Add dbt-bigquery to dbt's virtualenv from dbt/requirements-bigquery.lock
	VIRTUAL_ENV=$(DBT_VENV) uv pip install -q -r $(ROOT)/dbt/requirements-bigquery.lock

bigquery-load: ## Load the frozen input into the BigQuery dataset raw (load jobs, no DML)
	WAREHOUSE=bigquery $(BQRUN) secfin load --frozen $(FROZEN)

bigquery-dbt: dbt-venv-bigquery ## dbt build on BigQuery -> results/dbt_bigquery.json
	WAREHOUSE=bigquery DBT_TARGET=bigquery $(BQRUN) secfin dbt --result-name dbt_bigquery --result-command "make bigquery-dbt"

bigquery-cost: ## Bytes scanned per query with and without partitioning/clustering -> results/bigquery_cost.json
	$(BQRUN) python scripts/cost_compare.py bigquery

bigquery: bigquery-load bigquery-dbt adapter-diff bigquery-cost readme ## Everything for BigQuery, in order

# ---------------------------------------------------------------- Snowflake (needs SNOWFLAKE_* in .env)
SFRUN := $(ENV) uv run --project $(ROOT)/pipeline --frozen --extra snowflake
.PHONY: snowflake-load snowflake-dbt snowflake-cost snowflake adapter-diff
snowflake-load: ## Load the frozen input into SECFIN.RAW (PUT + COPY INTO ... MATCH_BY_COLUMN_NAME)
	WAREHOUSE=snowflake $(SFRUN) secfin load --frozen $(FROZEN)

snowflake-dbt: dbt-venv ## dbt build on Snowflake (same project, target snowflake) -> results/dbt_snowflake.json
	WAREHOUSE=snowflake DBT_TARGET=snowflake $(SFRUN) secfin dbt --result-name dbt_snowflake --result-command "make snowflake-dbt"

snowflake-cost: ## Query time and bytes on Snowflake, plus metered credits -> results/snowflake_cost.json
	$(SFRUN) python scripts/cost_compare.py snowflake

snowflake: snowflake-load snowflake-dbt adapter-diff snowflake-cost readme ## Everything for Snowflake, in order

adapter-diff: ## DuckDB vs every configured warehouse: counts, sums, row digests -> results/adapter_diff.json
	$(ENV) uv run --project $(ROOT)/pipeline --frozen --extra bigquery --extra snowflake python scripts/adapter_diff.py

# ---------------------------------------------------------------- Terraform
.PHONY: infra-validate infra-up infra-down
infra-validate: ## terraform fmt/validate (both stacks), tflint, trivy -> docs/infra_validate.txt (no AWS calls)
	./scripts/infra_validate.sh | tee docs/infra_validate.txt

infra-up: ## FOR THE OWNER ONLY: apply the app stack (IMAGE_TAG=<sha>); needs your AWS login and infra/app/terraform.tfvars
	cd infra/app && terraform init -backend-config=backend.hcl && terraform apply -var image_tag=$(IMAGE_TAG)

infra-down: ## FOR THE OWNER ONLY: destroy the app stack (bootstrap stack and data bucket stay)
	cd infra/app && terraform destroy -var image_tag=$(IMAGE_TAG)

# ---------------------------------------------------------------- evidence
.PHONY: readme bullets gif results done
readme: ## Numbers table in README.md from results/*.json
	$(UVRUN) python scripts/evidence.py readme

done: ## DONE.md section 2 (test results and every results/*.json value) from results/
	$(UVRUN) python scripts/evidence.py donefile

bullets: ## The three resume bullets with numbers from results/*.json (MISSING for absent keys)
	@$(UVRUN) python scripts/evidence.py bullets

gif: ## docs/demo.gif (search -> company -> as-of) from Cypress frames; needs the app on CYPRESS_BASE_URL or ng serve
	cd web && npx cypress run --browser electron --config 'specPattern=cypress/shots/gif.cy.ts,retries=0'
	uv run --no-project --with pillow==13.0.0 python scripts/make_gif.py

# Regenerates every result except universe.json (regenerated only on purpose with `make universe`; done in Phase 8,
# DECISIONS D-040). Needs a clean working tree so each results/*.json records a commit that contains the code that
# produced it. The Airflow runs are fresh runs of the current pipeline image (backfill, daily, injected failure).
results: ## Regenerate every result on a clean commit (backfill, dbt, crosscheck, publish proofs, Airflow runs, tests, e2e, load)
	@git diff --quiet && git diff --cached --quiet || (echo "commit or stash your changes first" && exit 1)
	$(MAKE) backfill-extract DATE=$(DATE)
	$(MAKE) load-warehouse dbt coverage crosscheck
	$(MAKE) publish
	$(MAKE) publish-test publish-test-api
	$(MAKE) airflow-up
	$(MAKE) run-once CONF='{"backfill": true}'
	$(MAKE) run-once
	-$(MAKE) run-once CONF='{"inject_failure": "detect_new_filings"}'
	$(MAKE) airflow-run-json
	$(MAKE) test test-live e2e load
	$(MAKE) tests-json readme done

# ---------------------------------------------------------------- aggregate
.PHONY: tests-json
tests-json: ## results/tests.json from the suites' reports (run make test and make e2e first)
	$(UVRUN) python scripts/tests_result.py

.PHONY: test lint
test: dbt-fixture test-pipeline test-api test-web ## All test suites except e2e, load and live (dbt fixture build, pytest, mvnw verify, ng test)

lint: lint-pipeline lint-web infra-validate ## ruff, angular-eslint + tsc, terraform fmt/validate/tflint/trivy

# ---------------------------------------------------------------- tests
.PHONY: test-pipeline test-live lint-pipeline
test-pipeline: ## pytest for the pipeline (recorded SEC fixtures, moto, Testcontainers Postgres)
	mkdir -p reports && cd pipeline && uv run --frozen pytest -q --junitxml=../reports/pytest.xml

test-live: ## Live SEC contract tests (marker `live`; needs SEC_USER_AGENT)
	mkdir -p reports && cd pipeline && $(ENV) uv run --frozen pytest -m live -q --junitxml=../reports/pytest-live.xml

lint-pipeline: ## ruff for the pipeline, scripts and DAGs
	cd pipeline && uv run --frozen ruff check src tests ../scripts ../airflow

# ---------------------------------------------------------------- clean
.PHONY: clean clean-python
clean: clean-python ## Remove build output (git clean of ignored build dirs only)
	git clean -fdX -- pipeline/.pytest_cache pipeline/.ruff_cache dbt/target dbt/logs api/target web/dist web/.angular

clean-python:
	find pipeline -name __pycache__ -type d -prune -exec rm -r {} +
