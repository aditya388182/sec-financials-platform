"""results/api_latency.json from a Gatling run's console summary (make load). Labelled local: it measures this box, not AWS.

Usage: python scripts/load_result.py <gatling console log> <rate> <seconds> <target>
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from secfin_pipeline.results import write_result


def main() -> None:
    log_path, rate, seconds, target = sys.argv[1], float(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
    text = Path(log_path).read_text()
    final = text[text.rindex("---- Global Information"):]
    def num(label: str) -> float:
        m = re.search(rf"> {re.escape(label)}\s+\|\s+([\d,.]+)", final)
        if not m:
            raise SystemExit(f"missing '{label}' in the Gatling summary")
        return float(m.group(1).replace(",", ""))
    ko = re.search(r"> request count\s+\|\s+[\d,]+\s+\|\s+[\d,]+\s+\|\s+([\d,]+|-)", final)
    requests = {}
    for name, total, ok, bad in re.findall(r"^> ([a-z_ ]+?)\s+\|\s+([\d,]+) \|\s+([\d,]+) \|\s+([\d,]+)\s*$", text, re.M):
        requests[name.strip()] = {"count": int(total.replace(",", "")), "ok": int(ok.replace(",", "")),
                                  "ko": int(bad.replace(",", ""))}
    report = re.findall(r"file://\S+/(apisimulation-\d+)/index.html", text)
    payload = {
        "label": "local",
        "note": "Gatling on the build box against the compose e2e stack (nginx -> API -> Postgres, 5-company fixture); "
                "the anonymous rate limit was raised for the run so it measures serving latency, not the limiter. "
                "Repeated reads hit the Caffeine cache keyed by data version, as they would in production.",
        "target": target,
        "injection": {"ramp_seconds": 10, "users_per_second": rate, "steady_seconds": seconds},
        "requests": int(num("request count")),
        "errors": 0 if (ko is None or ko.group(1) == "-") else int(ko.group(1).replace(",", "")),
        "mean_rps": num("mean throughput (rps)"),
        "latency_ms": {"min": num("min response time (ms)"), "mean": num("mean response time (ms)"),
                       "p50": num("response time 50th percentile (ms)"), "p75": num("response time 75th percentile (ms)"),
                       "p95": num("response time 95th percentile (ms)"), "p99": num("response time 99th percentile (ms)"),
                       "max": num("max response time (ms)")},
        "per_request_counts": requests,
        "gatling_report": report[-1] if report else None,
    }
    write_result("api_latency", payload, command="make load")
    print({k: payload[k] for k in ("requests", "errors", "mean_rps", "latency_ms")})


if __name__ == "__main__":
    main()
