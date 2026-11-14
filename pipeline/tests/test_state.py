from __future__ import annotations

import datetime as dt

import pytest

from secfin_pipeline import state as st

pytestmark = pytest.mark.postgres


def test_state_upsert_roundtrip(pg_dsn):
    st.upsert_state(pg_dsn, [st.FilingState(1, "a-1", dt.date(2026, 1, 2), "f" * 64)])
    st.upsert_state(pg_dsn, [st.FilingState(1, "a-2", dt.date(2026, 2, 3), None)])
    s = st.load_state(pg_dsn)[1]
    # a None hash (e.g. not refetched) keeps the stored one
    assert (s.last_accession, s.last_filed, s.companyfacts_sha256) == ("a-2", dt.date(2026, 2, 3), "f" * 64)


def test_run_record_lifecycle(pg_dsn):
    st.start_run(pg_dsn, "r1", dt.date(2026, 11, 14), "daily", "duckdb")
    st.merge_task_timing(pg_dsn, "r1", "detect_new_filings", 1.5, "success")
    st.finish_run(pg_dsn, "r1", "failed", error="boom", requests=3)
    import psycopg
    with psycopg.connect(pg_dsn) as c:
        row = c.execute("select status, error, requests, task_timings from pipeline.runs where run_id='r1'").fetchone()
    assert row[:3] == ("failed", "boom", 3)
    assert row[3]["detect_new_filings"]["status"] == "success"
