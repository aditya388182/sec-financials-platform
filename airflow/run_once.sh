#!/usr/bin/env bash
# Production entrypoint on Fargate (SPEC 8.2): migrate the metadata DB, run exactly one DAG run for the logical date,
# exit 0 on success and non-zero on failure. Uses `airflow dags test` (in-process, no scheduler or API server needed);
# the run is recorded in the metadata DB, so it appears in the Airflow UI history and in pipeline.runs.
set -euo pipefail

DAG_ID=sec_financials_daily
LOGICAL_DATE="${1:-${LOGICAL_DATE:-$(date -u +%Y-%m-%d)}}"
CONF="${DAG_CONF:-{\}}"

# On Fargate the task gets PGHOST/PGUSER/PGPASSWORD (RDS-managed secret) instead of DSNs: build both connection strings
# (password URL-encoded) and create the Airflow metadata database on the first run. Locally the DSNs come from compose.
if [[ -n "${PGHOST:-}" && -z "${SECFIN_PG_DSN:-}" ]]; then
  eval "$(python3 - <<'PY'
import os, urllib.parse
u = urllib.parse.quote(os.environ["PGUSER"], safe="")
p = urllib.parse.quote(os.environ["PGPASSWORD"], safe="")
h = os.environ["PGHOST"]
ssl = os.environ.get("PGSSLMODE", "require")
print(f"export SECFIN_PG_DSN='postgresql://{u}:{p}@{h}:5432/secfin?sslmode={ssl}'")
print(f"export AIRFLOW__DATABASE__SQL_ALCHEMY_CONN='postgresql+psycopg2://{u}:{p}@{h}:5432/airflow?sslmode={ssl}'")
PY
)"
  python3 - <<'PY'
import os, psycopg
with psycopg.connect(os.environ["SECFIN_PG_DSN"], autocommit=True) as c:
    if not c.execute("select 1 from pg_database where datname = 'airflow'").fetchone():
        c.execute("create database airflow")
        print("run_once: created database airflow")
PY
fi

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
