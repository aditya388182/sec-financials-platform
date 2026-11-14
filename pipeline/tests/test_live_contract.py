"""Live contract test: SEC format drift fails loudly. Run with `make test-live` (needs SEC_USER_AGENT)."""

from __future__ import annotations

import os

import jsonschema
import pytest

from secfin_pipeline.sec_client import COMPANYFACTS_URL, SUBMISSIONS_URL, SecClient

pytestmark = pytest.mark.live

FACT_ROW = {
    "type": "object",
    "required": ["end", "val", "accn", "fy", "fp", "form", "filed"],
    "properties": {
        "start": {"type": "string", "format": "date"},
        "end": {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"},
        "val": {"type": "number"},
        "accn": {"type": "string", "pattern": r"^\d{10}-\d{2}-\d{6}$"},
        "fy": {"type": ["integer", "null"]},
        "fp": {"type": ["string", "null"]},
        "form": {"type": "string"},
        "filed": {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"},
        "frame": {"type": "string", "pattern": r"^CY\d{4}(Q[1-4]I?)?$"},
    },
}
COMPANYFACTS = {
    "type": "object",
    "required": ["cik", "entityName", "facts"],
    "properties": {
        "facts": {
            "type": "object",
            "required": ["us-gaap"],
            "properties": {"us-gaap": {"type": "object", "additionalProperties": {
                "type": "object", "required": ["units"],
                "properties": {"units": {"type": "object", "additionalProperties": {"type": "array", "items": FACT_ROW}}},
            }}},
        }
    },
}
SUBMISSIONS = {
    "type": "object",
    "required": ["cik", "name", "tickers", "exchanges", "fiscalYearEnd", "formerNames", "filings", "sic"],
    "properties": {
        "formerNames": {"type": "array", "items": {"type": "object", "required": ["name", "from", "to"]}},
        "filings": {"type": "object", "required": ["recent"], "properties": {"recent": {
            "type": "object", "required": ["accessionNumber", "filingDate", "reportDate", "form", "primaryDocument"]}}},
    },
}


@pytest.fixture(scope="module")
def client():
    ua = os.environ.get("SEC_USER_AGENT", "").strip().strip('"')
    if not ua:
        pytest.skip("SEC_USER_AGENT not set")
    with SecClient(ua) as c:
        yield c


def test_companyfacts_shape(client):
    jsonschema.validate(client.get_json(COMPANYFACTS_URL.format(cik=320193)), COMPANYFACTS)


def test_submissions_shape(client):
    jsonschema.validate(client.get_json(SUBMISSIONS_URL.format(cik=1326801)), SUBMISSIONS)
