#!/usr/bin/env bash
# Production entrypoint on Fargate (SPEC 8.2): migrate the metadata DB, run exactly one DAG run for the logical date,
# exit 0 on success and non-zero on failure. Uses `airflow dags test` (in-process, no scheduler or API server needed);
# the run is recorded in the metadata DB, so it appears in the Airflow UI history and in pipeline.runs.
set -euo pipefail

DAG_ID=sec_financials_daily
LOGICAL_DATE="${1:-${LOGICAL_DATE:-$(date -u +%Y-%m-%d)}}"
CONF="${DAG_CONF:-{\}}"

echo "run_once: migrating Airflow metadata DB"
airflow db migrate >/dev/null

echo "run_once: running ${DAG_ID} for ${LOGICAL_DATE} conf=${CONF}"
set +e
airflow dags test "${DAG_ID}" "${LOGICAL_DATE}" --conf "${CONF}"
rc=$?
set -e

state="$(airflow dags list-runs "${DAG_ID}" -o plain 2>/dev/null | awk -v d="${LOGICAL_DATE}" '$0 ~ d {print $3; exit}')"
echo "run_once: dags test exit=${rc} dag_run_state=${state:-unknown}"
if [[ ${rc} -ne 0 || "${state}" != "success" ]]; then
  exit 1
fi
