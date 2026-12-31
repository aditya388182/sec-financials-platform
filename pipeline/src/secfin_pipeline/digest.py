"""Compare the marts across warehouses: the publisher's counts and sums, plus a digest of every row.

Sums alone miss values swapped between rows or a changed text column. The row digest is the sum (mod 2^256) of the
sha256 of each canonically formatted row, so it ignores row order, keeps duplicates and needs constant memory.
"""

from __future__ import annotations

import datetime as dt
import hashlib
from collections.abc import Iterable
from decimal import Decimal
from typing import Any


def canonical(v: Any) -> str:
    """One text form per value, whatever type the warehouse client returns it as."""
    if v is None:
        return "\\N"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float, Decimal)):
        d = Decimal(str(v))
        return format(d.normalize(), "f") if d != 0 else "0"
    if isinstance(v, (dt.date, dt.datetime)):
        return v.isoformat()
    return str(v)


def rows_digest(rows: Iterable[Iterable[Any]]) -> tuple[int, str]:
    total, n = 0, 0
    for row in rows:
        # length-prefixed, so a separator inside a value cannot make two different rows look the same
        line = "".join(f"{len(c)}:{c}" for c in map(canonical, row))
        total = (total + int.from_bytes(hashlib.sha256(line.encode()).digest(), "big")) % (1 << 256)
        n += 1
    return n, f"{total:064x}"


def compare(snapshots: dict[str, dict[str, dict[str, str]]]) -> dict[str, Any]:
    """snapshots: target -> mart -> {check: value}. Every pair of targets is compared mart by mart."""
    targets = list(snapshots)
    pairs = {}
    for i, a in enumerate(targets):
        for b in targets[i + 1:]:
            marts = []
            for mart, left in snapshots[a].items():
                right = snapshots[b].get(mart, {})
                diffs = {k: {a: left.get(k), b: right.get(k)} for k in sorted(set(left) | set(right))
                         if left.get(k) != right.get(k)}
                marts.append({"mart": mart, "match": not diffs, "differences": diffs})
            pairs[f"{a}_vs_{b}"] = {"exact_match": all(m["match"] for m in marts), "marts": marts}
    return pairs
