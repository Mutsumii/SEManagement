"""Basic single-user performance smoke. Not a concurrency test."""

from __future__ import annotations

import time

import pytest

from tests.support.http_api import api_base, probe_health
from tests.support.paths import ENTITY_P95_MS, ENTITY_REQUESTS, HEALTH_MAX_MS, HEALTH_P95_MS, HEALTH_REQUESTS


def _percentile(samples: list[float]) -> float:
    ordered = sorted(samples)
    index = min(len(ordered) - 1, max(0, int(round(0.95 * (len(ordered) - 1)))))
    return ordered[index]


def test_smoke_thresholds_stay_single_user() -> None:
    assert HEALTH_REQUESTS == 20
    assert HEALTH_P95_MS == 1000
    assert HEALTH_MAX_MS == 3000
    assert ENTITY_REQUESTS == 10
    assert ENTITY_P95_MS == 2000


@pytest.mark.live
def test_health_and_entity_list_latency() -> None:
    reachable, detail, _body = probe_health()
    if not reachable:
        pytest.skip(f"BLOCKED: {detail}")

    health_samples: list[float] = []
    for _ in range(HEALTH_REQUESTS):
        started = time.perf_counter()
        ok, probe_detail, _body = probe_health(timeout=3)
        elapsed = (time.perf_counter() - started) * 1000
        assert ok, probe_detail
        health_samples.append(elapsed)

    import json
    import urllib.request

    entity_samples: list[float] = []
    url = api_base() + "/api/v1/knowledge/entities?limit=20&offset=0"
    for _ in range(ENTITY_REQUESTS):
        started = time.perf_counter()
        with urllib.request.urlopen(url, timeout=3) as response:
            payload = json.loads(response.read().decode("utf-8"))
            assert response.status == 200
        entity_samples.append((time.perf_counter() - started) * 1000)
        assert payload["ok"] is True
        assert "items" in payload["data"]

    assert max(health_samples) < HEALTH_MAX_MS
    assert _percentile(health_samples) < HEALTH_P95_MS
    assert _percentile(entity_samples) < ENTITY_P95_MS
