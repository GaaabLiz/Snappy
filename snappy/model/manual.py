"""Read and search the versioned, offline user manual resources."""

from __future__ import annotations

import json
import re
import sqlite3
import tempfile
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from hashlib import sha256
from importlib import resources
from importlib.resources.abc import Traversable
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import unquote, urlsplit

import snappy.manuals

_LANGUAGES = ("it", "en")
_HEADING = re.compile(r"^#\s+(.+?)\s*#*\s*$", re.MULTILINE)
_WORD = re.compile(r"[^\W_]+", re.UNICODE)


@dataclass(frozen=True, slots=True)
class ManualArticle:
    """Lightweight metadata for one localized article."""

    id: str
    path: str
    title: str
    section_id: str
    section_title: str
    order: int


@dataclass(frozen=True, slots=True)
class ManualSection:
    """One localized section in the reading tree."""

    id: str
    title: str
    icon: str
    articles: tuple[ManualArticle, ...]


@dataclass(frozen=True, slots=True)
class ManualIndex:
    """Index metadata for one language."""

    language: str
    sections: tuple[ManualSection, ...]
    articles: tuple[ManualArticle, ...]

    def article(self, topic_id: str) -> ManualArticle | None:
        return next((article for article in self.articles if article.id == topic_id), None)


@dataclass(frozen=True, slots=True)
class ManualSearchResult:
    """A bounded search result with a short excerpt."""

    article: ManualArticle
    excerpt: str
    score: int
    matches: tuple[str, ...] = ()


class ManualRepository:
    """Resolve Markdown directly from the installed `snappy.manuals` package."""

    def __init__(self, root: Traversable | None = None) -> None:
        self._root = root if root is not None else resources.files(snappy.manuals)
        self._development = root is not None or _is_source_checkout(snappy.manuals.__file__)
        self._indexes: dict[str, ManualIndex] = {}
        self._index_fingerprints: dict[str, tuple[tuple[str, int, int] | None, ...]] = {}
        self._development_search_paths: dict[str, Path] = {}

    @staticmethod
    def _language(language: str) -> str:
        return language if language in _LANGUAGES else "en"

    @staticmethod
    def _safe_relative(path: str) -> PurePosixPath:
        candidate = PurePosixPath(path.replace("\\", "/"))
        if candidate.is_absolute() or any(part in ("", ".", "..") for part in candidate.parts):
            raise ValueError(f"Manual resource path is not relative: {path!r}")
        return candidate

    def _resource(self, language: str, relative_path: str):
        path = self._safe_relative(relative_path)
        node = self._root.joinpath(language)
        for part in path.parts:
            node = node.joinpath(part)
        return node

    def get_index(self, language: str) -> ManualIndex:
        """Load category metadata and article H1 titles for a single language."""
        language = self._language(language)
        cached = self._indexes.get(language)
        if cached is not None:
            fingerprint = self._fingerprint(language, (article.path for article in cached.articles))
            if fingerprint is not None and fingerprint == self._index_fingerprints.get(language):
                return cached

        data: dict[str, Any] = json.loads(
            self._root.joinpath("index.json").read_text(encoding="utf-8")
        )
        if data.get("version") != 1 or not isinstance(data.get("sections"), list):
            raise ValueError("Unsupported manual index format")

        sections: list[ManualSection] = []
        articles: list[ManualArticle] = []
        title_map = None if self._development else self._load_title_map(language)
        seen_ids: set[str] = set()
        seen_paths: set[str] = set()
        order = 0
        for section_data in data["sections"]:
            section_id = section_data["id"]
            section_title = section_data["title"][language]
            section_articles: list[ManualArticle] = []
            for entry in section_data["articles"]:
                topic_id = entry["id"]
                relative_path = entry["path"]
                if topic_id in seen_ids or relative_path in seen_paths:
                    raise ValueError(f"Duplicate manual article id or path: {topic_id}")
                seen_ids.add(topic_id)
                seen_paths.add(relative_path)
                title = title_map.get(topic_id) if title_map is not None else None
                if not title:
                    title = self._read_title(language, relative_path)
                article = ManualArticle(
                    topic_id,
                    relative_path,
                    title,
                    section_id,
                    section_title,
                    order,
                )
                order += 1
                section_articles.append(article)
                articles.append(article)
            sections.append(
                ManualSection(
                    section_id, section_title, section_data["icon"], tuple(section_articles)
                )
            )

        index = ManualIndex(language, tuple(sections), tuple(articles))
        fingerprint = self._fingerprint(language, (article.path for article in articles))
        if fingerprint is not None:
            self._indexes[language] = index
            self._index_fingerprints[language] = fingerprint
        return index

    def _load_title_map(self, language: str) -> dict[str, str] | None:
        """Use a build-generated title map in installed releases when available."""
        try:
            data = json.loads(
                self._root.joinpath(f"titles.{language}.json").read_text(encoding="utf-8")
            )
        except (OSError, UnicodeError, json.JSONDecodeError):
            return None
        titles = data.get("titles") if data.get("version") == 1 else None
        if data.get("language") != language or not isinstance(titles, dict):
            return None
        return {
            topic_id: title
            for topic_id, title in titles.items()
            if isinstance(topic_id, str) and isinstance(title, str) and title.strip()
        }

    def _read_title(self, language: str, relative_path: str) -> str:
        """Read only the H1 prefix while keeping development edits immediately visible."""
        try:
            resource = self._resource(language, relative_path)
            with resource.open("r", encoding="utf-8") as source_file:
                source_prefix = source_file.read(4096)
        except (OSError, UnicodeError):
            if language == "en":
                raise
            resource = self._resource("en", relative_path)
            with resource.open("r", encoding="utf-8") as source_file:
                source_prefix = source_file.read(4096)
        heading = _HEADING.search(source_prefix)
        if heading is None:
            raise ValueError(f"Manual article has no H1: {language}/{relative_path}")
        return heading.group(1).strip()

    def _fingerprint(
        self, language: str, article_paths: Iterable[str]
    ) -> tuple[tuple[str, int, int] | None, ...] | None:
        """Detect local Markdown edits without reading the whole corpus again."""
        paths = [self._root.joinpath("index.json")]
        if not self._development:
            paths.append(self._root.joinpath(f"titles.{language}.json"))
        paths.extend(self._resource(language, path) for path in article_paths)
        fingerprint: list[tuple[str, int, int] | None] = []
        for resource in paths:
            stat = getattr(resource, "stat", None)
            if not callable(stat):
                return None
            try:
                metadata = stat()
            except OSError:
                fingerprint.append(None)
            else:
                fingerprint.append(
                    (
                        str(resource),
                        getattr(metadata, "st_mtime_ns", int(metadata.st_mtime * 1_000_000_000)),
                        metadata.st_size,
                    )
                )
        return tuple(fingerprint)

    def get_article(self, topic_id: str, language: str) -> tuple[ManualArticle, str]:
        """Return an article and Markdown, falling back to English if needed."""
        preferred = self._language(language)
        preferred_index = self.get_index(preferred)
        article = preferred_index.article(topic_id)
        if article is not None:
            try:
                return article, self._resource(preferred, article.path).read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                if preferred == "en":
                    raise

        english_index = self.get_index("en")
        english_article = english_index.article(topic_id)
        if english_article is None:
            raise KeyError(f"Unknown manual topic: {topic_id}")
        return english_article, self._resource("en", english_article.path).read_text(
            encoding="utf-8"
        )

    def resolve_link(
        self, current_topic: str, target: str, language: str
    ) -> tuple[str, str] | None:
        """Resolve a safe relative Markdown link to `(topic id, anchor)`."""
        parsed = urlsplit(target)
        if parsed.scheme or parsed.netloc:
            return None
        index = self.get_index(language)
        current = index.article(current_topic)
        if current is None:
            return None
        anchor = unquote(parsed.fragment)
        if not parsed.path:
            return (current_topic, anchor)
        path = PurePosixPath(current.path).parent.joinpath(unquote(parsed.path))
        normalized: list[str] = []
        for part in path.parts:
            if part in ("", "."):
                continue
            if part == "..":
                if not normalized:
                    return None
                normalized.pop()
            else:
                normalized.append(part)
        target_path = PurePosixPath(*normalized).as_posix()
        if not target_path.endswith(".md"):
            return None
        resolved = next(
            (article for article in index.articles if article.path == target_path), None
        )
        return (resolved.id, anchor) if resolved else None

    def search(self, query: str, language: str, limit: int = 20) -> tuple[ManualSearchResult, ...]:
        """Use a compact disk index to load only articles that match every term."""
        terms = [_normalize(word) for word in _WORD.findall(query) if word]
        if not terms:
            return ()

        index = self.get_index(language)
        database = self._search_database(index)
        try:
            connection = sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)
            connection.execute("PRAGMA cache_size=-64")
            connection.execute("PRAGMA mmap_size=0")
            candidates = _matching_article_numbers(connection, terms)
        finally:
            if "connection" in locals():
                connection.close()

        results: list[ManualSearchResult] = []
        for article_number in candidates:
            article = index.articles[article_number]
            try:
                _resolved, source = self.get_article(article.id, index.language)
            except (OSError, UnicodeError, KeyError):
                continue
            normalized = _normalize(source)
            if not all(term in normalized for term in terms):
                continue
            title_match = all(term in _normalize(article.title) for term in terms)
            headings = "\n".join(_HEADING.findall(source))
            heading_match = all(term in _normalize(headings) for term in terms)
            section_match = all(term in _normalize(article.section_title) for term in terms)
            score = 0 if title_match else 1 if heading_match else 2 if section_match else 3
            excerpt = _make_excerpt(source, terms[0])
            matches = tuple(
                match
                for term in terms
                if (match := _find_original_match(source, term, normalized)) is not None
            )
            results.append(ManualSearchResult(article, excerpt, score, matches))
            del source, normalized

        results.sort(key=lambda result: (result.score, result.article.order))
        return tuple(results[: max(1, limit)])

    def _search_database(self, index: ManualIndex) -> Path:
        """Return a packaged index or rebuild a cached development index as needed."""
        if not self._development:
            resource = self._root.joinpath(f"search.{index.language}.sqlite")
            if not resource.is_file():
                raise FileNotFoundError(f"Missing manual search index: {resource}")
            return Path(str(resource))

        fingerprint = self._fingerprint(
            index.language, (article.path for article in index.articles)
        )
        source_fingerprint = sha256(repr(fingerprint).encode("utf-8")).hexdigest()
        database = self._development_search_paths.get(index.language)
        if database is None:
            root_key = sha256(str(self._root).encode("utf-8")).hexdigest()[:16]
            cache_directory = Path(tempfile.gettempdir()) / "snappy-manual-search" / root_key
            cache_directory.mkdir(parents=True, exist_ok=True)
            database = cache_directory / f"search.{index.language}.sqlite"
            self._development_search_paths[index.language] = database

        if _database_matches_source(database, source_fingerprint):
            return database

        temporary = database.with_suffix(".sqlite.tmp")
        temporary.unlink(missing_ok=True)
        _build_search_database(temporary, index, self._read_search_source)
        temporary.replace(database)
        return database

    def _read_search_source(self, language: str, article: ManualArticle) -> str:
        try:
            return self._resource(language, article.path).read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            if language == "en":
                raise
            return self._resource("en", article.path).read_text(encoding="utf-8")


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    return "".join(character for character in decomposed if not unicodedata.combining(character))


def _is_source_checkout(module_path: str) -> bool:
    """Keep source-tree runs live while installed packages use generated indexes."""
    path = Path(module_path).resolve()
    return any((parent / ".git").exists() for parent in path.parents)


def _make_excerpt(source: str, term: str, width: int = 180) -> str:
    normalized_term = _normalize(term)
    normalized_source = _normalize(source)
    position = normalized_source.find(normalized_term)
    if position < 0:
        excerpt = source[:width]
    else:
        source_position = _source_offset_for_normalized_position(source, position)
        start = max(0, source_position - width // 3)
        end = min(len(source), start + width)
        excerpt = source[start:end]
    excerpt = " ".join(excerpt.split())
    if len(excerpt) > width:
        excerpt = excerpt[: width - 1].rstrip() + "…"
    return excerpt


def _source_offset_for_normalized_position(source: str, target: int) -> int:
    """Map one normalized character offset back without allocating an offset table."""
    normalized_position = 0
    for source_position, character in enumerate(source):
        normalized_position += len(_normalize(character))
        if normalized_position > target:
            return source_position
    return max(0, len(source) - 1)


def _find_original_match(
    source: str, normalized_term: str, normalized_source: str | None = None
) -> str | None:
    """Return the source spelling of a normalized term for reader highlighting."""
    normalized_source = normalized_source or _normalize(source)
    position = normalized_source.find(normalized_term)
    if position < 0:
        return None
    start = _source_offset_for_normalized_position(source, position)
    end = _source_offset_for_normalized_position(source, position + len(normalized_term) - 1) + 1
    return source[start:end]


__all__ = [
    "ManualArticle",
    "ManualIndex",
    "ManualRepository",
    "ManualSearchResult",
    "ManualSection",
    "build_manual_search_indexes",
]


def build_manual_search_indexes(manuals_root: Path) -> list[Path]:
    """Build compact, language-specific SQLite term indexes from source Markdown."""
    repository = ManualRepository(manuals_root)
    outputs: list[Path] = []
    for language in _LANGUAGES:
        index = repository.get_index(language)
        fingerprint = repository._fingerprint(
            language, (article.path for article in index.articles)
        )
        source_fingerprint = sha256(repr(fingerprint).encode("utf-8")).hexdigest()
        output = manuals_root / f"search.{language}.sqlite"
        temporary = output.with_suffix(".sqlite.tmp")
        temporary.unlink(missing_ok=True)
        _build_search_database(temporary, index, repository._read_search_source, source_fingerprint)
        temporary.replace(output)
        outputs.append(output)
    return outputs


def _build_search_database(
    path: Path,
    index: ManualIndex,
    read_source,
    source_fingerprint: str = "",
) -> None:
    """Build a disk-backed inverted index with one compact bitset per term."""
    connection = sqlite3.connect(path)
    try:
        connection.executescript(
            """
            PRAGMA page_size=4096;
            PRAGMA journal_mode=OFF;
            PRAGMA synchronous=OFF;
            PRAGMA temp_store=FILE;
            PRAGMA cache_size=-64;
            PRAGMA mmap_size=0;
            CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID;
            CREATE TABLE terms(term TEXT PRIMARY KEY, posting BLOB NOT NULL) WITHOUT ROWID;
            CREATE TABLE postings(
                term TEXT NOT NULL,
                article_number INTEGER NOT NULL,
                PRIMARY KEY(term, article_number)
            ) WITHOUT ROWID;
            """
        )
        for article_number, article in enumerate(index.articles):
            try:
                source = read_source(index.language, article)
            except (OSError, UnicodeError):
                continue
            terms = sorted(
                set(
                    _WORD.findall(_normalize(f"{article.title}\n{article.section_title}\n{source}"))
                )
            )
            connection.executemany(
                "INSERT OR IGNORE INTO postings(term, article_number) VALUES (?, ?)",
                ((term, article_number) for term in terms),
            )
            del source, terms

        current_term: str | None = None
        posting = 0
        for term, article_number in connection.execute(
            "SELECT term, article_number FROM postings ORDER BY term, article_number"
        ):
            if term != current_term:
                if current_term is not None:
                    connection.execute(
                        "INSERT INTO terms(term, posting) VALUES (?, ?)",
                        (current_term, posting.to_bytes((len(index.articles) + 7) // 8, "little")),
                    )
                current_term = term
                posting = 0
            posting |= 1 << article_number
        if current_term is not None:
            connection.execute(
                "INSERT INTO terms(term, posting) VALUES (?, ?)",
                (current_term, posting.to_bytes((len(index.articles) + 7) // 8, "little")),
            )
        connection.execute("DROP TABLE postings")
        connection.execute(
            "INSERT INTO metadata(key, value) VALUES ('source_fingerprint', ?)",
            (source_fingerprint,),
        )
        connection.commit()
    finally:
        connection.close()


def _database_matches_source(database: Path, source_fingerprint: str) -> bool:
    if not database.is_file():
        return False
    try:
        connection = sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)
        try:
            row = connection.execute(
                "SELECT value FROM metadata WHERE key='source_fingerprint'"
            ).fetchone()
        finally:
            connection.close()
    except sqlite3.DatabaseError:
        return False
    return row is not None and row[0] == source_fingerprint


def _matching_article_numbers(connection: sqlite3.Connection, terms: list[str]) -> list[int]:
    match_bits: int | None = None
    for term in dict.fromkeys(terms):
        prefix_limit = f"{term}\U0010ffff"
        token_bits = 0
        for (posting,) in connection.execute(
            "SELECT posting FROM terms WHERE term >= ? AND term < ?", (term, prefix_limit)
        ):
            token_bits |= int.from_bytes(posting, "little")
        if not token_bits:
            return []
        match_bits = token_bits if match_bits is None else match_bits & token_bits
        if not match_bits:
            return []

    results: list[int] = []
    while match_bits:
        least_significant = match_bits & -match_bits
        results.append(least_significant.bit_length() - 1)
        match_bits ^= least_significant
    return results
