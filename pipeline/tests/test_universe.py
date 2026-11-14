from __future__ import annotations

import datetime as dt
import gzip
import json
from decimal import Decimal

from secfin_pipeline.universe import latest_complete_year, listed_companies, rank, read_csv, write_csv
from tests.conftest import FIXTURES


def test_latest_complete_year():
    assert latest_complete_year(dt.date(2026, 11, 14)) == 2025
    assert latest_complete_year(dt.date(2026, 2, 1)) == 2024


def test_listed_companies_keeps_only_nyse_nasdaq():
    data = json.loads(gzip.decompress((FIXTURES / "company_tickers_exchange.json.gz").read_bytes()))
    listed = listed_companies(data)
    assert 320193 in listed and listed[320193][0] == "AAPL"
    assert all(v[2] in {"NYSE", "Nasdaq"} for v in listed.values())
    assert len(listed) < len(data["data"])


def test_rank_largest_value_across_tags_and_ties_by_cik(tmp_path):
    listed = {1: ("A", "a", "NYSE"), 2: ("B", "b", "Nasdaq"), 3: ("C", "c", "NYSE"), 9: ("Z", "z", "NYSE")}
    frames = {
        "Revenues": [{"cik": 1, "val": 100}, {"cik": 2, "val": 300}, {"cik": 3, "val": 300}, {"cik": 77, "val": 10**12}],
        "RevenueFromContractWithCustomerExcludingAssessedTax": [{"cik": 1, "val": 500}, {"cik": 9, "val": 1}],
    }
    rows = rank(listed, frames, "CY2025", size=3)
    assert [(r.cik, r.revenue_value, r.revenue_tag) for r in rows] == [
        (1, Decimal(500), "RevenueFromContractWithCustomerExcludingAssessedTax"),
        (2, Decimal(300), "Revenues"),
        (3, Decimal(300), "Revenues"),
    ]
    path = tmp_path / "u.csv"
    write_csv(rows, path)
    assert read_csv(path) == rows
