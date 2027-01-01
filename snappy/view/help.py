"""Fluent, in-page reader for the offline user manual."""

from __future__ import annotations

import re

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QPalette, QTextCursor
from PySide6.QtWidgets import (
    QHBoxLayout,
    QSplitter,
    QTextBrowser,
    QTextEdit,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    FluentIcon,
    FluentStyleSheet,
    SearchLineEdit,
    SmoothScrollDelegate,
    TransparentToolButton,
    TreeWidget,
    qconfig,
)
from qfluentwidgets.common.style_sheet import updateDynamicStyle

from snappy.application.i18n import tr
from snappy.model.manual import ManualArticle, ManualIndex, ManualSearchResult
from snappy.view.common.frame import SnappyQFrame

_ADMONITION = re.compile(
    r"^>\s*\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*\n((?:>[^\n]*(?:\n|$))*)",
    re.MULTILINE | re.IGNORECASE,
)


class ManualNavigationTree(TreeWidget):
    """Keep the complete Fluent tree widget and its matching arrow hit target."""

    def __init__(self, parent=None):
        super().__init__(parent)

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            item = self.currentItem()
            if item is not None and item.flags() & Qt.ItemFlag.ItemIsSelectable:
                self.itemActivated.emit(item, self.currentColumn())
                event.accept()
                return
        super().keyPressEvent(event)


class HelpView(SnappyQFrame):
    """Keep the article reader, navigation tree, and search in one Fluent page."""

    signal_activated = Signal()
    signal_deactivated = Signal(int)
    signal_topic_requested = Signal(str)
    signal_link_requested = Signal(str)
    signal_search_requested = Signal(str)
    signal_history_back_requested = Signal()
    signal_history_forward_requested = Signal()
    signal_previous_requested = Signal()
    signal_next_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(
            name=tr("Help"),
            parent=parent,
            subtitle=tr("Offline user manual for Snappy."),
        )
        self._ui_initialized = False
        self._has_article = False
        self._index: ManualIndex | None = None
        self._article_items: dict[str, QTreeWidgetItem] = {}
        self._article_sections: dict[str, str] = {}
        self._section_items: dict[str, QTreeWidgetItem] = {}
        self._section_populated: set[str] = set()
        self._search_mode = False
        self._search_matches: dict[str, tuple[str, ...]] = {}

    def _setup_ui(self) -> None:
        self.install_label_title()

        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.splitter.setChildrenCollapsible(False)

        navigation = QWidget(self.splitter)
        self.navigation_panel = navigation
        navigation_layout = QVBoxLayout(navigation)
        navigation_layout.setContentsMargins(0, 0, 8, 0)
        navigation_layout.setSpacing(8)

        self.search = SearchLineEdit(navigation)
        self.search.setPlaceholderText(tr("Search the manual"))
        self.search.setClearButtonEnabled(True)
        self.search_timer = QTimer(self)
        self.search_timer.setSingleShot(True)
        self.search_timer.setInterval(250)
        self.search.textChanged.connect(self._queue_search)
        self.search_timer.timeout.connect(
            lambda: self.signal_search_requested.emit(self.search.text().strip())
        )

        self.tree = ManualNavigationTree(navigation)
        self.tree.setColumnCount(1)
        self.tree.setHeaderHidden(True)
        self.tree.setUniformRowHeights(False)
        self.tree.setWordWrap(True)
        self.tree.itemClicked.connect(self._on_item_clicked)
        self.tree.itemActivated.connect(self._on_item_clicked)
        self.tree.itemExpanded.connect(self._on_section_expanded)
        self.tree.itemCollapsed.connect(self._on_section_collapsed)
        navigation_layout.addWidget(self.search)
        navigation_layout.addWidget(self.tree, 1)

        reader_panel = QWidget(self.splitter)
        self.reader_panel = reader_panel
        reader_layout = QVBoxLayout(reader_panel)
        reader_layout.setContentsMargins(8, 0, 0, 0)
        reader_layout.setSpacing(8)

        self.breadcrumb = BodyLabel(tr("Choose a topic from the manual"), reader_panel)
        self.breadcrumb.setWordWrap(True)
        self.breadcrumb.setObjectName("manualBreadcrumb")

        toolbar = QHBoxLayout()
        toolbar.setContentsMargins(0, 0, 0, 0)
        toolbar.setSpacing(4)
        self.back_button = self._icon_button(FluentIcon.LEFT_ARROW, tr("Back"))
        self.forward_button = self._icon_button(FluentIcon.RIGHT_ARROW, tr("Forward"))
        self.previous_button = self._icon_button(FluentIcon.UP, tr("Previous article"))
        self.next_button = self._icon_button(FluentIcon.DOWN, tr("Next article"))
        self.back_button.clicked.connect(self.signal_history_back_requested.emit)
        self.forward_button.clicked.connect(self.signal_history_forward_requested.emit)
        self.previous_button.clicked.connect(self.signal_previous_requested.emit)
        self.next_button.clicked.connect(self.signal_next_requested.emit)
        toolbar.addWidget(self.back_button)
        toolbar.addWidget(self.forward_button)
        toolbar.addSpacing(10)
        toolbar.addWidget(self.breadcrumb, 1)
        toolbar.addWidget(self.previous_button)
        toolbar.addWidget(self.next_button)

        self.reader = QTextBrowser(reader_panel)
        self.reader.setOpenLinks(False)
        self.reader.setOpenExternalLinks(False)
        self.reader.setUndoRedoEnabled(False)
        self.reader.setObjectName("manualReader")
        self.reader.anchorClicked.connect(self._on_anchor_clicked)
        self.reader.setMinimumWidth(360)
        self.reader.setStyleSheet("QTextBrowser { border: none; background: transparent; }")
        self.reader_scroll_delegate = SmoothScrollDelegate(self.reader)
        self._apply_reader_palette()
        qconfig.themeChanged.connect(self._apply_theme)

        reader_layout.addLayout(toolbar)
        reader_layout.addWidget(self.reader, 1)
        self.splitter.addWidget(navigation)
        self.splitter.addWidget(reader_panel)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([280, 820])
        self.master_layout.setContentsMargins(16, 8, 16, 12)
        self.master_layout.setSpacing(10)
        self.master_layout.addWidget(self.splitter, 1)

    @staticmethod
    def _icon_button(icon, label: str, parent=None) -> TransparentToolButton:
        button = TransparentToolButton(icon, parent)
        button.setAccessibleName(label)
        button.setToolTip(label)
        return button

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.ensure_reader()
        self.signal_activated.emit()

    def hideEvent(self, event) -> None:
        if self._ui_initialized and self._has_article:
            self.signal_deactivated.emit(self.scroll_value())
            self.release_article()
        super().hideEvent(event)

    def ensure_reader(self) -> None:
        """Construct the tree and document widget only on the first Help visit."""
        if not self._ui_initialized:
            self._setup_ui()
            self._ui_initialized = True

    def _queue_search(self, text: str) -> None:
        self.search_timer.stop()
        if text.strip():
            self.search_timer.start()
        else:
            self.signal_search_requested.emit("")

    def _on_item_clicked(self, item: QTreeWidgetItem, _column: int = 0) -> None:
        topic_id = item.data(0, Qt.ItemDataRole.UserRole)
        if topic_id:
            self.signal_topic_requested.emit(str(topic_id))

    def _on_anchor_clicked(self, url: QUrl) -> None:
        self.signal_link_requested.emit(url.toString())

    def _apply_reader_palette(self, *_args) -> None:
        """Use explicit Fluent theme colors in the Markdown document."""
        from qfluentwidgets import isDarkTheme

        palette = self.reader.palette()
        dark = isDarkTheme()
        text = "#f3f3f3" if dark else "#202020"
        background = "#202020" if dark else "#f3f3f3"
        muted = "#b3b3b3" if dark else "#5c5c5c"
        link = palette.color(QPalette.ColorRole.Link).name()
        for role in (
            QPalette.ColorRole.Text,
            QPalette.ColorRole.WindowText,
            QPalette.ColorRole.ButtonText,
        ):
            palette.setColor(role, text)
        palette.setColor(QPalette.ColorRole.Base, background)
        palette.setColor(QPalette.ColorRole.Link, link)
        self.reader.setPalette(palette)
        self.reader.setStyleSheet(
            f"QTextBrowser {{ color: {text}; background-color: {background}; border: none; }}"
        )
        tree_palette = self.tree.palette()
        for role in (QPalette.ColorRole.Text, QPalette.ColorRole.WindowText):
            tree_palette.setColor(role, text)
        tree_palette.setColor(QPalette.ColorRole.Base, background)
        self.tree.setPalette(tree_palette)
        self.tree.viewport().setPalette(tree_palette)
        self.tree.viewport().setAutoFillBackground(True)
        for widget in (
            self,
            self.splitter,
            self.navigation_panel,
            self.reader_panel,
            self.search,
            self.breadcrumb,
        ):
            widget_palette = widget.palette()
            for role in (
                QPalette.ColorRole.WindowText,
                QPalette.ColorRole.Text,
                QPalette.ColorRole.ButtonText,
            ):
                widget_palette.setColor(role, text)
            widget_palette.setColor(QPalette.ColorRole.Window, background)
            widget_palette.setColor(QPalette.ColorRole.Base, background)
            widget.setPalette(widget_palette)
            if widget in (
                self,
                self.splitter,
                self.navigation_panel,
                self.reader_panel,
            ):
                widget.setAutoFillBackground(True)
        self.reader.document().setDefaultStyleSheet(
            "body { font-size: 15px; line-height: 1.5; color: "
            f"{text}; }} h1, h2, h3 {{ margin-top: 1.1em; }} "
            f"a {{ color: {link}; }} blockquote {{ color: {muted}; "
            "border-left: 3px solid "
            f"{link}; margin-left: 0.4em; padding-left: 0.8em; }} "
            "pre, code { font-family: monospace; } "
            "table { border-collapse: collapse; } "
            "td, th { border: 1px solid "
            f"{muted}; padding: 4px 8px; }}"
        )

    def _apply_theme(self, *_args) -> None:
        if not self._ui_initialized:
            return
        FluentStyleSheet.TREE_VIEW.apply(self.tree)
        updateDynamicStyle(self.tree)
        if self._index is not None:
            section_by_id = {section.id: section for section in self._index.sections}
            for section_id, item in self._section_items.items():
                icon_name = section_by_id[section_id].icon
                icon = getattr(FluentIcon, icon_name, FluentIcon.INFO)
                item.setIcon(0, icon.icon())
        self._apply_reader_palette()

    def set_index(self, index: ManualIndex) -> None:
        """Populate the navigation tree from the selected language's metadata."""
        self._index = index
        self._search_mode = False
        self._search_matches.clear()
        self._article_items.clear()
        self._article_sections.clear()
        self._section_items.clear()
        self._section_populated.clear()
        self.tree.clear()
        for section in index.sections:
            section_item = QTreeWidgetItem([section.title])
            section_item.setFlags(section_item.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            section_item.setData(0, Qt.ItemDataRole.UserRole + 1, section.id)
            section_item.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator)
            icon = getattr(FluentIcon, section.icon, FluentIcon.INFO)
            try:
                section_item.setIcon(0, icon.icon())
            except AttributeError:
                pass
            self.tree.addTopLevelItem(section_item)
            self._section_items[section.id] = section_item
            for article in section.articles:
                self._article_sections[article.id] = section.id
            section_item.setExpanded(section.id in ("getting-started",))

    def _on_section_expanded(self, item: QTreeWidgetItem) -> None:
        """Keep one populated category open so unused tree rows release their memory."""
        if self._search_mode or self._index is None:
            return
        section_id = item.data(0, Qt.ItemDataRole.UserRole + 1)
        if not section_id:
            return
        for other_id, other_item in self._section_items.items():
            if other_id != section_id and other_item.isExpanded():
                other_item.setExpanded(False)
        if section_id in self._section_populated:
            return
        section = next((entry for entry in self._index.sections if entry.id == section_id), None)
        if section is None:
            return
        for article in section.articles:
            child = QTreeWidgetItem([article.title])
            child.setData(0, Qt.ItemDataRole.UserRole, article.id)
            child.setToolTip(0, f"{section.title} · {article.title}")
            item.addChild(child)
            self._article_items[article.id] = child
        self._section_populated.add(section_id)

    def _on_section_collapsed(self, item: QTreeWidgetItem) -> None:
        if self._search_mode:
            return
        section_id = item.data(0, Qt.ItemDataRole.UserRole + 1)
        if section_id not in self._section_populated:
            return
        children = item.takeChildren()
        for child in children:
            self._article_items.pop(str(child.data(0, Qt.ItemDataRole.UserRole)), None)
        self._section_populated.discard(section_id)
        del children

    def set_search_results(
        self,
        query: str,
        results: tuple[ManualSearchResult, ...],
        no_results_text: str,
    ) -> None:
        """Show a bounded set of hits and their snippets in the same tree."""
        if not query:
            if self._index is not None:
                self.set_index(self._index)
            return
        self._search_mode = True
        self.tree.clear()
        self._article_items.clear()
        self._article_sections.clear()
        self._section_items.clear()
        self._section_populated.clear()
        self._search_matches = {result.article.id: result.matches for result in results}
        for result in results:
            item = QTreeWidgetItem(
                [f"{result.article.title}\n{result.article.section_title} · {result.excerpt}"]
            )
            item.setData(0, Qt.ItemDataRole.UserRole, result.article.id)
            item.setToolTip(
                0,
                f"{result.article.section_title}\n{result.excerpt}",
            )
            self.tree.addTopLevelItem(item)
            self._article_items[result.article.id] = item
        if not results:
            empty = QTreeWidgetItem([no_results_text])
            empty.setFlags(empty.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            self.tree.addTopLevelItem(empty)

    def select_topic(self, topic_id: str) -> None:
        section_id = self._article_sections.get(topic_id)
        section_item = self._section_items.get(section_id or "")
        if section_item is not None and not section_item.isExpanded():
            section_item.setExpanded(True)
        item = self._article_items.get(topic_id)
        if item is not None:
            self.tree.setCurrentItem(item)
            self.tree.scrollToItem(item)

    def matches_for_topic(self, topic_id: str) -> tuple[str, ...]:
        return self._search_matches.get(topic_id, ())

    def show_article(
        self,
        article: ManualArticle,
        markdown: str,
        *,
        anchor: str = "",
        matches: tuple[str, ...] = (),
    ) -> None:
        """Render only the active Markdown document and discard the previous one."""
        markdown = _format_admonitions(markdown)
        self.reader.document().setMarkdown(markdown)
        self._has_article = True
        self._apply_reader_palette()
        self._highlight_matches(matches)
        self.breadcrumb.setText(f"{article.section_title}  /  {article.title}")
        self.select_topic(article.id)
        if anchor:
            QTimer.singleShot(0, lambda: self.reader.scrollToAnchor(anchor))
        else:
            self.reader.verticalScrollBar().setValue(0)

    @property
    def has_article(self) -> bool:
        return self._has_article

    def release_article(self) -> None:
        """Drop the hidden article document while keeping the lightweight index."""
        if not self._has_article:
            return
        self.reader.document().clear()
        self.reader.setExtraSelections([])
        self.breadcrumb.setText(tr("Choose a topic from the manual"))
        self._has_article = False

    def _highlight_matches(self, matches: tuple[str, ...]) -> None:
        """Highlight found terms in the active document, with a bounded selection list."""
        selections: list[QTextEdit.ExtraSelection] = []
        document = self.reader.document()
        for match in matches:
            cursor = QTextCursor(document)
            for _ in range(20):
                cursor = document.find(match, cursor)
                if cursor.isNull():
                    break
                selection = QTextEdit.ExtraSelection()
                selection.cursor = cursor
                selection.format.setBackground(
                    self.reader.palette().color(QPalette.ColorRole.Highlight)
                )
                selection.format.setForeground(
                    self.reader.palette().color(QPalette.ColorRole.HighlightedText)
                )
                selections.append(selection)
                if len(selections) >= 80:
                    self.reader.setExtraSelections(selections)
                    return
        self.reader.setExtraSelections(selections)

    def set_navigation_state(
        self, *, can_back: bool, can_forward: bool, can_previous: bool, can_next: bool
    ) -> None:
        self.back_button.setEnabled(can_back)
        self.forward_button.setEnabled(can_forward)
        self.previous_button.setEnabled(can_previous)
        self.next_button.setEnabled(can_next)

    def scroll_value(self) -> int:
        return self.reader.verticalScrollBar().value()

    def set_scroll_value(self, value: int) -> None:
        self.reader.verticalScrollBar().setValue(max(0, value))


def _format_admonitions(markdown: str) -> str:
    labels = {
        "NOTE": tr("Note"),
        "TIP": tr("Tip"),
        "IMPORTANT": tr("Important"),
        "WARNING": tr("Warning"),
        "CAUTION": tr("Caution"),
    }

    def replace(match: re.Match[str]) -> str:
        kind = match.group(1).upper()
        body = match.group(2).rstrip()
        return f"> **{labels[kind]}**\n{body}"

    return _ADMONITION.sub(replace, markdown)


__all__ = ["HelpView"]
