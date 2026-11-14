"""Incremental, idempotent extraction (SPEC 6.2).

detect_new_filings: fetch submissions for every universe CIK, archive them, and mark a CIK changed when
its newest 10-K/10-Q/10-K/A/10-Q/A accession differs from pipeline.filing_state (backfill: all changed).
extract_companyfacts: fetch companyfacts for changed CIKs, archive the exact bytes gzipped, and skip a
CIK whose sha256 equals the stored one. State is NOT updated here; record_run does that after publish.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import logging
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from typing import Any

from secfin_pipeline.sec_client import COMPANYFACTS_URL, SUBMISSIONS_URL, SecClient, SecNotFoundError
from secfin_pipeline.state import FilingState
from secfin_pipeline.storage import Lake, gzip_bytes, raw_companyfacts_key, raw_submissions_key

log = logging.getLogger("secfin.extract")

PERIODIC_FORMS = ("10-K", "10-Q", "10-K/A", "10-Q/A")
WORKERS = 8  # concurrency only hides latency; the shared limiter still caps the rate at 8/s


@dataclass(frozen=True)
class Detection:
    cik: int
    newest_accession: str | None
    newest_filed: str | None
    changed: bool
    reason: str
    submissions_key: str
    periodic_filings: int


@dataclass(frozen=True)
class Extraction:
    cik: int
    status: str  # written | unchanged | not_found
    sha256: str | None
    key: str | None
    json_bytes: int
    stored_bytes: int


def newest_periodic_filing(submissions: dict[str, Any]) -> tuple[str | None, str | None, int]:
    recent = submissions.get("filings", {}).get("recent", {})
    forms = recent.get("form", [])
    best: tuple[str, str] | None = None
    count = 0
    for i, form in enumerate(forms):
        if form not in PERIODIC_FORMS:
            continue
        count += 1
        filed = recent["filingDate"][i]
        accn = recent["accessionNumber"][i]
        # Newest by filing date, then accession, so the choice is deterministic.
        if best is None or (filed, accn) > (best[1], best[0]):
            best = (accn, filed)
    return (best[0], best[1], count) if best else (None, None, count)


def _detect_one(
    client: SecClient, lake: Lake, cik: int, run_date: dt.date, state: FilingState | None, backfill: bool
) -> Detection:
    resp = client.get(SUBMISSIONS_URL.format(cik=cik))
    key = raw_submissions_key(run_date, cik)
    lake.put(key, gzip_bytes(resp.content))
    accn, filed, count = newest_periodic_filing(resp.json())
    if backfill:
        changed, reason = True, "backfill"
    elif state is None:
        changed, reason = True, "new_cik"
    elif accn != state.last_accession:
        changed, reason = True, "new_filing"
    else:
        changed, reason = False, "unchanged"
    return Detection(cik, accn, filed, changed, reason, key, count)


def detect_new_filings(
    client: SecClient,
    lake: Lake,
    ciks: Iterable[int],
    run_date: dt.date,
    state: dict[int, FilingState],
    backfill: bool = False,
) -> list[Detection]:
    ciks = list(ciks)
    with ThreadPoolExecutor(WORKERS) as pool:
        results = list(pool.map(lambda c: _detect_one(client, lake, c, run_date, state.get(c), backfill), ciks))
    log.info("detect done", extra={"ciks": len(ciks), "changed": sum(r.changed for r in results)})
    return results


def _extract_one(
    client: SecClient, lake: Lake, cik: int, run_date: dt.date, state: FilingState | None, force: bool
) -> Extraction:
    try:
        resp = client.get(COMPANYFACTS_URL.format(cik=cik))
    except SecNotFoundError:
        log.warning("companyfacts not found", extra={"cik": cik})
        return Extraction(cik, "not_found", None, None, 0, 0)
    sha = hashlib.sha256(resp.content).hexdigest()
    if not force and state is not None and state.companyfacts_sha256 == sha:
        return Extraction(cik, "unchanged", sha, None, len(resp.content), 0)
    key = raw_companyfacts_key(run_date, cik)
    blob = gzip_bytes(resp.content)
    lake.put(key, blob)
    return Extraction(cik, "written", sha, key, len(resp.content), len(blob))


def extract_companyfacts(
    client: SecClient,
    lake: Lake,
    ciks: Iterable[int],
    run_date: dt.date,
    state: dict[int, FilingState],
    force: bool = False,
) -> list[Extraction]:
    ciks = list(ciks)
    with ThreadPoolExecutor(WORKERS) as pool:
        results = list(pool.map(lambda c: _extract_one(client, lake, c, run_date, state.get(c), force), ciks))
    log.info(
        "extract done",
        extra={"ciks": len(ciks), "written": sum(r.status == "written" for r in results),
               "unchanged": sum(r.status == "unchanged" for r in results)},
    )
    return results


def to_dicts(items: Iterable[Detection | Extraction]) -> list[dict[str, Any]]:
    return [asdict(i) for i in items]
