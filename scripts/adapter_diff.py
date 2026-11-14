"""Phase 7a: results/adapter_diff.json. Compares the marts built by the same dbt project on DuckDB and on Snowflake from the
same Parquet: row counts and sums of numeric columns per mart (the publisher's checksum definitions). They must match
exactly; any difference is listed with both values so it can be explained (e.g. float rounding in margins).

Prerequisites: `make load-warehouse` + `make dbt` (DuckDB) and the Snowflake load + dbt build for the same run date.
Run: WAREHOUSE=snowflake make adapter-diff   (reads Snowflake through env-provided key-pair credentials)
"""

from __future__ import annotations

from dataclasses import replace

from secfin_pipeline.publish import TABLES, WarehouseSource, checksum_sql
from secfin_pipeline.results import write_result
from secfin_pipeline.settings import Settings


def checksums(settings: Settings) -> dict[str, dict[str, str]]:
    out = {}
    with WarehouseSource(settings).open() as src:
        for spec in TABLES:
            out[spec.source] = src.checksum(spec)
    return out


def main() -> None:
    base = Settings.from_env()
    duck = checksums(replace(base, warehouse="duckdb"))
    snow = checksums(replace(base, warehouse="snowflake"))
    rows = []
    for spec in TABLES:
        d, s = duck[spec.source], snow[spec.source]
        diffs = {k: {"duckdb": d[k], "snowflake": s.get(k)} for k in d if d[k] != s.get(k)}
        rows.append({"mart": spec.source, "checks": checksum_sql(spec, spec.source), "duckdb": d, "snowflake": s,
                     "match": not diffs, "differences": diffs})
    payload = {"exact_match": all(r["match"] for r in rows), "marts": rows}
    write_result("adapter_diff", payload, command="make adapter-diff")
    print({r["mart"]: r["match"] for r in rows})


if __name__ == "__main__":
    main()
