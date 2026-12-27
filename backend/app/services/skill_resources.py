"""Verified loaders for the resident research and acquisition Skill resources."""
from __future__ import annotations

import csv
import hashlib
import json
import re
import unicodedata
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Any


class SkillResourceError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _safe(root: Path, relative: str) -> Path:
    candidate = root / relative
    if candidate.is_symlink():
        raise SkillResourceError("SKILL_PATH_UNSAFE", "Skill resource cannot be a symlink.")
    resolved = candidate.resolve()
    try:
        resolved.relative_to(root.resolve())
    except ValueError as exc:
        raise SkillResourceError(
            "SKILL_PATH_UNSAFE", "Skill resource escaped its install directory."
        ) from exc
    return resolved


def _load_manifest(root: Path) -> dict[str, Any]:
    path = _safe(root, "manifest.json")
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SkillResourceError("SKILL_UNAVAILABLE", "Skill manifest unavailable.") from exc
    if (
        not isinstance(manifest, dict)
        or not isinstance(manifest.get("name"), str)
        or not isinstance(manifest.get("version"), str)
        or not isinstance(manifest.get("files"), dict)
        or not manifest["files"]
    ):
        raise SkillResourceError("SKILL_INVALID", "Skill manifest shape is invalid.")
    for relative, expected in manifest["files"].items():
        if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected):
            raise SkillResourceError("SKILL_INVALID", "Skill file digest is invalid.")
        file_path = _safe(root, str(relative))
        try:
            actual = hashlib.sha256(file_path.read_bytes()).hexdigest()
        except OSError as exc:
            raise SkillResourceError(
                "SKILL_UNAVAILABLE", f"Skill file unavailable: {relative}"
            ) from exc
        if actual != expected:
            raise SkillResourceError(
                "SKILL_INTEGRITY_ERROR", f"Skill file changed: {relative}"
            )
    return manifest


def _strip_frontmatter(text: str) -> str:
    if text.startswith("---"):
        match = re.match(r"^---\s*\n.*?\n---\s*\n", text, flags=re.DOTALL)
        if match:
            return text[match.end() :].strip()
    return text.strip()


def _grams(text: str) -> set[str]:
    normalized = unicodedata.normalize("NFKC", text).casefold()
    result: set[str] = set()
    for token in re.findall(r"[a-z0-9_]+|[\u3400-\u9fff]+", normalized):
        if token.isascii() or len(token) == 1:
            result.add(token)
        else:
            result.update(token[index : index + 2] for index in range(len(token) - 1))
    return result


class ResearchSkillLibrary:
    def __init__(self, root: Path | str | None = None) -> None:
        self.root = Path(
            root
            if root is not None
            else Path(__file__).resolve().parents[1]
            / "resources"
            / "research_skill"
            / "v3.3"
        ).resolve()
        self.manifest = _load_manifest(self.root)
        if (
            self.manifest["name"] != "g02-research"
            or self.manifest["version"] != "3.3"
        ):
            raise SkillResourceError("SKILL_INVALID", "Unexpected research Skill version.")
        self._core = self._read("SKILL.md")

    def _read(self, relative: str) -> str:
        path = _safe(self.root, relative)
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            raise SkillResourceError("SKILL_UNAVAILABLE", "Skill file unavailable.") from exc
        if not text.strip() or len(text) > 16 * 1024:
            raise SkillResourceError("SKILL_INVALID", "Skill file is empty or too large.")
        return text

    def core_prompt(self) -> str:
        return _strip_frontmatter(self._core)


class AcquisitionSkillLibrary:
    def __init__(self, root: Path | str | None = None) -> None:
        self.root = Path(
            root
            if root is not None
            else Path(__file__).resolve().parents[1]
            / "resources"
            / "acquisition_skill"
            / "v3.2"
        ).resolve()
        self.manifest = _load_manifest(self.root)
        if (
            self.manifest["name"] != "g02-acquire"
            or self.manifest["version"] != "3.2"
        ):
            raise SkillResourceError("SKILL_INVALID", "Unexpected acquisition Skill version.")
        self._core = self._read("SKILL.md")
        index_text = self._read("index.tsv")
        reader = csv.DictReader(index_text.splitlines(), delimiter="\t")
        if reader.fieldnames != ["id", "file", "use"]:
            raise SkillResourceError("SKILL_INVALID", "Acquisition index columns are invalid.")
        self.references: dict[str, dict[str, str]] = {}
        for row in reader:
            if None in row or any(not str(value or "").strip() for value in row.values()):
                raise SkillResourceError("SKILL_INVALID", "Acquisition index row is invalid.")
            reference_id = str(row["id"])
            relative = str(row["file"])
            if reference_id in self.references or not relative.startswith("references/"):
                raise SkillResourceError(
                    "SKILL_INVALID", "Acquisition reference id/path is invalid."
                )
            self._read(relative)
            self.references[reference_id] = {
                "id": reference_id,
                "file": relative,
                "use": str(row["use"]),
            }
        if set(self.references) != {
            "seek",
            "authority",
            "read",
            "extract",
            "verify",
            "refresh",
        }:
            raise SkillResourceError(
                "SKILL_INVALID", "Acquisition reference index is incomplete."
            )

    def _read(self, relative: str) -> str:
        path = _safe(self.root, relative)
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            raise SkillResourceError("SKILL_UNAVAILABLE", "Skill file unavailable.") from exc
        if not text.strip() or len(text) > 24 * 1024:
            raise SkillResourceError("SKILL_INVALID", "Skill file is empty or too large.")
        return text

    def core_prompt(self) -> str:
        return _strip_frontmatter(self._core)

    def relevant_excerpts(
        self,
        need: str,
        observations: list[dict[str, Any]] | None = None,
        *,
        limit: int = 2,
        max_chars: int = 1800,
    ) -> list[dict[str, str]]:
        """Provide bounded, optional reference excerpts without extra model calls."""

        context = " ".join(
            [
                str(need or ""),
                *[
                    json.dumps(item, ensure_ascii=False)
                    for item in (observations or [])[-4:]
                ],
            ]
        )
        query = _grams(context)
        if not query:
            return []
        scored: list[tuple[int, str]] = []
        for reference_id, row in self.references.items():
            original = self._read(row["file"])
            haystack = _grams(f"{row['use']} {original}")
            overlap = len(query & haystack)
            if overlap:
                scored.append((overlap, reference_id))
        selected: list[dict[str, str]] = []
        used = 0
        for _, reference_id in sorted(scored, key=lambda item: (-item[0], item[1]))[
            : max(1, min(int(limit), 2))
        ]:
            row = self.references[reference_id]
            text = _strip_frontmatter(self._read(row["file"]))
            excerpt = text[: max(200, min(1200, max_chars - used))]
            if used + len(excerpt) > max_chars:
                continue
            selected.append(
                {
                    "id": reference_id,
                    "use": row["use"],
                    "text": excerpt,
                }
            )
            used += len(excerpt)
        return selected


@lru_cache(maxsize=1)
def get_research_skill_library() -> ResearchSkillLibrary:
    return ResearchSkillLibrary()


@lru_cache(maxsize=1)
def get_acquisition_skill_library() -> AcquisitionSkillLibrary:
    return AcquisitionSkillLibrary()
