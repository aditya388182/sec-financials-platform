"""Stop the pipeline before an empty or badly incomplete dataset goes any further (DECISIONS.md D-051).

The limits are deliberately loose: they catch a broken run, not a coverage gap (those are reported, not fatal). The
full universe averages a few thousand metric-tag facts per company, and a few foreign private issuers have none.
"""

from __future__ import annotations

from pathlib import Path

MIN_SHARE_WITH_FACTS = 0.8  # of companies that should have facts
MIN_MEAN_FACTS_PER_COMPANY = 500
RATIOS_APPLY_FROM = 20  # a daily run of a few companies can legitimately be unusual; zero facts never is


class DataVolumeError(RuntimeError):
    pass


def check_facts(companies: int, companies_with_facts: int, fact_rows: int, what: str) -> None:
    """companies = how many were expected to yield facts."""
    if companies == 0:
        return
    if fact_rows == 0:
        raise DataVolumeError(f"{what}: 0 facts from {companies} companies; refusing to continue")
    if companies < RATIOS_APPLY_FROM:
        return
    share, mean = companies_with_facts / companies, fact_rows / companies
    if share < MIN_SHARE_WITH_FACTS or mean < MIN_MEAN_FACTS_PER_COMPANY:
        raise DataVolumeError(
            f"{what}: far fewer facts than expected: {fact_rows} rows, {companies_with_facts} of {companies} companies "
            f"have any (need {MIN_SHARE_WITH_FACTS:.0%} of companies and {MIN_MEAN_FACTS_PER_COMPANY} rows each on "
            "average); refusing to continue")


def check_dataset(facts: Path, companies: Path, universe_csv: Path) -> None:
    """A whole dataset (what gets frozen): facts for nearly every company, companies for nearly all the universe."""
    import csv

    import pyarrow.parquet as pq

    with universe_csv.open() as f:
        universe = sum(1 for _ in csv.DictReader(f))
    n_companies = pq.read_metadata(companies).num_rows
    if n_companies == 0 or n_companies < MIN_SHARE_WITH_FACTS * universe:
        raise DataVolumeError(f"dataset: {n_companies} companies for a universe of {universe}; refusing to continue")
    ciks = pq.read_table(facts, columns=["cik"]).column("cik")
    check_facts(n_companies, len(ciks.unique()), len(ciks), "dataset")


def require_facts(fact_files: list[Path]) -> None:
    """A load that replaces the raw tables must bring at least one fact."""
    import pyarrow.parquet as pq

    if sum(pq.read_metadata(p).num_rows for p in fact_files) == 0:
        raise DataVolumeError(f"load: no facts in {len(fact_files)} Parquet file(s); "
                              "refusing to replace the raw tables")
