from __future__ import annotations

import datetime as dt
import hashlib
from decimal import Decimal

import boto3
import pyarrow as pa
import pyarrow.parquet as pq
from moto import mock_aws

from secfin_pipeline import extract as ex
from secfin_pipeline.flatten import FACTS_SCHEMA, flatten_run, parse_json
from secfin_pipeline.sec_client import SecClient
from secfin_pipeline.seeds import all_tags
from secfin_pipeline.settings import Settings
from secfin_pipeline.state import FilingState
from secfin_pipeline.storage import Lake, parquet_key, raw_companyfacts_key
from tests.conftest import TEST_UA, TICKER_CIK, fixture_bytes

D = dt.date(2026, 11, 14)
CIKS = sorted(TICKER_CIK.values())


def _client() -> SecClient:
    return SecClient(TEST_UA, rate_per_second=8.0)


def _run(lake: Lake, state: dict[int, FilingState], backfill: bool, date: dt.date = D):
    client = _client()
    det = ex.detect_new_filings(client, lake, CIKS, date, state, backfill=backfill)
    changed = [d.cik for d in det if d.changed]
    res = ex.extract_companyfacts(client, lake, changed, date, state)
    written = [(r.cik, r.key, r.sha256) for r in res if r.status == "written"]
    stats = flatten_run(lake, date, written, [(d.cik, d.submissions_key) for d in det], all_tags())
    return det, res, stats


def test_newest_periodic_filing_ignores_other_forms():
    sub = parse_json(fixture_bytes("submissions_TSN"))
    accn, filed, n = ex.newest_periodic_filing(sub)
    recent = sub["filings"]["recent"]
    periodic = [(recent["filingDate"][i], recent["accessionNumber"][i]) for i, f in enumerate(recent["form"])
                if f in ex.PERIODIC_FORMS]
    assert (filed, accn) == max(periodic)
    assert n == len(periodic)


def test_incremental_detection(sec_mock, lake):
    first = ex.detect_new_filings(_client(), lake, CIKS, D, {}, backfill=False)
    assert {d.reason for d in first} == {"new_cik"}
    state = {d.cik: FilingState(d.cik, d.newest_accession, None, None) for d in first}
    aapl = TICKER_CIK["AAPL"]
    state[aapl] = FilingState(aapl, "0000000000-00-000000", None, None)
    second = {d.cik: d for d in ex.detect_new_filings(_client(), lake, CIKS, D, state, backfill=False)}
    assert second[aapl].changed and second[aapl].reason == "new_filing"
    assert [c for c, d in second.items() if d.changed] == [aapl]
    third = ex.detect_new_filings(_client(), lake, CIKS, D, state, backfill=True)
    assert all(d.changed and d.reason == "backfill" for d in third)


def test_hash_skip_unchanged_companyfacts(sec_mock, lake):
    tsn = TICKER_CIK["TSN"]
    sha = hashlib.sha256(fixture_bytes("companyfacts_TSN")).hexdigest()
    state = {tsn: FilingState(tsn, "x", None, sha)}
    (r,) = ex.extract_companyfacts(_client(), lake, [tsn], D, state)
    assert r.status == "unchanged" and r.key is None
    assert not lake.exists(raw_companyfacts_key(D, tsn))
    (forced,) = ex.extract_companyfacts(_client(), lake, [tsn], D, state, force=True)
    assert forced.status == "written" and lake.exists(forced.key)


def test_raw_archive_is_exact_bytes(sec_mock, lake):
    import gzip
    aapl = TICKER_CIK["AAPL"]
    (r,) = ex.extract_companyfacts(_client(), lake, [aapl], D, {})
    assert gzip.decompress(lake.get(r.key)) == fixture_bytes("companyfacts_AAPL")
    assert r.sha256 == hashlib.sha256(fixture_bytes("companyfacts_AAPL")).hexdigest()


def test_flatten_schema_and_exact_decimals(sec_mock, lake):
    _, _, stats = _run(lake, {}, backfill=True)
    facts = pq.read_table(lake.local_path(parquet_key("facts", D)))
    assert facts.schema.equals(FACTS_SCHEMA)
    assert pa.types.is_decimal(facts.schema.field("val").type)
    assert facts.num_rows == stats.fact_rows > 0
    assert set(facts.column("tag").to_pylist()) <= all_tags()
    # TSN restated FY2020 diluted EPS 5.86 -> 5.64: both kept exactly, as decimals.
    rows = facts.filter(pa.compute.and_(pa.compute.equal(facts["cik"], TICKER_CIK["TSN"]),
                                        pa.compute.equal(facts["tag"], "EarningsPerShareDiluted"))).to_pylist()
    fy2020 = {r["val"] for r in rows if r["start"] == dt.date(2019, 9, 29) and r["end"] == dt.date(2020, 10, 3)}
    assert fy2020 == {Decimal("5.860000"), Decimal("5.640000")}
    assert stats.values_rounded == 0
    companies = pq.read_table(lake.local_path(parquet_key("companies", D))).to_pylist()
    meta = next(c for c in companies if c["cik"] == TICKER_CIK["META"])
    assert meta["ticker"] == "META" and meta["fiscal_year_end"] == "1231"
    former = pq.read_table(lake.local_path(parquet_key("former_names", D))).to_pylist()
    fb = next(f for f in former if f["cik"] == TICKER_CIK["META"])
    assert (fb["name"], fb["from_date"], fb["to_date"]) == ("Facebook Inc", dt.date(2005, 5, 6), dt.date(2021, 10, 27))


def test_idempotent_rerun_same_output(sec_mock, lake):
    _run(lake, {}, backfill=True)
    first = {t: lake.local_path(parquet_key(t, D)).read_bytes() for t in ("facts", "companies", "former_names", "filings")}
    raw_first = lake.local_path(raw_companyfacts_key(D, TICKER_CIK["WMT"])).read_bytes()
    _run(lake, {}, backfill=True)
    second = {t: lake.local_path(parquet_key(t, D)).read_bytes() for t in first}
    assert first == second
    assert raw_first == lake.local_path(raw_companyfacts_key(D, TICKER_CIK["WMT"])).read_bytes()


def test_lake_writes_to_s3_with_moto(sec_mock, tmp_path):
    with mock_aws():
        s3 = boto3.client("s3", region_name="us-east-1")
        settings = Settings(sec_user_agent=TEST_UA, local_data_dir=tmp_path / "lake", data_bucket="test-bucket")
        lake = Lake(settings, s3_client=s3)
        lake.ensure_bucket()
        tsn = TICKER_CIK["TSN"]
        (r,) = ex.extract_companyfacts(_client(), lake, [tsn], D, {})
        assert r.key == f"raw/date=2026-11-14/CIK{tsn:010d}.json.gz"
        keys = [o["Key"] for o in s3.list_objects_v2(Bucket="test-bucket")["Contents"]]
        assert keys == [r.key]


def test_second_run_on_the_same_date_merges_instead_of_overwriting(sec_mock, lake):
    """A partial (daily) run after a full (backfill) run on the same date must not drop the other companies."""
    _run(lake, {}, backfill=True)
    full = pq.read_table(lake.local_path(parquet_key("facts", D)))
    client = _client()
    aapl = TICKER_CIK["AAPL"]
    det = ex.detect_new_filings(client, lake, [aapl], D, {}, backfill=False)
    res = ex.extract_companyfacts(client, lake, [aapl], D, {})
    flatten_run(lake, D, [(r.cik, r.key, r.sha256) for r in res], [(d.cik, d.submissions_key) for d in det], all_tags())
    merged = pq.read_table(lake.local_path(parquet_key("facts", D)))
    companies = pq.read_table(lake.local_path(parquet_key("companies", D)))
    assert sorted(set(merged.column("cik").to_pylist())) == CIKS
    assert merged.num_rows == full.num_rows          # AAPL replaced by the same data, the others kept
    assert companies.num_rows == len(CIKS)
