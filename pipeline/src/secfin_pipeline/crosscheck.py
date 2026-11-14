"""Cross-check against SEC's frames API (SPEC 6.7) -> results/crosscheck.json.

A seeded random sample of fct_financials rows whose source fact carries a `frame` label is compared with SEC's own
per-period value (frames API, same tag, unit and frame). This checks our selection logic (dedup, latest filed,
period choice); it is not a check of SEC's data. Every mismatch gets a reason.
"""

from __future__ import annotations

import random
from collections import Counter
from decimal import Decimal
from typing import Any

from secfin_pipeline.sec_client import FRAMES_URL, SecClient, SecNotFoundError
from secfin_pipeline.settings import Settings
from secfin_pipeline.warehouse import query

POOL_SQL = """
with framed as (
    -- the frame label SEC gave to a version of the value we serve (reported values only)
    select distinct f.cik, f.metric, f.period_type, f.period_end, f.value, f.accn, f.filed, f.tag_used,
           m.frame, m.period_start, t.unit
    from marts.fct_financials f
    join intermediate.int_facts_mapped m
      on m.cik = f.cik and m.metric = f.metric and m.tag_used = f.tag_used and m.period_end = f.period_end
     and m.frame is not null
    join seeds.metric_tag_map t on t.tag = f.tag_used and t.metric = f.metric
    where f.derivation = 'reported'
      and ((f.period_type = 'annual' and m.frame not like '%Q%')
        or (f.period_type = 'quarter' and m.frame like '%Q%' and (m.frame like '%I') = (t.period_type = 'instant')))
)
select * from framed order by cik, metric, period_type, period_end, frame
"""


def crosscheck(settings: Settings, client: SecClient, sample_size: int = 100, seed: int = 20261114) -> dict[str, Any]:
    pool = query(settings, POOL_SQL)
    # one frame per served value (a value can carry several frames across versions; keep the lowest label)
    by_key: dict[tuple, dict[str, Any]] = {}
    for r in pool:
        key = (r["cik"], r["metric"], r["period_type"], r["period_end"])
        if key not in by_key or r["frame"] < by_key[key]["frame"]:
            by_key[key] = r
    keys = sorted(by_key)
    rng = random.Random(seed)
    sample = [by_key[k] for k in rng.sample(keys, min(sample_size, len(keys)))]

    frames_cache: dict[tuple[str, str, str], dict[int, dict[str, Any]] | None] = {}
    results = []
    for r in sample:
        fk = (r["tag_used"], r["unit"], r["frame"])
        if fk not in frames_cache:
            url = FRAMES_URL.format(taxonomy="us-gaap", tag=fk[0], unit=fk[1].replace("/", "-per-"), period=fk[2])
            try:
                data = client.get_json(url)
                frames_cache[fk] = {int(x["cik"]): x for x in data["data"]}
            except SecNotFoundError:
                frames_cache[fk] = None
        frame_rows = frames_cache[fk]
        ours = Decimal(r["value"])
        out = {
            "cik": r["cik"],
            "metric": r["metric"],
            "period_type": r["period_type"],
            "period_end": str(r["period_end"]),
            "tag": r["tag_used"],
            "frame": r["frame"],
            "ours": str(ours),
            "our_accn": r["accn"],
            "our_filed": str(r["filed"]),
        }
        sec = frame_rows.get(int(r["cik"])) if frame_rows else None
        if sec is None:
            out.update(
                match=False,
                reason="frame not available for this company"
                if frame_rows is not None
                else "frames endpoint returned 404 for this tag/unit/period",
            )
        else:
            theirs = Decimal(str(sec["val"]))
            out.update(sec=str(theirs), sec_accn=sec["accn"], sec_end=sec.get("end"))
            if theirs == ours:
                out.update(match=True, reason=None)
            elif sec.get("end") and sec["end"] != str(r["period_end"]):
                out.update(match=False, reason="SEC's frame uses a different period end (calendar alignment)")
            elif sec["accn"] != r["accn"]:
                out.update(
                    match=False, reason="SEC's frame uses a different filing (accession) than the version we serve"
                )
            else:
                out.update(match=False, reason="same filing, different value: selection logic disagrees with SEC")
        results.append(out)
    matches = sum(1 for x in results if x["match"])
    reasons = Counter(x["reason"] for x in results if not x["match"])
    return {
        "seed": seed,
        "pool_size": len(keys),
        "sample_size": len(results),
        "matches": matches,
        "mismatches": len(results) - matches,
        "match_rate_pct": round(100.0 * matches / len(results), 2) if results else None,
        "mismatch_reasons": dict(reasons),
        "frames_requests": len(frames_cache),
        "rows": results,
    }
