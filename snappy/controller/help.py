"""Controller for the lazily initialized offline manual."""

from __future__ import annotations

from loguru import logger
from PySide6.QtCore import Qt, QTimer
from qfluentwidgets import InfoBar, InfoBarPosition

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.model.help import HelpLocation, HelpModel
from snappy.view.help import HelpView


class HelpController:
    """Coordinate manual data, in-page navigation, search, and reader lifecycle."""

    def __init__(self):
        self.model = HelpModel()
        self.view = HelpView()
        self._initialized = False
        self._pending_topic: str | None = None

        self.view.signal_activated.connect(self._ensure_initialized)
        self.view.signal_deactivated.connect(self._save_scroll)
        self.view.signal_topic_requested.connect(self.open_topic)
        self.view.signal_link_requested.connect(self._open_link)
        self.view.signal_search_requested.connect(self._search)
        self.view.signal_history_back_requested.connect(lambda: self._move_history(-1))
        self.view.signal_history_forward_requested.connect(lambda: self._move_history(1))
        self.view.signal_previous_requested.connect(lambda: self._move_article(-1))
        self.view.signal_next_requested.connect(lambda: self._move_article(1))

    def _ensure_initialized(self) -> None:
        """Read the selected language index only when Help is first shown."""
        if self._initialized:
            if self.model.current is not None and not self.view.has_article:
                self._render_location(self.model.current)
            return
        self.view.ensure_reader()
        language = app_settings.get(AppSettings.language)
        index = self.model.initialize(language)
        self.view.set_index(index)
        self._initialized = True

        saved_topic = app_settings.get(AppSettings.help_last_topic)
        requested = self._pending_topic or saved_topic
        if not requested or index.article(requested) is None:
            requested = index.articles[0].id if index.articles else ""
        saved_scroll = (
            app_settings.get(AppSettings.help_last_scroll)
            if requested == saved_topic and not self._pending_topic
            else 0
        )
        if requested:
            self._open(requested, scroll_value=saved_scroll)
        self._pending_topic = None

    def _save_scroll(self, scroll_value: int) -> None:
        self.model.save_scroll(scroll_value)
        if self.model.current is not None:
            self._save_location(self.model.current.topic_id, scroll_value)

    def open_topic(self, topic_id: str) -> None:
        """Open a stable manual topic id, initializing the reader if necessary."""
        if not self._initialized:
            self._pending_topic = topic_id
            self._ensure_initialized()
            return
        self._refresh_index()
        if self.model.index is None or self.model.index.article(topic_id) is None:
            logger.warning("Unknown manual topic requested: {}", topic_id)
            return
        self._open(topic_id)

    def _refresh_index(self) -> None:
        previous = self.model.index
        current = self.model.refresh_index()
        if current != previous:
            self.view.set_index(current)

    def _open(self, topic_id: str, *, anchor: str = "", scroll_value: int = 0) -> None:
        if self.model.current is not None:
            self.model.save_scroll(self.view.scroll_value())
        matches = self.view.matches_for_topic(topic_id)
        previous_index = self.model.index
        try:
            article, markdown = self.model.open(topic_id, anchor=anchor, scroll_value=scroll_value)
        except (KeyError, OSError, UnicodeError, ValueError) as error:
            logger.error("Could not open manual topic {}: {}", topic_id, error)
            self._show_error(tr("This manual topic is not available."))
            return
        if self.model.index != previous_index and self.model.index is not None:
            self.view.set_index(self.model.index)
        self.view.show_article(article, markdown, anchor=anchor, matches=matches)
        if scroll_value and not anchor:
            QTimer.singleShot(0, lambda: self.view.set_scroll_value(scroll_value))
        self._save_location(article.id, scroll_value if not anchor else 0)
        self._update_navigation()

    def _open_link(self, target: str) -> None:
        resolved = self.model.resolve_link(target)
        if resolved is None:
            logger.debug("Ignored unsupported or unsafe manual link: {}", target)
            return
        topic_id, anchor = resolved
        self._open(topic_id, anchor=anchor)

    def _search(self, query: str) -> None:
        if not self._initialized:
            self._ensure_initialized()
        if not query:
            if self.model.index is not None:
                self._refresh_index()
                self.view.set_index(self.model.index)
                if self.model.current is not None:
                    self.view.select_topic(self.model.current.topic_id)
            return
        previous_index = self.model.index
        try:
            results = self.model.search(query, limit=20)
        except (OSError, UnicodeError, ValueError) as error:
            logger.error("Manual search failed: {}", error)
            self._show_error(tr("The manual could not be searched."))
            return
        if self.model.index != previous_index and self.model.index is not None:
            self.view.set_index(self.model.index)
        self.view.set_search_results(query, results, tr("No results found."))

    def _move_history(self, offset: int) -> None:
        if self.model.current is not None:
            self.model.save_scroll(self.view.scroll_value())
        location = self.model.move(offset)
        if location is None:
            return
        self._render_location(location)

    def _render_location(self, location: HelpLocation) -> None:
        self._refresh_index()
        try:
            article, markdown = self.model.repository.get_article(
                location.topic_id, self.model.language
            )
        except (KeyError, OSError, UnicodeError, ValueError) as error:
            logger.error("Could not restore manual topic {}: {}", location.topic_id, error)
            self._show_error(tr("This manual topic is not available."))
            return
        self.view.show_article(article, markdown, anchor=location.anchor)
        if location.scroll_value and not location.anchor:
            QTimer.singleShot(0, lambda: self.view.set_scroll_value(location.scroll_value))
        self._save_location(article.id, location.scroll_value)
        self._update_navigation()

    def _move_article(self, offset: int) -> None:
        if self.model.index is None or self.model.current is None:
            return
        current = self.model.index.article(self.model.current.topic_id)
        if current is None:
            return
        target_order = current.order + offset
        if 0 <= target_order < len(self.model.index.articles):
            self._open(self.model.index.articles[target_order].id)

    def _update_navigation(self) -> None:
        if self.model.index is None or self.model.current is None:
            self.view.set_navigation_state(
                can_back=self.model.can_go_back,
                can_forward=self.model.can_go_forward,
                can_previous=False,
                can_next=False,
            )
            return
        current = self.model.index.article(self.model.current.topic_id)
        order = current.order if current is not None else -1
        self.view.set_navigation_state(
            can_back=self.model.can_go_back,
            can_forward=self.model.can_go_forward,
            can_previous=order > 0,
            can_next=0 <= order < len(self.model.index.articles) - 1,
        )

    @staticmethod
    def _save_location(topic_id: str, scroll_value: int) -> None:
        app_settings.set(AppSettings.help_last_topic, topic_id)
        app_settings.set(AppSettings.help_last_scroll, max(0, scroll_value))

    def _show_error(self, message: str) -> None:
        InfoBar.warning(
            title=tr("Help"),
            content=message,
            orient=Qt.Orientation.Horizontal,
            isClosable=True,
            position=InfoBarPosition.TOP_RIGHT,
            duration=5000,
            parent=self.view,
        )


__all__ = ["HelpController"]
