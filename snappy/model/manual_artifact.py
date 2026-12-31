"""Verify shipped manual resources and exercise their offline indexes."""

from __future__ import annotations

import hashlib
import json
import re
from importlib import resources
from pathlib import PurePosixPath
from typing import Any

import snappy.manuals
from snappy.model.manual import ManualRepository

_CHECKSUM = re.compile(r"^[0-9a-f]{64}$")
_LANGUAGES = ("en", "it")
_FIXED_FILES = (
    "README.md",
    "index.json",
    "search.en.sqlite",
    "search.it.sqlite",
    "titles.en.json",
    "titles.it.json",
)


def _resource(root, relative_path: str):
    node = root
    for part in PurePosixPath(relative_path).parts:
        node = node.joinpath(part)
    return node


def verify_manual_resource_hashes(root=None) -> int:
    """Verify the generated manifest and require every indexed article file."""
    root = root if root is not None else resources.files(snappy.manuals)
    index_resource = _resource(root, "index.json")
    index: dict[str, Any] = json.loads(index_resource.read_text(encoding="utf-8"))
    expected = set(_FIXED_FILES)
    for language in _LANGUAGES:
        for section in index.get("sections", ()):
            for article in section.get("articles", ()):
                path = article.get("path")
                if not isinstance(path, str):
                    raise ValueError(f"Manual index has an invalid path for {language}")
                relative = PurePosixPath(path)
                if relative.is_absolute() or any(
                    part in ("", ".", "..") for part in relative.parts
                ):
                    raise ValueError(f"Unsafe manual resource path: {path!r}")
                expected.add(f"{language}/{relative.as_posix()}")

    manifest = _resource(root, "SHA256SUMS")
    entries: dict[str, str] = {}
    for line_number, row in enumerate(manifest.read_text(encoding="utf-8").splitlines(), start=1):
        digest, separator, relative_path = row.partition("  ")
        path = PurePosixPath(relative_path)
        if (
            not separator
            or not _CHECKSUM.fullmatch(digest)
            or not relative_path
            or path.is_absolute()
            or any(part in ("", ".", "..") for part in path.parts)
        ):
            raise ValueError(f"Malformed manual checksum row {line_number}")
        normalized = path.as_posix()
        if normalized in entries:
            raise ValueError(f"Duplicate manual checksum path: {normalized}")
        entries[normalized] = digest

    if set(entries) != expected:
        missing = sorted(expected - set(entries))
        extra = sorted(set(entries) - expected)
        raise ValueError(f"Manual checksum manifest mismatch; missing={missing}, extra={extra}")

    for relative_path, expected_digest in entries.items():
        resource = _resource(root, relative_path)
        if not resource.is_file():
            raise FileNotFoundError(f"Manual artifact is missing: {relative_path}")
        actual_digest = hashlib.sha256(resource.read_bytes()).hexdigest()
        if actual_digest != expected_digest:
            raise ValueError(f"Manual checksum mismatch: {relative_path}")
    return len(entries)


def verify_manual_distribution(*, require_installed: bool = False) -> dict[str, Any]:
    """Check hashes, localized articles, and offline search in the installed package."""
    hash_count = verify_manual_resource_hashes()
    repository = ManualRepository()
    if require_installed and repository._development:
        raise RuntimeError(
            "Manual artifact smoke test resolved the source checkout, not an install"
        )

    article_counts: dict[str, int] = {}
    search_counts: dict[str, int] = {}
    for language in _LANGUAGES:
        index = repository.get_index(language)
        if not index.articles:
            raise ValueError(f"The packaged {language} manual has no articles")
        article_counts[language] = len(index.articles)
        for article in index.articles:
            resolved, markdown = repository.get_article(article.id, language)
            if resolved.id != article.id or not markdown.startswith("# "):
                raise ValueError(f"Could not read packaged article {language}/{article.id}")
        results = repository.search("snapshot", language, limit=20)
        if not results:
            raise ValueError(f"Offline search returned no {language} manual results")
        if len(results) > 20:
            raise ValueError(f"Offline search exceeded the result limit for {language}")
        search_counts[language] = len(results)

    return {
        "hash_files": hash_count,
        "articles": article_counts,
        "search_results": search_counts,
        "installed_package": not repository._development,
    }


__all__ = ["verify_manual_distribution", "verify_manual_resource_hashes"]
