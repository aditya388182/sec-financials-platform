from __future__ import annotations

import gzip
import os
import re
from pathlib import Path

import httpx
import pytest
import respx

from secfin_pipeline.settings import Settings
from secfin_pipeline.storage import Lake

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "sec"
TICKER_CIK = {"AAPL": 320193, "MSFT": 789019, "WMT": 104169, "META": 1326801, "TSN": 100493}
CIK_TICKER = {v: k for k, v in TICKER_CIK.items()}
TEST_UA = "Test Runner test@example.invalid"


def fixture_bytes(name: str) -> bytes:
    return gzip.decompress((FIXTURES / f"{name}.json.gz").read_bytes())


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(sec_user_agent=TEST_UA, local_data_dir=tmp_path / "lake", results_dir=tmp_path / "results",
                    universe_csv=tmp_path / "universe.csv")


@pytest.fixture
def lake(settings: Settings) -> Lake:
    return Lake(settings, use_s3=False)


@pytest.fixture
def sec_mock():
    """respx router that serves the recorded SEC responses, gzip-encoded like SEC does."""
    with respx.mock(assert_all_called=False) as router:
        def serve(kind: str):
            def handler(request: httpx.Request) -> httpx.Response:
                cik = int(re.search(r"CIK(\d{10})", request.url.path).group(1))
                body = fixture_bytes(f"{kind}_{CIK_TICKER[cik]}")
                return httpx.Response(200, content=gzip.compress(body),
                                      headers={"Content-Encoding": "gzip", "Content-Type": "application/json"})
            return handler

        router.get(url__regex=r"https://data\.sec\.gov/submissions/CIK\d{10}\.json").mock(side_effect=serve("submissions"))
        router.get(url__regex=r"https://data\.sec\.gov/api/xbrl/companyfacts/CIK\d{10}\.json").mock(
            side_effect=serve("companyfacts"))
        yield router


# ---------------------------------------------------------------- Postgres (Testcontainers)
MIGRATIONS = Path(__file__).resolve().parents[2] / "api" / "src" / "main" / "resources" / "db" / "migration"
PG_IMAGE = "postgres:18.6-alpine3.24@sha256:9ba53c7d41ea093baf5c1ba635ba5434c4f979880527d49bb7d9237d3193085b"


def apply_migrations(dsn: str) -> list[str]:
    """Apply the Flyway SQL migrations in version order (same files the API's Flyway runs)."""
    import psycopg

    def version(p: Path) -> tuple[int, ...]:
        return tuple(int(x) for x in p.name[1:].split("__")[0].split("_"))

    files = sorted(MIGRATIONS.glob("V*__*.sql"), key=version)
    with psycopg.connect(dsn, autocommit=True) as conn:
        for f in files:
            conn.execute(f.read_text())
    return [f.name for f in files]


@pytest.fixture(scope="session")
def pg_dsn():
    # Without Docker: SECFIN_TEST_PG_DSN names an EMPTY throwaway database on a local Postgres.
    if local := os.environ.get("SECFIN_TEST_PG_DSN"):
        apply_migrations(local)
        yield local
        return
    from testcontainers.postgres import PostgresContainer

    with PostgresContainer(PG_IMAGE, username="secfin", password="secfin", dbname="secfin", driver=None) as pg:
        dsn = pg.get_connection_url()
        apply_migrations(dsn)
        yield dsn
