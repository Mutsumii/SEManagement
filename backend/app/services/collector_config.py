"""Server-owned deployment configuration for the optional collector role."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from ..db.database import connect


class CollectorDeploymentError(ValueError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class DeploymentCollector:
    scope_id: str
    allowed_source_refs: tuple[str, ...]
    max_actions: int
    offline_files: dict[str, str]
    versions: dict[str, str]
    accessed_at: str


def load_collector_deployment() -> DeploymentCollector | None:
    """Return explicit server authority, otherwise collector stays disabled."""

    if os.getenv("RESEARCH_COLLECTION_ENABLED", "").strip().lower() not in {
        "1",
        "true",
        "yes",
        "on",
    }:
        return None
    path_text = os.getenv("RESEARCH_COLLECTION_CONFIG", "").strip()
    if not path_text:
        return None
    path = Path(path_text)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CollectorDeploymentError(
            "Collector deployment config is unavailable or invalid."
        ) from exc
    if not isinstance(payload, dict) or payload.get("enabled") is not True:
        return None
    scope_id = str(payload.get("scope_id") or "").strip()
    refs = payload.get("allowed_source_refs")
    if (
        not scope_id
        or not isinstance(refs, list)
        or not refs
        or any(not isinstance(item, str) or not item.strip() for item in refs)
    ):
        raise CollectorDeploymentError(
            "Collector config requires scope_id and explicit allowed_source_refs."
        )
    deduped = tuple(dict.fromkeys(item.strip() for item in refs))
    try:
        max_actions = int(payload.get("max_actions", 4))
    except (TypeError, ValueError) as exc:
        raise CollectorDeploymentError("max_actions must be an integer.") from exc
    if not (1 <= max_actions <= 8):
        raise CollectorDeploymentError("max_actions must be between 1 and 8.")
    offline = payload.get("offline_files") or {}
    versions = payload.get("versions") or {}
    if not isinstance(offline, dict) or not isinstance(versions, dict):
        raise CollectorDeploymentError("offline_files and versions must be objects.")
    return DeploymentCollector(
        scope_id=scope_id,
        allowed_source_refs=deduped,
        max_actions=max_actions,
        offline_files={
            str(key): str(value) for key, value in offline.items()
        },
        versions={str(key): str(value) for key, value in versions.items()},
        accessed_at=str(payload.get("accessed_at") or _now()),
    )


def _effective_sources(config: DeploymentCollector) -> tuple[AuthorizedSource, ...]:
    """Intersect deployment grants with actually registered, enabled sources."""

    from .material_collection import AuthorizedSource, MAX_OFFLINE_SOURCE_BYTES

    sources: list["AuthorizedSource"] = []
    with connect() as conn:
        for source_ref in config.allowed_source_refs:
            row = conn.execute(
                "SELECT * FROM data_source_watches WHERE watch_id=? AND enabled=1",
                (source_ref,),
            ).fetchone()
            if not row:
                continue
            raw_html: bytes | None = None
            fixture_path = config.offline_files.get(source_ref)
            if fixture_path:
                path = Path(fixture_path)
                if (
                    path.is_file()
                    and path.stat().st_size <= MAX_OFFLINE_SOURCE_BYTES
                ):
                    raw_html = path.read_bytes()
            sources.append(
                AuthorizedSource(
                    source_ref=source_ref,
                    title=str(row["name"]),
                    version=config.versions.get(
                        source_ref,
                        str(row["last_content_hash"] or "registered-v1"),
                    ),
                    raw_html=raw_html,
                    url=row["url"],
                    accessed_at=config.accessed_at,
                )
            )
    return tuple(sources)


def build_deployment_collector_factory() -> Callable[..., Any] | None:
    """Build the real per-request collector factory, or return None (closed)."""

    from .material_collection import CollectionScope, MaterialCollectorRuntime

    try:
        config = load_collector_deployment()
    except CollectorDeploymentError:
        return None
    if config is None:
        return None
    sources = _effective_sources(config)
    if not sources:
        return None

    def factory(
        *,
        task_id: str,
        model_client: Any,
        deadline_monotonic: float,
        registry: Any,
    ) -> MaterialCollectorRuntime:
        # A fresh scope object per research request; no request/session authority.
        scope = CollectionScope(
            scope_id=config.scope_id,
            sources=tuple(sources),
            max_actions=config.max_actions,
        )
        return MaterialCollectorRuntime(
            scope=scope,
            model_client=model_client,
            task_id=task_id,
            deadline_monotonic=deadline_monotonic,
            registry=registry,
        )

    return factory
