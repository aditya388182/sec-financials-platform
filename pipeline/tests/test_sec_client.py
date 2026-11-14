from __future__ import annotations

import gzip
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
import respx

from secfin_pipeline.sec_client import (
    RateLimiter,
    SecClient,
    SecForbiddenError,
    SecRetriesExhaustedError,
    SecUserAgentMissingError,
)
from tests.conftest import TEST_UA

URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK0000320193.json"


class Sleeps:
    def __init__(self) -> None:
        self.calls: list[float] = []

    def __call__(self, s: float) -> None:
        self.calls.append(s)


def test_rate_limiter_timed_never_exceeds_8_per_second():
    """Real clock, 8 threads, 48 requests: no 1-second window may hold more than 8 request starts."""
    starts: list[float] = []
    lock = threading.Lock()

    def handler(request: httpx.Request) -> httpx.Response:
        with lock:
            starts.append(time.monotonic())
        return httpx.Response(200, json={})

    client = SecClient(TEST_UA, rate_per_second=8.0, transport=httpx.MockTransport(handler))
    t0 = time.monotonic()
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda _: client.get(URL), range(48)))
    elapsed = time.monotonic() - t0
    starts.sort()
    worst = max(sum(1 for t in starts if s <= t < s + 1.0) for s in starts)
    assert worst <= 8, f"{worst} requests in one second"
    assert elapsed >= 5 * 1.0  # 48 requests need at least 5 full windows after the first 8
    assert client.stats.max_requests_in_any_second() <= 8


def test_rate_limiter_window_with_fake_clock():
    now = [0.0]
    lim = RateLimiter(8.0, clock=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s))
    times = [lim.acquire() for _ in range(17)]
    assert times[:8] == [0.0] * 8
    assert times[8] == pytest.approx(1.05)
    assert times[16] == pytest.approx(2.10)
    for i in range(len(times) - 8):
        assert times[i + 8] - times[i] >= 1.0


def test_rate_above_cap_rejected():
    with pytest.raises(ValueError):
        SecClient(TEST_UA, rate_per_second=9)


@respx.mock
def test_retry_after_honored():
    route = respx.get(URL).mock(side_effect=[
        httpx.Response(429, headers={"Retry-After": "3"}),
        httpx.Response(200, json={"ok": True}),
    ])
    sleeps = Sleeps()
    client = SecClient(TEST_UA, sleep=sleeps)
    assert client.get_json(URL) == {"ok": True}
    assert route.call_count == 2
    assert 3.0 in sleeps.calls
    assert client.stats.http_429 == 1 and client.stats.retries == 1


@respx.mock
def test_5xx_backoff_then_give_up_after_5_attempts():
    respx.get(URL).mock(return_value=httpx.Response(503))
    sleeps = Sleeps()
    client = SecClient(TEST_UA, sleep=sleeps, backoff_base=1.0)
    with pytest.raises(SecRetriesExhaustedError, match="5 attempts"):
        client.get(URL)
    assert client.stats.requests == 5
    backoffs = [s for s in sleeps.calls if s >= 0.5]  # ignore limiter waits
    assert len(backoffs) == 4
    # exponential with jitter: attempt n waits in [2^(n-1)/2, 2^(n-1)]
    for n, s in enumerate(backoffs, start=1):
        assert 2 ** (n - 1) / 2 <= s <= 2 ** (n - 1)


@respx.mock
def test_403_surfaces_user_agent_hint():
    respx.get(URL).mock(return_value=httpx.Response(403))
    with pytest.raises(SecForbiddenError, match="SEC_USER_AGENT"):
        SecClient(TEST_UA).get(URL)


def test_missing_user_agent_fails_before_any_request():
    with pytest.raises(SecUserAgentMissingError, match="403"):
        SecClient("  ")


@respx.mock
def test_headers_gzip_and_user_agent_never_logged(caplog):
    payload = b'{"facts": {}}'
    route = respx.get(URL).mock(return_value=httpx.Response(
        200, content=gzip.compress(payload), headers={"Content-Encoding": "gzip"}))
    with caplog.at_level(logging.DEBUG):
        r = SecClient(TEST_UA).get(URL)
    req = route.calls.last.request
    assert req.headers["User-Agent"] == TEST_UA
    assert "gzip" in req.headers["Accept-Encoding"]
    assert r.content == payload  # decoded
    assert r.bytes_downloaded < len(payload) + 64
    logged = " ".join(f"{rec.getMessage()} {rec.__dict__}" for rec in caplog.records)
    assert "sec request" in logged
    assert TEST_UA not in logged and "test@example.invalid" not in logged
