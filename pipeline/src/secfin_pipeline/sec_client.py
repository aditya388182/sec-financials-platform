"""Rate-limited, retrying SEC EDGAR HTTP client.

Rules (SPEC 5.2): send SEC_USER_AGENT on every request, never exceed 8 requests/s
across all threads, retry 429/5xx with exponential backoff and jitter honoring
Retry-After, give up after 5 attempts. The User-Agent is never logged.
"""

from __future__ import annotations

import collections
import email.utils
import json
import logging
import random
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

import httpx

log = logging.getLogger("secfin.sec_client")

RETRYABLE = {429, 500, 502, 503, 504}


class SecError(RuntimeError):
    """Base class for SEC client failures."""


class SecUserAgentMissingError(SecError):
    pass


class SecForbiddenError(SecError):
    pass


class SecNotFoundError(SecError):
    pass


class SecRetriesExhaustedError(SecError):
    pass


class RateLimiter:
    """Thread-safe sliding-window limiter over *actual* release times.

    At most `rate` releases happen inside any window of `window` seconds. The window is 1 s plus a
    small safety margin (50 ms) that covers the jitter between a release and the moment the request
    is really sent, so the observed rate at the wire stays at or under the cap.

    (A first version spaced *scheduled* start times 1/rate apart; the timed test showed 9 requests in
    one second when a sleeping thread woke late. See DECISIONS.md D-011.)
    """

    def __init__(
        self,
        rate_per_second: float,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        margin: float = 0.05,
    ) -> None:
        if rate_per_second <= 0:
            raise ValueError("rate must be positive")
        self.capacity = max(1, int(rate_per_second))
        self.window = (self.capacity / rate_per_second) + margin
        self._clock = clock
        self._sleep = sleep
        self._lock = threading.Lock()
        self._released: collections.deque[float] = collections.deque()

    def acquire(self) -> float:
        """Block until a request may start; returns the release time."""
        with self._lock:  # held while waiting, so threads are released one by one in arrival order
            while True:
                now = self._clock()
                while self._released and now - self._released[0] >= self.window:
                    self._released.popleft()
                if len(self._released) < self.capacity:
                    self._released.append(now)
                    return now
                self._sleep(self._released[0] + self.window - now)


@dataclass
class ClientStats:
    requests: int = 0
    retries: int = 0
    http_429: int = 0
    bytes_downloaded: int = 0
    bytes_decoded: int = 0
    start_times: list[float] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def max_requests_in_any_second(self) -> int:
        """Highest number of request starts inside any one-second sliding window."""
        ts = sorted(self.start_times)
        best, j = 0, 0
        for i, t in enumerate(ts):
            while ts[j] <= t - 1.0:
                j += 1
            best = max(best, i - j + 1)
        return best

    def as_dict(self) -> dict[str, Any]:
        return {
            "requests": self.requests,
            "retries": self.retries,
            "http_429": self.http_429,
            "bytes_downloaded": self.bytes_downloaded,
            "bytes_decoded": self.bytes_decoded,
            "max_requests_in_any_1s_window": self.max_requests_in_any_second(),
        }


@dataclass(frozen=True)
class SecResponse:
    url: str
    status: int
    content: bytes
    bytes_downloaded: int
    elapsed_ms: float

    def json(self) -> Any:
        return json.loads(self.content)


def _retry_after_seconds(value: str | None) -> float | None:
    if not value:
        return None
    value = value.strip()
    if value.isdigit():
        return float(value)
    try:
        when = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    return max(0.0, when.timestamp() - time.time())


class SecClient:
    def __init__(
        self,
        user_agent: str,
        rate_per_second: float = 8.0,
        max_attempts: int = 5,
        backoff_base: float = 1.0,
        backoff_cap: float = 60.0,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not user_agent or not user_agent.strip():
            raise SecUserAgentMissingError(
                "SEC_USER_AGENT is not set. SEC rejects requests without a User-Agent "
                "of the form 'Name email' (HTTP 403). Set it in .env."
            )
        if rate_per_second > 8.0:
            raise ValueError("this project caps SEC traffic at 8 requests per second")
        self._sleep = sleep
        self._clock = clock
        self.limiter = RateLimiter(rate_per_second, clock=clock, sleep=sleep)
        self.max_attempts = max_attempts
        self.backoff_base = backoff_base
        self.backoff_cap = backoff_cap
        self.stats = ClientStats()
        self._http = httpx.Client(
            http2=False,
            headers={"User-Agent": user_agent, "Accept-Encoding": "gzip"},
            timeout=httpx.Timeout(connect=10.0, read=60.0, write=30.0, pool=30.0),
            transport=transport,
            follow_redirects=True,
        )

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> SecClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _backoff(self, attempt: int, retry_after: float | None) -> float:
        if retry_after is not None:
            return min(retry_after, self.backoff_cap)
        base = min(self.backoff_cap, self.backoff_base * (2 ** (attempt - 1)))
        return base / 2 + random.uniform(0, base / 2)

    def get(self, url: str) -> SecResponse:
        path = urlsplit(url).path
        last_error = ""
        for attempt in range(1, self.max_attempts + 1):
            self.limiter.acquire()
            started = self._clock()  # observed send time, measured after the limiter released us
            with self.stats._lock:
                self.stats.requests += 1
                self.stats.start_times.append(started)
                if attempt > 1:
                    self.stats.retries += 1
            t0 = time.perf_counter()
            try:
                resp = self._http.get(url)
                content = resp.content
            except httpx.TransportError as exc:
                ms = (time.perf_counter() - t0) * 1000
                last_error = type(exc).__name__
                log.warning(
                    "sec request failed",
                    extra={"path": path, "status": None, "ms": round(ms, 1), "attempt": attempt,
                           "error": last_error},
                )
                if attempt < self.max_attempts:
                    self._sleep(self._backoff(attempt, None))
                continue
            ms = (time.perf_counter() - t0) * 1000
            downloaded = resp.num_bytes_downloaded
            with self.stats._lock:
                self.stats.bytes_downloaded += downloaded
                self.stats.bytes_decoded += len(content)
                if resp.status_code == 429:
                    self.stats.http_429 += 1
            log.info(
                "sec request",
                extra={"path": path, "status": resp.status_code, "bytes": downloaded,
                       "decoded_bytes": len(content), "ms": round(ms, 1), "attempt": attempt},
            )
            if resp.status_code == 200:
                return SecResponse(url, 200, content, downloaded, ms)
            if resp.status_code == 403:
                raise SecForbiddenError(
                    f"SEC returned 403 for {path}. SEC blocks requests without a valid "
                    "User-Agent ('Name email') or over the rate limit; check SEC_USER_AGENT."
                )
            if resp.status_code == 404:
                raise SecNotFoundError(f"SEC returned 404 for {path}")
            if resp.status_code in RETRYABLE:
                last_error = f"HTTP {resp.status_code}"
                if attempt < self.max_attempts:
                    self._sleep(self._backoff(attempt, _retry_after_seconds(resp.headers.get("Retry-After"))))
                continue
            raise SecError(f"SEC returned unexpected HTTP {resp.status_code} for {path}")
        raise SecRetriesExhaustedError(f"gave up on {path} after {self.max_attempts} attempts ({last_error})")

    def get_json(self, url: str) -> Any:
        return self.get(url).json()


SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
COMPANYFACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
FRAMES_URL = "https://data.sec.gov/api/xbrl/frames/{taxonomy}/{tag}/{unit}/{period}.json"
TICKERS_EXCHANGE_URL = "https://www.sec.gov/files/company_tickers_exchange.json"


def filing_index_url(cik: int, accn: str) -> str:
    return f"https://www.sec.gov/Archives/edgar/data/{cik}/{accn.replace('-', '')}/"
