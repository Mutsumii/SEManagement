"""Read-only host for the project-local research method cards.

The directory is intentionally small and static.  It provides a bounded
shortlist and explicit reads by ID; it is not a second retrieval store and it
never produces Evidence records.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from collections import Counter
from copy import deepcopy
from pathlib import Path
from typing import Any, Iterable


EXPECTED_METHOD_IDS = frozenset(
    {
        "reuse",
        "comparison",
        "cost",
        "review",
        "bound",
        "denominator",
        "tail",
        "lineage",
        "transfer",
        "goodput",
        "capacity",
        "load",
        "quality",
        "unitcost",
        "split",
        "frontier",
        "fleet",
        "dispatch",
        "ledger",
        "relay",
        "architecture",
        "deployment",
        "market",
        "impact",
        "causality",
        "synthesis",
        "scope",
        "pivot",
        "clarify",
        "revise",
        "applicability",
        "answer",
    }
)
MAX_CATALOG_BYTES = 32 * 1024
MAX_CARD_BYTES = 16 * 1024
MAX_PROMPT_METHODS = 3
MAX_PROMPT_METHOD_CHARS = 5000

_METHOD_ID_RE = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_TERM_RE = re.compile(r"[a-z0-9]+|[\u3400-\u9fff]+")


class ResearchMethodError(ValueError):
    """Raised when a method resource is unavailable, changed, or unsafe."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _grams(text: str) -> list[str]:
    normalized = unicodedata.normalize("NFKC", str(text or "")).casefold()
    grams: list[str] = []
    for word in _TERM_RE.findall(normalized):
        if word.isascii() or len(word) == 1:
            grams.append(word)
        else:
            grams.extend(word[index : index + 2] for index in range(len(word) - 1))
    return grams


def _safe_child(root: Path, path: Path) -> Path:
    if path.is_symlink():
        raise ResearchMethodError("METHOD_PATH_UNSAFE", "Method resource cannot be a symlink.")
    resolved_root = root.resolve()
    resolved = path.resolve()
    try:
        resolved.relative_to(resolved_root)
    except ValueError as exc:
        raise ResearchMethodError(
            "METHOD_PATH_UNSAFE", "Method resource escaped the approved directory."
        ) from exc
    return resolved


def _read_bounded(path: Path, *, root: Path, maximum: int) -> bytes:
    resolved = _safe_child(root, path)
    if not resolved.is_file():
        raise ResearchMethodError("METHOD_UNAVAILABLE", "Method resource does not exist.")
    size = resolved.stat().st_size
    if size <= 0 or size > maximum:
        raise ResearchMethodError(
            "METHOD_TOO_LARGE", "Method resource is empty or exceeds its size limit."
        )
    try:
        return resolved.read_bytes()
    except OSError as exc:
        raise ResearchMethodError(
            "METHOD_UNAVAILABLE", "Method resource could not be read."
        ) from exc


class ResearchMethodLibrary:
    """Verified index and card reader for the bundled method resources."""

    def __init__(self, root: Path | str | None = None) -> None:
        default_root = Path(__file__).resolve().parents[1] / "resources" / "research_methods"
        self.root = Path(root if root is not None else default_root).resolve()
        self.cards_root = _safe_child(self.root, self.root / "cards")
        raw = _read_bounded(
            self.root / "catalog.json",
            root=self.root,
            maximum=MAX_CATALOG_BYTES,
        )
        try:
            rows = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ResearchMethodError(
                "METHOD_CATALOG_INVALID", "Method catalog is not valid UTF-8 JSON."
            ) from exc
        if not isinstance(rows, list) or len(rows) != len(EXPECTED_METHOD_IDS):
            raise ResearchMethodError(
                "METHOD_CATALOG_INVALID",
                "Method catalog must contain exactly the approved method set.",
            )

        self._rows: dict[str, dict[str, str]] = {}
        for row in rows:
            required_fields = {
                "id",
                "kind",
                "description",
                "tags",
                "version",
                "sha256",
            }
            if (
                not isinstance(row, dict)
                or not required_fields.issubset(row)
                or set(row) - required_fields - {"origin"}
            ):
                raise ResearchMethodError(
                    "METHOD_CATALOG_INVALID", "Method catalog entry has invalid fields."
                )
            if any(not isinstance(value, str) for value in row.values()):
                raise ResearchMethodError(
                    "METHOD_CATALOG_INVALID", "Method catalog values must be strings."
                )
            method_id = row["id"]
            if (
                not _METHOD_ID_RE.fullmatch(method_id)
                or method_id in self._rows
                or row["kind"] not in {"method", "example"}
                or not row["description"].strip()
                or not row["tags"].strip()
                or not row["version"].strip()
                or not _SHA256_RE.fullmatch(row["sha256"])
            ):
                raise ResearchMethodError(
                    "METHOD_CATALOG_INVALID", "Method catalog entry failed validation."
                )
            self._rows[method_id] = dict(row)

        if set(self._rows) != EXPECTED_METHOD_IDS:
            raise ResearchMethodError(
                "METHOD_CATALOG_INVALID",
                "Method catalog does not match the approved v3.3 resource IDs.",
            )

        self._term_frequencies: dict[str, Counter[str]] = {}
        document_frequency: Counter[str] = Counter()
        for method_id, row in self._rows.items():
            terms = Counter(
                _grams(f"{method_id} {row['description']} {row['tags']}")
            )
            self._term_frequencies[method_id] = terms
            document_frequency.update(terms.keys())
        self._document_frequency = document_frequency
        lengths = [sum(terms.values()) for terms in self._term_frequencies.values()]
        self._average_length = (sum(lengths) / len(lengths)) if lengths else 1.0

    @staticmethod
    def _short(row: dict[str, str]) -> dict[str, str]:
        return {
            key: row[key]
            for key in ("id", "kind", "description", "version")
        }

    def shortlist(self, query: str, *, limit: int = 3) -> list[dict[str, str]]:
        """Return at most three relevant introductions, never card bodies."""

        if not isinstance(query, str) or not query.strip():
            return []
        bounded_limit = max(1, min(int(limit), MAX_PROMPT_METHODS))
        query_terms = sorted(set(_grams(query)))
        if not query_terms:
            return []
        scored: list[tuple[float, str]] = []
        document_count = len(self._rows)
        for method_id, frequencies in self._term_frequencies.items():
            normalizer = 1.2 * (
                0.25
                + 0.75 * sum(frequencies.values()) / max(self._average_length, 1.0)
            )
            score = 0.0
            for term in query_terms:
                frequency = frequencies.get(term, 0)
                if not frequency:
                    continue
                document_frequency = self._document_frequency[term]
                inverse_document_frequency = math.log(
                    1.0
                    + (document_count - document_frequency + 0.5)
                    / (document_frequency + 0.5)
                )
                score += (
                    inverse_document_frequency
                    * frequency
                    * 2.2
                    / (frequency + normalizer)
                )
            if score > 0:
                scored.append((-score, method_id))
        return [
            self._short(self._rows[method_id])
            for _, method_id in sorted(scored)[:bounded_limit]
        ]

    def read(self, method_id: str) -> dict[str, str]:
        """Read and checksum one approved card without exposing a filesystem path."""

        if not isinstance(method_id, str) or not _METHOD_ID_RE.fullmatch(method_id):
            raise ResearchMethodError("METHOD_INVALID_ID", "Method ID is invalid.")
        row = self._rows.get(method_id)
        if row is None:
            raise ResearchMethodError("METHOD_NOT_FOUND", "Method ID is not available.")
        raw = _read_bounded(
            self.cards_root / f"{method_id}.md",
            root=self.cards_root,
            maximum=MAX_CARD_BYTES,
        )
        digest = hashlib.sha256(raw).hexdigest()
        if digest != row["sha256"]:
            raise ResearchMethodError(
                "METHOD_INTEGRITY_ERROR", "Method card checksum does not match its catalog entry."
            )
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ResearchMethodError(
                "METHOD_INTEGRITY_ERROR", "Method card is not valid UTF-8."
            ) from exc
        return {**self._short(row), "sha256": row["sha256"], "text": text}


def bounded_selected_methods(
    methods: dict[str, dict[str, Any]],
    order: Iterable[str],
    *,
    max_count: int = MAX_PROMPT_METHODS,
    max_chars: int = MAX_PROMPT_METHOD_CHARS,
) -> list[dict[str, Any]]:
    """Return a small, recent, and character-bounded method context."""

    ordered_ids = [
        method_id
        for method_id in reversed(list(order))
        if method_id in methods
    ]
    selected: list[dict[str, Any]] = []
    used_chars = 0
    for method_id in ordered_ids:
        if len(selected) >= max_count:
            break
        record = methods[method_id]
        rendered_chars = len(str(record.get("text") or ""))
        if rendered_chars > max_chars and selected:
            break
        if used_chars + rendered_chars > max_chars:
            continue
        selected.append(
            {
                "id": record["id"],
                "kind": record["kind"],
                "description": record["description"],
                "version": record["version"],
                "sha256": record["sha256"],
                "text": record["text"],
            }
        )
        used_chars += rendered_chars
    selected.reverse()
    return deepcopy(selected)
