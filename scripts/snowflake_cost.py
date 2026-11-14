"""Phase 7a: results/snowflake_cost.json. Credits used by the project's warehouse, from SNOWFLAKE.ACCOUNT_USAGE
(WAREHOUSE_METERING_HISTORY lags by up to 3 hours). Run: make snowflake-cost
"""

from __future__ import annotations

import os

from secfin_pipeline.load import snowflake_connect
from secfin_pipeline.results import write_result


def main() -> None:
    wh = os.environ.get("SNOWFLAKE_WAREHOUSE", "SECFIN_WH")
    conn = snowflake_connect()
    try:
        cur = conn.cursor()
        cur.execute(
            """select to_date(start_time) as day, sum(credits_used) as credits,
                      sum(credits_used_compute) as compute, sum(credits_used_cloud_services) as cloud_services
               from snowflake.account_usage.warehouse_metering_history
               where warehouse_name = %s group by 1 order by 1""",
            (wh,),
        )
        days = [{"day": str(r[0]), "credits": float(r[1]), "compute": float(r[2]), "cloud_services": float(r[3])}
                for r in cur.fetchall()]
    finally:
        conn.close()
    payload = {"warehouse": wh, "source": "SNOWFLAKE.ACCOUNT_USAGE.WAREHOUSE_METERING_HISTORY (lags up to 3 h)",
               "total_credits": round(sum(d["credits"] for d in days), 6), "days": days}
    write_result("snowflake_cost", payload, command="make snowflake-cost")
    print({"total_credits": payload["total_credits"], "days": len(days)})


if __name__ == "__main__":
    main()
