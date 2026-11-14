"""Deploy smoke test (SPEC 12.3 step 4): readiness, a company search, a financials call, an ETag 304 and a 429 after a
burst, against BASE_URL (production: https://sec.<domain>). Writes results/deploy_smoke.json (or SMOKE_OUT).
Standard library only, so the deploy workflow needs nothing installed. Exit code 1 if any check fails.

Usage: python scripts/smoke_test.py https://sec.example.com [label]
"""

from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path


def get(url: str, headers: dict[str, str] | None = None) -> tuple[int, dict[str, str], bytes, float]:
    if not url.startswith(("http://", "https://")):
        raise ValueError("only http(s) URLs")
    req = urllib.request.Request(url, headers=  # noqa: S310 (scheme checked above)
        {"User-Agent": "secfin-smoke", **(headers or {})})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=20) as r:  # noqa: S310 (scheme checked above)
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read(), (time.perf_counter() - t0) * 1000
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read(), (time.perf_counter() - t0) * 1000


def main() -> None:
    base = sys.argv[1].rstrip("/")
    label = sys.argv[2] if len(sys.argv) > 2 else "production"
    checks: list[dict[str, object]] = []

    def check(name: str, ok: bool, **detail: object) -> None:
        checks.append({"check": name, "ok": ok, **detail})
        print(f"{'PASS' if ok else 'FAIL'} {name} {detail}")

    s, h, b, ms = get(f"{base}/readyz")
    check("readiness", s == 200 and b'"UP"' in b, status=s, ms=round(ms, 1))

    s, h, b, ms = get(f"{base}/api/v1/companies?q=apple&limit=3")
    items = json.loads(b).get("items", []) if s == 200 else []
    check("company search", s == 200 and any(i.get("ticker") == "AAPL" for i in items), status=s, ms=round(ms, 1),
          data_version=h.get("x-data-version"))

    s, h, b, ms = get(f"{base}/api/v1/companies/AAPL/financials?metrics=revenue&freq=annual")
    points = json.loads(b)["metrics"][0]["points"] if s == 200 else []
    check("financials", s == 200 and len(points) > 0, status=s, ms=round(ms, 1), points=len(points))

    etag = h.get("etag")
    s2, _, _, ms = get(f"{base}/api/v1/companies/AAPL/financials?metrics=revenue&freq=annual",
                        {"If-None-Match": etag or ""})
    check("etag 304", etag is not None and s2 == 304, status=s2, etag=etag, ms=round(ms, 1))

    limit = None
    hit = None
    for i in range(1, 200):
        s, h, b, _ = get(f"{base}/api/v1/metrics")
        limit = h.get("x-ratelimit-limit", limit)
        if s == 429:
            hit = {"after_requests": i, "retry_after": h.get("retry-after"), "code": json.loads(b).get("code")}
            break
    check("429 after a burst", hit is not None and hit.get("code") == "RATE_LIMITED" and hit.get("retry_after") is not None,
          limit_per_minute=limit, **(hit or {}))

    try:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True).stdout.strip())
    except (OSError, subprocess.CalledProcessError):
        commit, dirty = os.environ.get("GITHUB_SHA", "unknown"), False
    out = {
        "commit": commit, "dirty": dirty, "generated_at_utc": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "command": f"python scripts/smoke_test.py {base} {label}", "label": label, "base_url": base,
        "passed": all(c["ok"] for c in checks), "checks": checks,
    }
    path = Path(os.environ.get("SMOKE_OUT", "results/deploy_smoke.json"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=2) + "\n")
    print(f"wrote {path}; passed={out['passed']}")
    sys.exit(0 if out["passed"] else 1)


if __name__ == "__main__":
    main()
