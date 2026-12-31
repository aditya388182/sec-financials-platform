"""Flatten archived SEC JSON into Parquet, one row per fact (SPEC 6.3).

Values are parsed as exact decimals (json parse_float=Decimal) and stored as DECIMAL(38,6); never floats.
"""

from __future__ import annotations

import datetime as dt
import gzip
import io
import json
import logging
from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from secfin_pipeline.checks import check_facts
from secfin_pipeline.extract import PERIODIC_FORMS
from secfin_pipeline.storage import Lake, parquet_key

log = logging.getLogger("secfin.flatten")

SCALE = Decimal("0.000001")

FACTS_SCHEMA = pa.schema([
    ("cik", pa.int32()),
    ("taxonomy", pa.string()),
    ("tag", pa.string()),
    ("unit", pa.string()),
    ("start", pa.date32()),
    ("end", pa.date32()),
    ("val", pa.decimal128(38, 6)),
    ("accn", pa.string()),
    ("fy", pa.int32()),
    ("fp", pa.string()),
    ("form", pa.string()),
    ("filed", pa.date32()),
    ("frame", pa.string()),
    ("source_sha256", pa.string()),
    ("run_date", pa.date32()),
])

COMPANIES_SCHEMA = pa.schema([
    ("cik", pa.int32()),
    ("name", pa.string()),
    ("ticker", pa.string()),
    ("exchange", pa.string()),
    ("tickers", pa.list_(pa.string())),
    ("exchanges", pa.list_(pa.string())),
    ("sic", pa.string()),
    ("sic_description", pa.string()),
    ("fiscal_year_end", pa.string()),
    ("state_of_incorporation", pa.string()),
    ("run_date", pa.date32()),
])

FORMER_NAMES_SCHEMA = pa.schema([
    ("cik", pa.int32()),
    ("name", pa.string()),
    ("from_date", pa.date32()),
    ("to_date", pa.date32()),
    ("run_date", pa.date32()),
])

FILINGS_SCHEMA = pa.schema([
    ("cik", pa.int32()),
    ("accn", pa.string()),
    ("form", pa.string()),
    ("filing_date", pa.date32()),
    ("report_date", pa.date32()),
    ("primary_document", pa.string()),
    ("run_date", pa.date32()),
])

SCHEMAS = {"facts": FACTS_SCHEMA, "companies": COMPANIES_SCHEMA, "former_names": FORMER_NAMES_SCHEMA,
           "filings": FILINGS_SCHEMA}


@dataclass
class FlattenStats:
    fact_rows: int = 0
    values_rounded: int = 0
    rows_dropped_bad: int = 0
    companies: int = 0
    former_names: int = 0
    filings: int = 0
    parquet_bytes: dict[str, int] = field(default_factory=dict)


def _date(value: str | None) -> dt.date | None:
    if not value:
        return None
    return dt.date.fromisoformat(value[:10])


def _decimal(value: Any, stats: FlattenStats) -> Decimal:
    d = value if isinstance(value, Decimal) else Decimal(value)
    q = d.quantize(SCALE, rounding=ROUND_HALF_EVEN)
    if q != d:
        stats.values_rounded += 1
    return q


def parse_json(content: bytes) -> Any:
    return json.loads(content, parse_float=Decimal)


def flatten_companyfacts(
    doc: dict[str, Any], cik: int, source_sha256: str, run_date: dt.date, tags: frozenset[str],
    stats: FlattenStats,
) -> dict[str, list]:
    cols: dict[str, list] = {name: [] for name in FACTS_SCHEMA.names}
    for taxonomy, concepts in doc.get("facts", {}).items():
        for tag, body in concepts.items():
            if tag not in tags:
                continue
            for unit, rows in body.get("units", {}).items():
                for r in rows:
                    try:
                        end = _date(r["end"])
                        filed = _date(r["filed"])
                        val = _decimal(r["val"], stats)
                    except (KeyError, ValueError, ArithmeticError):
                        stats.rows_dropped_bad += 1
                        continue
                    cols["cik"].append(cik)
                    cols["taxonomy"].append(taxonomy)
                    cols["tag"].append(tag)
                    cols["unit"].append(unit)
                    cols["start"].append(_date(r.get("start")))
                    cols["end"].append(end)
                    cols["val"].append(val)
                    cols["accn"].append(r.get("accn"))
                    cols["fy"].append(int(r["fy"]) if r.get("fy") is not None else None)
                    cols["fp"].append(r.get("fp"))
                    cols["form"].append(r.get("form"))
                    cols["filed"].append(filed)
                    cols["frame"].append(r.get("frame"))
                    cols["source_sha256"].append(source_sha256)
                    cols["run_date"].append(run_date)
    stats.fact_rows += len(cols["cik"])
    return cols


def flatten_submissions(
    doc: dict[str, Any], cik: int, run_date: dt.date, fallback_ticker: str | None = None,
    fallback_exchange: str | None = None,
) -> tuple[dict, list[dict], list[dict]]:
    tickers = [t for t in doc.get("tickers") or [] if t]
    exchanges = [e or "" for e in doc.get("exchanges") or []]
    company = {
        "cik": cik,
        "name": doc.get("name"),
        "ticker": tickers[0] if tickers else fallback_ticker,
        "exchange": (exchanges[0] if exchanges and exchanges[0] else fallback_exchange),
        "tickers": tickers,
        "exchanges": exchanges,
        "sic": doc.get("sic") or None,
        "sic_description": doc.get("sicDescription") or None,
        "fiscal_year_end": doc.get("fiscalYearEnd") or None,
        "state_of_incorporation": doc.get("stateOfIncorporation") or None,
        "run_date": run_date,
    }
    former = [
        {"cik": cik, "name": f.get("name"), "from_date": _date(f.get("from")), "to_date": _date(f.get("to")),
         "run_date": run_date}
        for f in doc.get("formerNames") or []
    ]
    recent = doc.get("filings", {}).get("recent", {})
    filings = []
    for i, form in enumerate(recent.get("form", [])):
        if form not in PERIODIC_FORMS:
            continue
        filings.append({
            "cik": cik,
            "accn": recent["accessionNumber"][i],
            "form": form,
            "filing_date": _date(recent["filingDate"][i]),
            "report_date": _date(recent.get("reportDate", [None] * (i + 1))[i]),
            "primary_document": (recent.get("primaryDocument") or [None] * (i + 1))[i] or None,
            "run_date": run_date,
        })
    return company, former, filings


def _table(rows_or_cols: list[dict] | dict[str, list], schema: pa.Schema) -> pa.Table:
    if isinstance(rows_or_cols, dict):
        return pa.Table.from_pydict(rows_or_cols, schema=schema)
    return pa.Table.from_pylist(rows_or_cols, schema=schema)


SORT_KEYS = {
    "facts": ["cik", "tag", "unit", "end", "start", "accn", "filed", "val"],
    "companies": ["cik"],
    "former_names": ["cik", "name", "from_date", "to_date"],
    "filings": ["cik", "accn"],
}


def write_parquet(table: pa.Table, lake: Lake, name: str, run_date: dt.date,
                  replace_ciks: Iterable[int] | None = None) -> int:
    """Write the date partition. If it already exists (another run on the same date, e.g. a manual run after the
    scheduled one), merge: keep the existing rows of CIKs this run did not extract, replace the rest.
    Without the merge a
    partial daily run would overwrite a full backfill of the same date (DECISIONS.md D-042)."""
    key = parquet_key(name, run_date)
    if replace_ciks is not None and lake.exists(key):
        existing = pq.read_table(io.BytesIO(lake.get(key)), schema=table.schema)
        keep = pc.invert(pc.is_in(existing["cik"], value_set=pa.array(sorted(set(replace_ciks)), pa.int32())))
        table = pa.concat_tables([existing.filter(keep), table])
    table = table.sort_by([(k, "ascending") for k in SORT_KEYS[name]])
    buf = io.BytesIO()
    pq.write_table(table, buf, compression="zstd")
    data = buf.getvalue()
    lake.put(parquet_key(name, run_date), data)
    return len(data)


def flatten_run(
    lake: Lake,
    run_date: dt.date,
    companyfacts: list[tuple[int, str, str]],
    submissions: list[tuple[int, str]],
    tags: frozenset[str],
    universe_tickers: dict[int, tuple[str, str]] | None = None,
) -> FlattenStats:
    """companyfacts: (cik, raw key, sha256); submissions: (cik, raw key). Writes four Parquet files."""
    stats = FlattenStats()
    universe_tickers = universe_tickers or {}
    fact_tables = []
    for cik, key, sha in companyfacts:
        doc = parse_json(gzip.decompress(lake.get(key)))
        cols = flatten_companyfacts(doc, cik, sha, run_date, tags, stats)
        fact_tables.append(_table(cols, FACTS_SCHEMA))
    facts = pa.concat_tables(fact_tables) if fact_tables else FACTS_SCHEMA.empty_table()
    # before anything is written
    check_facts(len(companyfacts), sum(t.num_rows > 0 for t in fact_tables), facts.num_rows, "flatten")
    # Sorted output makes reruns byte-identical regardless of thread completion order.
    facts = facts.sort_by([("cik", "ascending"), ("tag", "ascending"), ("unit", "ascending"),
                           ("end", "ascending"), ("start", "ascending"), ("accn", "ascending"),
                           ("filed", "ascending"), ("val", "ascending")])
    companies, former, filings = [], [], []
    for cik, key in sorted(submissions):
        doc = json.loads(gzip.decompress(lake.get(key)))
        fb = universe_tickers.get(cik, (None, None))
        c, f, fl = flatten_submissions(doc, cik, run_date, fb[0], fb[1])
        companies.append(c)
        former.extend(f)
        filings.extend(fl)
    stats.companies, stats.former_names, stats.filings = len(companies), len(former), len(filings)
    fact_ciks = [cik for cik, _, _ in companyfacts]
    sub_ciks = [c["cik"] for c in companies]
    stats.parquet_bytes["facts"] = write_parquet(facts, lake, "facts", run_date, fact_ciks)
    stats.parquet_bytes["companies"] = write_parquet(
        _table(companies, COMPANIES_SCHEMA), lake, "companies", run_date, sub_ciks)
    stats.parquet_bytes["former_names"] = write_parquet(
        _table(former, FORMER_NAMES_SCHEMA), lake, "former_names", run_date, sub_ciks)
    stats.parquet_bytes["filings"] = write_parquet(_table(filings, FILINGS_SCHEMA), lake, "filings", run_date, sub_ciks)
    log.info("flatten done", extra={"fact_rows": stats.fact_rows, "companies": stats.companies,
                                    "values_rounded": stats.values_rounded})
    return stats
