#!/usr/bin/env bash
# Runs a command with .env loaded into the environment. Never prints values.
# What the caller chose for this run wins over .env: otherwise WAREHOUSE=duckdb in .env would silently turn
# `make bigquery-load` into a DuckDB load.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [ -f "$ROOT/.env" ]; then
  keep=""
  for name in WAREHOUSE DBT_TARGET DUCKDB_PATH LAKE_BACKEND SEC_USER_AGENT BIGQUERY_PROJECT SNOWFLAKE_ACCOUNT; do
    if [ -n "${!name:-}" ]; then keep+="export $name=$(printf '%q' "${!name}")"$'\n'; fi
  done
  set -a
  # shellcheck disable=SC1091
  . "$ROOT/.env"
  set +a
  eval "$keep"
fi
exec "$@"
