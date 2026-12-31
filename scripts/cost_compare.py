"""What the same queries cost on each warehouse, from the warehouse's own counters. Nothing is estimated.

  python scripts/cost_compare.py bigquery   -> results/bigquery_cost.json: bytes processed and billed per query against
      four copies of fct_financials_history: plain, partitioned by fiscal_year, clustered by (cik, metric), both.
  python scripts/cost_compare.py snowflake  -> results/snowflake_cost.json: elapsed time and bytes scanned per query,
      and the warehouse's metered credits (ACCOUNT_USAGE lags up to 3 hours; credits stay null until it shows them).

Partitioning is by integer range: the sandbox expires date partitions after 60 days, which would delete history.
"""

from __future__ import annotations

import os
import sys
from typing import Any

from secfin_pipeline.results import write_result

# The application's read shapes (company series, screener, as-of) plus one full aggregate.
QUERIES = {
    "company_series": "select period_end, value, accn, filed from {table} "
                      "where cik = 320193 and metric = 'revenue' and period_type = 'quarter'",
    "screener_one_year": "select cik, value from {table} "
                         "where fiscal_year = 2025 and metric = 'net_income' and period_type = 'annual'",
    "as_of_one_company": "select metric, period_end, value, filed from {table} "
                         "where cik = 320193 and fiscal_year >= 2023 and filed <= date '2025-01-01'",
    "full_aggregate": "select metric, count(*) as n, sum(value) as total from {table} group by metric",
}
_PARTITION = "partition by range_bucket(fiscal_year, generate_array(2000, 2041, 1))"
_CLUSTER = "cluster by cik, metric"
BQ_VARIANTS = {"plain": "", "partitioned": _PARTITION, "clustered": _CLUSTER,
               "partitioned_and_clustered": f"{_PARTITION} {_CLUSTER}"}


def bigquery_cost() -> dict[str, Any]:
    from google.cloud import bigquery

    from secfin_pipeline.load import bigquery_client

    client = bigquery_client()
    client.create_dataset(f"{client.project}.bench", exists_ok=True)
    no_cache = bigquery.QueryJobConfig(use_query_cache=False)
    variants = {}
    for name, options in BQ_VARIANTS.items():
        table = f"bench.history_{name}"
        client.query(f"create or replace table {table} {options} as select * from marts.fct_financials_history",
                     job_config=no_cache).result()
        info = client.get_table(f"{client.project}.{table}")
        queries = {}
        for q, sql in QUERIES.items():
            job = client.query(sql.format(table=table), job_config=no_cache)
            rows = job.result().total_rows
            queries[q] = {"rows_returned": rows, "bytes_processed": job.total_bytes_processed,
                          "bytes_billed": job.total_bytes_billed}
        variants[name] = {"table_rows": info.num_rows, "table_bytes": info.num_bytes, "queries": queries}
    storage: dict[str, int] = {}
    for ds in client.list_datasets():
        sizes = (client.get_table(t.reference).num_bytes or 0 for t in client.list_tables(ds.dataset_id))
        storage[ds.dataset_id] = sum(sizes)
    return {"location": client.location, "queries": QUERIES, "variants": variants,
            "storage_bytes_by_dataset": storage, "storage_bytes_total": sum(storage.values()),
            "note": "bytes_billed has a 10 MB minimum per table and per query (BigQuery on-demand pricing)"}


def snowflake_cost() -> dict[str, Any]:
    from secfin_pipeline.load import snowflake_connect, suspend_warehouse

    wh = os.environ.get("SNOWFLAKE_WAREHOUSE", "SECFIN_WH")
    conn = snowflake_connect()
    try:
        cur = conn.cursor()
        cur.execute("alter session set use_cached_result = false")
        queries: dict[str, dict[str, Any]] = {}
        for q, sql in QUERIES.items():
            cur.execute(sql.format(table="marts.fct_financials_history"))
            rows, query_id = len(cur.fetchall()), cur.sfqid
            cur.execute("select total_elapsed_time, bytes_scanned from "
                        "table(information_schema.query_history_by_session(result_limit => 100)) "
                        "where query_id = %s", (query_id,))
            found = cur.fetchone()
            queries[q] = {"rows_returned": rows, "elapsed_ms": int(found[0]) if found else None,
                          "bytes_scanned": int(found[1]) if found and found[1] is not None else None}
        cur.execute(
            """select to_date(start_time) as day, sum(credits_used), sum(credits_used_compute),
                      sum(credits_used_cloud_services)
               from snowflake.account_usage.warehouse_metering_history
               where warehouse_name = %s group by 1 order by 1""",
            (wh,),
        )
        days = [{"day": str(r[0]), "credits": float(r[1]), "compute": float(r[2]), "cloud_services": float(r[3])}
                for r in cur.fetchall()]
        suspend_warehouse(cur, wh)
    finally:
        conn.close()
    return {"warehouse": wh, "queries": queries,
            "credits_source": "SNOWFLAKE.ACCOUNT_USAGE.WAREHOUSE_METERING_HISTORY (lags up to 3 h)",
            "total_credits": round(sum(d["credits"] for d in days), 6) if days else None, "days": days}


def main() -> None:
    target = sys.argv[1] if len(sys.argv) == 2 else ""
    if target not in ("bigquery", "snowflake"):
        sys.exit("usage: cost_compare.py bigquery|snowflake")
    payload = bigquery_cost() if target == "bigquery" else snowflake_cost()
    write_result(f"{target}_cost", payload, command=f"make {target}-cost")
    print({k: payload[k] for k in ("storage_bytes_total", "total_credits") if k in payload})


if __name__ == "__main__":
    main()
