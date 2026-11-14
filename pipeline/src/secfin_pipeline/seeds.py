"""Read dbt seeds that the pipeline also needs (the metric map is the single source of tag rules)."""

from __future__ import annotations

import csv
import os
from functools import cache
from pathlib import Path

from secfin_pipeline.settings import REPO_ROOT


def _seed_dir() -> Path:
    return Path(os.environ.get("DBT_PROJECT_DIR", str(REPO_ROOT / "dbt"))) / "seeds"


@cache
def metric_tags() -> dict[str, list[tuple[str, int]]]:
    """metric -> [(tag, priority)] in priority order."""
    out: dict[str, list[tuple[str, int]]] = {}
    with (_seed_dir() / "metric_tag_map.csv").open() as f:
        for r in csv.DictReader(f):
            out.setdefault(r["metric"], []).append((r["tag"], int(r["priority"])))
    return {m: sorted(v, key=lambda x: x[1]) for m, v in out.items()}


def all_tags() -> frozenset[str]:
    return frozenset(t for v in metric_tags().values() for t, _ in v)
