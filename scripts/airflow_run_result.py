"""results/airflow_run.json: the latest full (backfill) DAG run, the latest daily run and the latest failed run, read from
pipeline.runs (secfin DB) and Airflow's task_instance table (airflow DB). Run: make airflow-run-json"""

from __future__ import annotations

import os
from typing import Any

import psycopg

from secfin_pipeline.results import write_result

SECFIN = os.environ.get("SECFIN_PG_DSN", "postgresql://secfin:secfin@127.0.0.1:5432/secfin")
AIRFLOW = os.environ.get("AIRFLOW_PG_DSN", "postgresql://secfin:secfin@127.0.0.1:5432/airflow")


def run_row(where: str) -> dict[str, Any] | None:
    with psycopg.connect(SECFIN) as c:
        cur = c.execute(f"""
            select run_id, logical_date, mode, warehouse, status, started_at, finished_at,
                   round(extract(epoch from finished_at - started_at)::numeric, 1) as wall_seconds,
                   task_timings, changed_ciks, requests, retries, http_429, row_counts, dbt_summary, publish_id, error
            from pipeline.runs where {where} order by started_at desc limit 1""")
        row = cur.fetchone()
        if not row:
            return None
        out = dict(zip([d.name for d in cur.description], row, strict=True))
    dbt = out.pop("dbt_summary") or {}
    out["dbt"] = {k: dbt.get(k) for k in ("tests", "unit_tests", "models_total", "elapsed_seconds")} if dbt else None
    with psycopg.connect(AIRFLOW) as c:
        tis = c.execute(
            """select task_id, map_index, state, try_number,
                      round(extract(epoch from end_date - start_date)::numeric, 1)
               from task_instance where run_id = %s order by start_date nulls last, task_id, map_index""",
            (out["run_id"],)).fetchall()
        dag_state = c.execute("select state from dag_run where run_id = %s", (out["run_id"],)).fetchone()
    out["airflow_dag_run_state"] = dag_state[0] if dag_state else None
    out["airflow_task_instances"] = [
        {"task_id": t, "map_index": m, "state": s, "tries": n, "seconds": float(d) if d is not None else None}
        for t, m, s, n, d in tis]
    for k in ("started_at", "finished_at", "logical_date"):
        out[k] = str(out[k])
    out["wall_seconds"] = float(out["wall_seconds"]) if out["wall_seconds"] is not None else None
    return out


def main() -> None:
    full = run_row("status = 'success' and mode = 'backfill'")
    daily = run_row("mode = 'daily' and status in ('success', 'no_new_filings')")
    failed = run_row("status = 'failed'")
    write_result("airflow_run", {
        "environment": "local compose (LocalExecutor, Postgres metadata DB, moto S3, DuckDB)",
        "full_run": full, "daily_run": daily, "failure_demo": failed,
    }, command="make airflow-run-json")
    print({"full": full and full["status"], "daily": daily and daily["status"], "failed": failed and failed["status"]})


if __name__ == "__main__":
    main()
