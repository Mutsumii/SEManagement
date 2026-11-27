"""Small HTTP helpers for live tests. No extra dependency."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from tests.support.paths import ROOT


def api_base() -> str:
    return os.environ.get("G02_API_BASE", "http://127.0.0.1:8000").rstrip("/")


def probe_health(timeout: float = 2.0) -> tuple[bool, str, dict | None]:
    url = api_base() + "/api/v1/health"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            body = json.loads(response.read().decode("utf-8"))
            return True, f"HTTP {response.status} {url}", body
    except Exception as exc:  # noqa: BLE001 - live probe must record the real failure
        return False, f"{url} {type(exc).__name__}: {exc}", None


def post_json(path: str, payload: dict, timeout: float) -> tuple[int, dict | str]:
    url = api_base() + path
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            parsed = raw
        return exc.code, parsed


def repo_relative(path: str) -> str:
    return (ROOT / path).as_posix()
