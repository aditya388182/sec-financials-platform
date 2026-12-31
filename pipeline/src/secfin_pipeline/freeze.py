"""Freeze one run's Parquet as the input every warehouse loads, with checksums (DECISIONS.md D-045).

data/frozen/<run_date>/{facts,companies,former_names,filings}.parquet + universe.csv + manifest.json
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

from secfin_pipeline.checks import check_dataset
from secfin_pipeline.results import git_info
from secfin_pipeline.storage import Lake, parquet_key

TABLES = ("facts", "companies", "former_names", "filings")
MANIFEST = "manifest.json"


class FrozenInputError(RuntimeError):
    pass


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def freeze(lake: Lake, run_date: dt.date, universe_csv: Path, out_root: Path) -> Path:
    """Copy the run's Parquet and the universe to out_root/<run_date>. Never overwrites a frozen input."""
    out = out_root / run_date.isoformat()
    if (out / MANIFEST).exists():
        raise FrozenInputError(f"{out} is already frozen; delete it on purpose to freeze again")
    sources = {f"{t}.parquet": lake.local_path(parquet_key(t, run_date)) for t in TABLES}
    sources["universe.csv"] = universe_csv
    missing = [str(p) for p in sources.values() if not p.exists()]
    if missing:
        raise FrozenInputError(f"nothing to freeze, missing: {missing}")
    check_dataset(sources["facts.parquet"], sources["companies.parquet"], universe_csv)
    out.mkdir(parents=True, exist_ok=True)
    files: dict[str, dict[str, Any]] = {}
    for name, src in sources.items():
        dst = out / name
        shutil.copyfile(src, dst)
        files[name] = {"sha256": sha256_file(dst), "bytes": dst.stat().st_size}
        if name.endswith(".parquet"):
            files[name]["rows"] = pq.read_metadata(dst).num_rows
    commit, dirty = git_info()
    doc = {"run_date": run_date.isoformat(), "frozen_at_utc": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
           "commit": commit, "dirty": dirty, "files": files}
    (out / MANIFEST).write_text(json.dumps(doc, indent=2) + "\n")
    return out


def verify(frozen_dir: Path) -> dict[str, Any]:
    """Check every checksum. Returns the manifest plus input_sha256, one digest naming this exact input."""
    path = frozen_dir / MANIFEST
    if not path.exists():
        raise FrozenInputError(f"no {MANIFEST} in {frozen_dir}")
    doc = json.loads(path.read_text())
    for name, meta in doc["files"].items():
        f = frozen_dir / name
        if not f.exists() or sha256_file(f) != meta["sha256"]:
            raise FrozenInputError(f"{f}: missing or its sha256 differs from {MANIFEST}")
    check_dataset(frozen_dir / "facts.parquet", frozen_dir / "companies.parquet", frozen_dir / "universe.csv")
    lines = "".join(f"{n} {m['sha256']}\n" for n, m in sorted(doc["files"].items()))
    doc["input_sha256"] = hashlib.sha256(lines.encode()).hexdigest()
    return doc


def frozen_files(frozen_dir: Path, run_date: str) -> dict[str, list[tuple[dt.date, Path]]]:
    d = dt.date.fromisoformat(run_date)
    return {t: [(d, (frozen_dir / f"{t}.parquet").resolve())] for t in TABLES}
