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
