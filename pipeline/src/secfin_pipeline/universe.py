"""Universe selection (SPEC 5.3): top 500 NYSE/Nasdaq companies by revenue in SEC frames.

Rule, reproducible from SEC data alone:
1. company_tickers_exchange.json; keep CIKs with a ticker on NYSE or Nasdaq. A CIK's ticker is
   the first NYSE/Nasdaq row for that CIK in SEC's file order.
2. Latest complete calendar year Y with frames data: the previous calendar year once April has
   started (large filers' 10-Ks are due within 60 days of year end), else the year before that.
3. For each revenue tag in the metric map, fetch frames us-gaap/<tag>/USD/CY<Y>; take each CIK's
   largest value across tags.
4. Rank by that value descending, ties broken by CIK ascending; keep the top N (500).
"""

from __future__ import annotations

import csv
import datetime as dt
import logging
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from secfin_pipeline.sec_client import FRAMES_URL, TICKERS_EXCHANGE_URL, SecClient, SecNotFoundError
from secfin_pipeline.seeds import metric_tags

log = logging.getLogger("secfin.universe")

EXCHANGES = {"NYSE", "Nasdaq"}
FIELDS = ["cik", "ticker", "name", "exchange", "revenue_tag", "revenue_value", "frame"]


@dataclass(frozen=True)
class UniverseRow:
    cik: int
    ticker: str
    name: str
    exchange: str
    revenue_tag: str
    revenue_value: Decimal
    frame: str


def latest_complete_year(today: dt.date) -> int:
    return today.year - 1 if today.month >= 4 else today.year - 2


def listed_companies(tickers_json: dict) -> dict[int, tuple[str, str, str]]:
    fields = tickers_json["fields"]
    i_cik, i_name, i_ticker, i_exch = (fields.index(k) for k in ("cik", "name", "ticker", "exchange"))
    out: dict[int, tuple[str, str, str]] = {}
    for row in tickers_json["data"]:
        if row[i_exch] in EXCHANGES and row[i_cik] not in out:
            out[int(row[i_cik])] = (row[i_ticker], row[i_name], row[i_exch])
    return out


def rank(
    listed: dict[int, tuple[str, str, str]],
    frames: dict[str, list[dict]],
    frame_label: str,
    size: int,
) -> list[UniverseRow]:
    best: dict[int, tuple[Decimal, str]] = {}
    for tag, rows in frames.items():
        for r in rows:
            cik = int(r["cik"])
            if cik not in listed:
                continue
            val = Decimal(str(r["val"]))
            if cik not in best or val > best[cik][0]:
                best[cik] = (val, tag)
    ordered = sorted(best.items(), key=lambda kv: (-kv[1][0], kv[0]))[:size]
    return [
        UniverseRow(cik, listed[cik][0], listed[cik][1], listed[cik][2], tag, val, frame_label)
        for cik, (val, tag) in ordered
    ]


def build_universe(client: SecClient, today: dt.date, size: int = 500) -> tuple[list[UniverseRow], dict]:
    listed = listed_companies(client.get_json(TICKERS_EXCHANGE_URL))
    year = latest_complete_year(today)
    frame_label = f"CY{year}"
    revenue_tags = [t for t, _ in metric_tags()["revenue"]]
    frames: dict[str, list[dict]] = {}
    for tag in revenue_tags:
        try:
            data = client.get_json(FRAMES_URL.format(taxonomy="us-gaap", tag=tag, unit="USD", period=frame_label))
            frames[tag] = data["data"]
        except SecNotFoundError:
            frames[tag] = []
        log.info("frames fetched", extra={"tag": tag, "frame": frame_label, "rows": len(frames[tag])})
    rows = rank(listed, frames, frame_label, size)
    meta = {
        "count": len(rows),
        "frame": frame_label,
        "listed_ciks_nyse_nasdaq": len(listed),
        "frame_rows_per_tag": {t: len(v) for t, v in frames.items()},
        "revenue_tags_used": {t: sum(1 for r in rows if r.revenue_tag == t) for t in revenue_tags},
        "smallest_revenue_in_universe": str(rows[-1].revenue_value) if rows else None,
    }
    return rows, meta


def write_csv(rows: list[UniverseRow], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(FIELDS)
        for r in rows:
            w.writerow([r.cik, r.ticker, r.name, r.exchange, r.revenue_tag, r.revenue_value, r.frame])


def read_csv(path: Path) -> list[UniverseRow]:
    with path.open() as f:
        return [
            UniverseRow(int(r["cik"]), r["ticker"], r["name"], r["exchange"], r["revenue_tag"],
                        Decimal(r["revenue_value"]), r["frame"])
            for r in csv.DictReader(f)
        ]
