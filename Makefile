# sec-financials-platform. `make help` lists every target.
# Secrets: .env is loaded by scripts/with_env.sh into the command's environment only; it is never echoed.
SHELL := /bin/bash
.DEFAULT_GOAL := help

ROOT    := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
ENV     := $(ROOT)/scripts/with_env.sh
UVRUN   := uv run --project $(ROOT)/pipeline --frozen
PYTHON  := $(ENV) $(UVRUN) python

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

# ---------------------------------------------------------------- clean
.PHONY: clean clean-python
clean: clean-python ## Remove build output (git clean of ignored build dirs only)
	git clean -fdX -- pipeline/.pytest_cache pipeline/.ruff_cache dbt/target dbt/logs api/target web/dist web/.angular

clean-python:
	find pipeline -name __pycache__ -type d -prune -exec rm -r {} +
