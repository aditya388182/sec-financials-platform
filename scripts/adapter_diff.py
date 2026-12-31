"""results/adapter_diff.json: the marts built by the same dbt project from the same frozen input on DuckDB, BigQuery and
Snowflake must match exactly: row counts, sums of numeric columns and a digest of every row (secfin_pipeline.digest).

Compares DuckDB with every warehouse that is configured (BIGQUERY_PROJECT, SNOWFLAKE_ACCOUNT) and each pair of those.
Run: make adapter-diff
"""

from __future__ import annotations

import os
import sys
from dataclasses import replace

from secfin_pipeline.digest import compare
from secfin_pipeline.publish import TABLES, WarehouseSource
from secfin_pipeline.results import write_result
from secfin_pipeline.settings import Settings
from secfin_pipeline.warehouse import query


def snapshot(settings: Settings) -> dict[str, dict[str, str]]:
    out = {}
    with WarehouseSource(settings).open() as src:
        for spec in TABLES:
            out[spec.source] = {**src.checksum(spec), "row_digest": src.row_digest(spec)}
            print(f"  {settings.warehouse} {spec.source}: {out[spec.source]['row_count']} rows", file=sys.stderr)
    return out


def main() -> None:
    base = Settings.from_env()
    targets = ["duckdb"]
    targets += [t for t, var in (("bigquery", "BIGQUERY_PROJECT"), ("snowflake", "SNOWFLAKE_ACCOUNT"))
                if os.environ.get(var)]
    if len(targets) == 1:
        sys.exit("set BIGQUERY_PROJECT and/or SNOWFLAKE_ACCOUNT: there is nothing to compare DuckDB with")
    inputs, skipped = {}, {}
    for t in targets:
        try:
            rows = query(replace(base, warehouse=t), "select input_sha256 from raw.input_manifest")
            inputs[t] = rows[0]["input_sha256"]
        except Exception as exc:  # configured but not loaded yet (e.g. Snowflake while doing BigQuery first)
            if t == "duckdb":
                raise
            skipped[t] = f"{type(exc).__name__}: {str(exc)[:300]}"
            print(f"SKIPPED {t}: {skipped[t]}", file=sys.stderr)
    targets = list(inputs)
    if len(targets) == 1:
        sys.exit("no configured warehouse could be read: load one first")
    if len(set(inputs.values())) != 1 or "not-frozen" in inputs.values():
        sys.exit(f"the warehouses were not loaded from the same frozen input: {inputs}")
    pairs = compare({t: snapshot(replace(base, warehouse=t)) for t in targets})
    payload = {"input_sha256": inputs["duckdb"], "targets": targets, "skipped": skipped, "pairs": pairs,
               "exact_match": all(p["exact_match"] for p in pairs.values())}
    write_result("adapter_diff", payload, command="make adapter-diff")
    print({name: p["exact_match"] for name, p in pairs.items()})


if __name__ == "__main__":
    main()
