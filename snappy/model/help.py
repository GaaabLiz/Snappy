"""Small state model for the lazily loaded user manual."""

from __future__ import annotations

from dataclasses import dataclass

from snappy.model.manual import ManualArticle, ManualIndex, ManualRepository, ManualSearchResult


@dataclass(frozen=True, slots=True)
class HelpLocation:
    topic_id: str
    anchor: str = ""
    scroll_value: int = 0


class HelpModel:
    """Keep only the selected manual language, topic, and small navigation history."""

    def __init__(self, repository: ManualRepository | None = None):
        self.repository = repository or ManualRepository()
        self.language = "en"
        self.index: ManualIndex | None = None
        self.current: HelpLocation | None = None
        self._history: list[HelpLocation] = []
        self._history_cursor = -1

    def initialize(self, language: str) -> ManualIndex:
        """Load only the selected language's lightweight topic metadata."""
        self.language = language if language in ("it", "en") else "en"
        return self.refresh_index()

    def refresh_index(self) -> ManualIndex:
        """Refresh titles and topic metadata after local Markdown edits."""
        self.index = self.repository.get_index(self.language)
        return self.index

    def open(
        self, topic_id: str, *, anchor: str = "", scroll_value: int = 0
    ) -> tuple[ManualArticle, str]:
        """Open a topic and record a compact back/forward history entry."""
        self.refresh_index()
        if self.index is None or self.index.article(topic_id) is None:
            topic_id = self.index.articles[0].id if self.index and self.index.articles else ""
        if not topic_id:
            raise RuntimeError("The manual has no readable articles")

        location = HelpLocation(topic_id, anchor, max(0, scroll_value))
        if self.current != location:
            del self._history[self._history_cursor + 1 :]
            self._history.append(location)
            self._history_cursor = len(self._history) - 1
        self.current = location
        return self.repository.get_article(topic_id, self.language)

    def move(self, offset: int) -> HelpLocation | None:
        """Move through article history and return the new location."""
        target = self._history_cursor + offset
        if not 0 <= target < len(self._history):
            return None
        self._history_cursor = target
        self.current = self._history[target]
        return self.current

    def save_scroll(self, scroll_value: int) -> None:
        """Store the current scroll position without retaining any document data."""
        if self.current is None:
            return
        self.current = HelpLocation(
            self.current.topic_id, self.current.anchor, max(0, scroll_value)
        )
        if 0 <= self._history_cursor < len(self._history):
            self._history[self._history_cursor] = self.current

    @property
    def can_go_back(self) -> bool:
        return self._history_cursor > 0

    @property
    def can_go_forward(self) -> bool:
        return 0 <= self._history_cursor < len(self._history) - 1

    def search(self, query: str, *, limit: int = 20) -> tuple[ManualSearchResult, ...]:
        self.refresh_index()
        return self.repository.search(query, self.language, limit)

    def resolve_link(self, target: str) -> tuple[str, str] | None:
        if self.current is None:
            return None
        return self.repository.resolve_link(self.current.topic_id, target, self.language)


__all__ = ["HelpLocation", "HelpModel"]
