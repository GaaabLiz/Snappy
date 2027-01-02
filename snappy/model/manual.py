"""Lightweight access to generated, versioned user manual modules."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import TypedDict, cast
from urllib.parse import unquote, urlsplit

_WORD = re.compile(r"[^\W_]+", re.UNICODE)
_HEADING = re.compile(r"^#\s+(.+?)\s*#*\s*$", re.MULTILINE)


class _IndexArticle(TypedDict):
    id: str
    path: str


class _IndexSection(TypedDict):
    id: str
    title: dict[str, str]
    icon: str
    articles: list[_IndexArticle]


class _GeneratedIndex(TypedDict):
    version: int
    sections: list[_IndexSection]
    titles: dict[str, dict[str, str]]


@dataclass(frozen=True, slots=True)
class ManualArticle:
    id: str
    path: str
    title: str
    section_id: str
    section_title: str
    order: int


@dataclass(frozen=True, slots=True)
class ManualSection:
    id: str
    title: str
    icon: str
    articles: tuple[ManualArticle, ...]


@dataclass(frozen=True, slots=True)
class ManualIndex:
    language: str
    sections: tuple[ManualSection, ...]
    articles: tuple[ManualArticle, ...]

    def article(self, topic_id: str) -> ManualArticle | None:
        return next((article for article in self.articles if article.id == topic_id), None)


@dataclass(frozen=True, slots=True)
class ManualSearchResult:
    article: ManualArticle
    excerpt: str
    score: int
    matches: tuple[str, ...] = ()


class ManualRepository:
    """Import only the selected locale's generated module when it is needed."""

    def __init__(self) -> None:
        self._indexes: dict[str, ManualIndex] = {}
        self._articles: dict[str, dict[str, str]] = {}

    @staticmethod
    def _language(language: str) -> str:
        return language if language in ("it", "en") else "en"

    def get_index(self, language: str) -> ManualIndex:
        language = self._language(language)
        cached = self._indexes.get(language)
        if cached is not None:
            return cached
        from snappy.application.resources.manuals_index import INDEX

        index = cast(_GeneratedIndex, INDEX)
        sections: list[ManualSection] = []
        articles: list[ManualArticle] = []
        for section_data in index["sections"]:
            section_id = section_data["id"]
            section_title = section_data["title"][language]
            section_articles: list[ManualArticle] = []
            for entry in section_data["articles"]:
                topic_id = entry["id"]
                article = ManualArticle(
                    topic_id,
                    entry["path"],
                    index["titles"][topic_id][language],
                    section_id,
                    section_title,
                    len(articles),
                )
                articles.append(article)
                section_articles.append(article)
            sections.append(
                ManualSection(
                    section_id,
                    section_title,
                    section_data["icon"],
                    tuple(section_articles),
                )
            )
        result = ManualIndex(language, tuple(sections), tuple(articles))
        self._indexes[language] = result
        return result

    def _load_articles(self, language: str) -> dict[str, str]:
        if language not in self._articles:
            if language == "it":
                from snappy.application.resources.manuals_it import ARTICLES
            else:
                from snappy.application.resources.manuals_en import ARTICLES
            self._articles[language] = ARTICLES
        return self._articles[language]

    def get_article(self, topic_id: str, language: str) -> tuple[ManualArticle, str]:
        preferred = self._language(language)
        article = self.get_index(preferred).article(topic_id)
        if article is not None:
            source = self._load_articles(preferred).get(topic_id)
            if source is not None:
                return article, source
        if preferred != "en":
            article = self.get_index("en").article(topic_id)
            if article is not None:
                return article, self._load_articles("en")[topic_id]
        raise KeyError(f"Unknown manual topic: {topic_id}")

    def resolve_link(
        self, current_topic: str, target: str, language: str
    ) -> tuple[str, str] | None:
        parsed = urlsplit(target)
        if parsed.scheme or parsed.netloc:
            return None
        index = self.get_index(language)
        current = index.article(current_topic)
        if current is None:
            return None
        anchor = unquote(parsed.fragment)
        if not parsed.path:
            return current_topic, anchor
        from pathlib import PurePosixPath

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
        relative = PurePosixPath(*normalized).as_posix()
        found = next((item for item in index.articles if item.path == relative), None)
        return (found.id, anchor) if found else None

    def search(self, query: str, language: str, limit: int = 20) -> tuple[ManualSearchResult, ...]:
        terms = [_normalize(word) for word in _WORD.findall(query) if word]
        if not terms:
            return ()
        index = self.get_index(language)
        sources = self._load_articles(index.language)
        results: list[ManualSearchResult] = []
        for article in index.articles:
            source = sources[article.id]
            normalized = _normalize(source)
            if not all(term in normalized for term in terms):
                continue
            title_match = all(term in _normalize(article.title) for term in terms)
            headings = "\n".join(_HEADING.findall(source))
            heading_match = all(term in _normalize(headings) for term in terms)
            section_match = all(term in _normalize(article.section_title) for term in terms)
            score = 0 if title_match else 1 if heading_match else 2 if section_match else 3
            position = normalized.find(terms[0])
            start = max(0, position - 65)
            excerpt = " ".join(source[start : start + 180].split())
            if start:
                excerpt = "…" + excerpt
            matches = tuple(term for term in terms if term in normalized)
            results.append(ManualSearchResult(article, excerpt, score, matches))
        results.sort(key=lambda result: (result.score, result.article.order))
        return tuple(results[: max(1, limit)])


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value.casefold())
    return "".join(char for char in decomposed if not unicodedata.combining(char))
