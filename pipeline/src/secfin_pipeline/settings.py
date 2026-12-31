"""Settings read from the environment. Secrets are never logged."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


@dataclass(frozen=True)
class Settings:
    sec_user_agent: str = field(repr=False, default="")
    sec_rate_per_second: float = 8.0
    data_bucket: str = "secfin-data"
    s3_endpoint_url: str | None = None
    aws_region: str = "us-east-1"
    local_data_dir: Path = REPO_ROOT / "data" / "lake"
    lake_backend: str = "s3"  # "local": the lake is only the local folder (no S3 or moto)
    warehouse: str = "duckdb"
    duckdb_path: Path = REPO_ROOT / "warehouse" / "dev.duckdb"
    postgres_dsn: str = field(repr=False, default="postgresql://secfin:secfin@127.0.0.1:5432/secfin")
    universe_csv: Path = REPO_ROOT / "pipeline" / "universe" / "universe.csv"
    results_dir: Path = REPO_ROOT / "results"
    dbt_project_dir: Path = REPO_ROOT / "dbt"
    dbt_bin: str = "dbt"
    alert_webhook_url: str = field(repr=False, default="")

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            sec_user_agent=_env("SEC_USER_AGENT").strip('"'),
            sec_rate_per_second=float(_env("SEC_RATE_PER_SECOND", "8")),
            data_bucket=_env("DATA_BUCKET", "secfin-data"),
            s3_endpoint_url=_env("S3_ENDPOINT_URL") or None,
            aws_region=_env("AWS_REGION", "us-east-1"),
            local_data_dir=Path(_env("LOCAL_DATA_DIR", str(REPO_ROOT / "data" / "lake"))),
            lake_backend=_env("LAKE_BACKEND", "s3"),
            warehouse=_env("WAREHOUSE", "duckdb"),
            duckdb_path=Path(_env("DUCKDB_PATH", str(REPO_ROOT / "warehouse" / "dev.duckdb"))),
            postgres_dsn=_env("SECFIN_PG_DSN", "postgresql://secfin:secfin@127.0.0.1:5432/secfin"),
            universe_csv=Path(_env("UNIVERSE_CSV", str(REPO_ROOT / "pipeline" / "universe" / "universe.csv"))),
            results_dir=Path(_env("RESULTS_DIR", str(REPO_ROOT / "results"))),
            dbt_project_dir=Path(_env("DBT_PROJECT_DIR", str(REPO_ROOT / "dbt"))),
            dbt_bin=_env("DBT_BIN", "dbt"),
            alert_webhook_url=_env("ALERT_WEBHOOK_URL"),
        )
