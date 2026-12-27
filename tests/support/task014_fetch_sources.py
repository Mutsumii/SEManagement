"""Fetch only the five HTML sources explicitly authorized by TASK-014.

The request is anonymous, read-only, cookie-free, and never follows redirects.
Raw bytes stay under data/imports/task014/ and are not copied into reports.
"""
from __future__ import annotations

import hashlib
import json
import socket
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "data" / "imports" / "task014"

SOURCES = {
    "b200-guide": (
        "https://docs.nvidia.com/cuda/archive/12.9.2/"
        "blackwell-tuning-guide/index.html"
    ),
    "cuda-guide": (
        "https://docs.nvidia.com/cuda/archive/12.9.0/"
        "cuda-c-programming-guide/index.html"
    ),
    "nvlink": "https://www.nvidia.com/en-us/data-center/nvlink/",
    "a100": "https://www.nvidia.com/en-us/data-center/a100/",
    "l40s": "https://www.nvidia.com/en-us/data-center/l40s/",
}
MAX_BYTES = 20 * 1024 * 1024


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _fetch(url: str) -> dict:
    request = urllib.request.Request(
        url,
        method="GET",
        headers={
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.1",
            "User-Agent": "G02-local-research/1.0 (anonymous read-only fetch)",
        },
    )
    opener = urllib.request.build_opener(_NoRedirect)
    result = {
        "requested_url": url,
        "fetched_at": _now(),
        "status": None,
        "ok": False,
        "final_url": url,
        "content_type": None,
        "last_modified": None,
        "etag": None,
        "bytes": 0,
        "sha256": None,
        "error": None,
    }
    try:
        with opener.open(request, timeout=45) as response:
            status = int(response.status)
            final_url = str(response.geturl())
            result.update(
                status=status,
                final_url=final_url,
                content_type=response.headers.get("Content-Type"),
                last_modified=response.headers.get("Last-Modified"),
                etag=response.headers.get("ETag"),
            )
            chunks = []
            size = 0
            while True:
                chunk = response.read(65536)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_BYTES:
                    raise ValueError(f"response exceeds {MAX_BYTES} bytes")
                chunks.append(chunk)
            raw = b"".join(chunks)
            if final_url != url:
                raise ValueError(f"unexpected URL change: {final_url}")
            result.update(
                ok=status == 200,
                bytes=len(raw),
                sha256=hashlib.sha256(raw).hexdigest(),
            )
            return {**result, "_raw": raw}
    except urllib.error.HTTPError as exc:
        result.update(
            status=int(exc.code),
            final_url=str(exc.geturl()),
            content_type=exc.headers.get("Content-Type") if exc.headers else None,
            error=f"HTTP {exc.code} {exc.reason}",
        )
    except (
        urllib.error.URLError,
        TimeoutError,
        socket.timeout,
        ValueError,
        OSError,
    ) as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    return result


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    manifest = []
    for name, url in SOURCES.items():
        result = _fetch(url)
        raw = result.pop("_raw", None)
        if raw is not None:
            target = OUTPUT / f"{name}.html"
            target.write_bytes(raw)
            result["local_file"] = target.relative_to(ROOT).as_posix()
        manifest.append({"name": name, **result})
    manifest_path = OUTPUT / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "authorized_urls": SOURCES,
                "policy": {
                    "anonymous": True,
                    "cookies": False,
                    "redirects": False,
                    "non_authorized_hosts": False,
                },
                "sources": manifest,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "manifest": manifest_path.relative_to(ROOT).as_posix(),
                "sources": manifest,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
