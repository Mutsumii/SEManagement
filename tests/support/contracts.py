"""Load contracts/ and validate instances with the same JSON Schema stack as scripts/validate_contracts.py."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
from jsonschema.exceptions import ValidationError
from referencing import Registry, Resource

from tests.support.paths import CONTRACTS

__all__ = [
    "ValidationError",
    "load_contract",
    "validator_for",
    "is_valid",
    "validation_error",
]


def load_contract(relative: str) -> dict:
    path = CONTRACTS / relative
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _registry() -> Registry:
    registry: Registry = Registry()
    for path in sorted(CONTRACTS.rglob("*.json")):
        if "examples" in path.parts:
            continue
        schema = json.loads(path.read_text(encoding="utf-8"))
        schema_id = schema.get("$id")
        if isinstance(schema_id, str) and schema_id:
            registry = registry.with_resource(schema_id, Resource.from_contents(schema))
    return registry


def validator_for(relative: str) -> Draft202012Validator:
    schema = load_contract(relative)
    return Draft202012Validator(
        schema,
        registry=_registry(),
        format_checker=FormatChecker(),
    )


def is_valid(instance: object, relative: str) -> bool:
    return validator_for(relative).is_valid(instance)


def validation_error(instance: object, relative: str) -> str | None:
    try:
        validator_for(relative).validate(instance)
    except ValidationError as exc:
        return exc.message
    return None
