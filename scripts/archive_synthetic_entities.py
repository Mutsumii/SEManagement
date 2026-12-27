#!/usr/bin/env python3
"""Archive synthetic demo/E2E entities while preserving their evidence history."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.services.maintenance import archive_entities, find_synthetic_entity_ids


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    entity_ids = find_synthetic_entity_ids()
    print(f"found={len(entity_ids)}")
    for entity_id in entity_ids:
        print(entity_id)
    if not args.apply:
        print("dry-run; pass --apply to archive these entities")
        return 0
    archived = archive_entities(
        entity_ids,
        actor="maintenance-script",
        note="Archive synthetic demo/E2E entities from the presentation database",
    )
    print(f"archived={len(archived)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
