"""Write results/*.json with provenance: commit, dirty, generated_at_utc, command."""

from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from secfin_pipeline.settings import REPO_ROOT


def git_info() -> tuple[str, bool]:
    commit = os.environ.get("GIT_COMMIT", "")
    dirty_env = os.environ.get("GIT_DIRTY")
    try:
        if not commit:
            commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True,
                                    check=True).stdout.strip()
        if dirty_env is None:
            out = subprocess.run(["git", "status", "--porcelain"], cwd=REPO_ROOT,
                                 capture_output=True, text=True, check=True).stdout
            # Generated evidence (results/, screenshots, README numbers) does not make the tree dirty.
            generated = ("results/", "data/frozen/", "docs/screenshots/", "README.md", "DONE.md",
                         "pipeline/universe/universe.csv")
            dirty = any(not line[3:].startswith(generated) for line in out.splitlines() if line.strip())
        else:
            dirty = dirty_env.lower() in ("1", "true", "yes")
    except (OSError, subprocess.CalledProcessError):
        return commit or "unknown", dirty_env is not None and dirty_env.lower() in ("1", "true", "yes")
    return commit, dirty


def write_result(name: str, payload: dict[str, Any], command: str | None = None,
                 results_dir: Path | None = None) -> Path:
    commit, dirty = git_info()
    doc = {
        "commit": commit,
        "dirty": dirty,
        "generated_at_utc": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "command": command or os.environ.get("RESULT_COMMAND") or " ".join(["secfin", *sys.argv[1:]]),
        **payload,
    }
    out_dir = results_dir or Path(os.environ.get("RESULTS_DIR", str(REPO_ROOT / "results")))
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{name}.json"
    path.write_text(json.dumps(doc, indent=2, default=str) + "\n")
    return path
