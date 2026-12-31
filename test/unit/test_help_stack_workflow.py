from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, Qt, QUrl
from PySide6.QtGui import QPalette, QTextCursor
from PySide6.QtWidgets import QMainWindow, QStackedWidget
from qfluentwidgets import Theme, qconfig, setTheme

from snappy.application import i18n
from snappy.application.app import AppSettings
from snappy.controller import help as help_controller_module
from snappy.controller.help import HelpController
from snappy.view.home import HomeView


class _HelpSettings:
    def __init__(self, *, language: str, topic: str, scroll: int = 0):
        self.values = {
            AppSettings.language: language,
            AppSettings.help_last_topic: topic,
            AppSettings.help_last_scroll: scroll,
        }

    def get(self, key):
        return self.values.get(key, "")

    def set(self, key, value):
        self.values[key] = value


def _show_home_help_stack(qtbot, controller: HelpController):
    window = QMainWindow()
    stack = QStackedWidget(window)
    window.setCentralWidget(stack)
    home = HomeView()
    stack.addWidget(home)
    stack.addWidget(controller.view)
    stack.setCurrentWidget(home)
    window.setFixedSize(1100, 720)
    qtbot.addWidget(window)
    window.show()
    stack.setCurrentWidget(controller.view)
    qtbot.waitUntil(lambda: controller.model.current is not None, timeout=3000)
    return window, stack, home


def test_help_stack_search_keyboard_links_navigation_and_themes(qtbot, monkeypatch):
    settings = _HelpSettings(language="en", topic="settings.application")
    monkeypatch.setattr(help_controller_module, "app_settings", settings)
    monkeypatch.setattr(i18n, "_current_language", "en")
    controller = HelpController()
    window, stack, home = _show_home_help_stack(qtbot, controller)
    view = controller.view

    assert stack.currentWidget() is view
    assert stack.widget(0) is home
    assert len(window.findChildren(QStackedWidget)) == 1
    assert controller.model.current.topic_id == "settings.application"

    view.search.setText("install snapshot")
    qtbot.waitUntil(
        lambda: view._search_mode and "snapshots.install" in view._search_matches,
        timeout=4000,
    )
    result = view._article_items["snapshots.install"]
    assert "Install a snapshot" in result.text(0)
    view.tree.setCurrentItem(result)
    view.tree.viewport().setFocus()
    qtbot.keyClick(view.tree.viewport(), Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: controller.model.current.topic_id == "snapshots.install", timeout=2000)
    assert view.reader.extraSelections()

    view.search.clear()
    qtbot.waitUntil(lambda: not view._search_mode, timeout=2000)
    controller.open_topic("scripts.editor")
    link_cursor = view.reader.document().find("node reference")
    assert not link_cursor.isNull()
    assert link_cursor.charFormat().isAnchor()
    assert link_cursor.charFormat().anchorHref() == "node-reference.md"
    view.reader.anchorClicked.emit(QUrl(link_cursor.charFormat().anchorHref()))
    qtbot.waitUntil(lambda: controller.model.current.topic_id == "scripts.nodes", timeout=2000)

    view.back_button.click()
    qtbot.waitUntil(lambda: controller.model.current.topic_id == "scripts.editor", timeout=2000)
    view.forward_button.click()
    qtbot.waitUntil(lambda: controller.model.current.topic_id == "scripts.nodes", timeout=2000)
    index = controller.model.index
    current_order = index.article("scripts.nodes").order
    assert current_order > 0
    view.previous_button.click()
    qtbot.waitUntil(
        lambda: controller.model.current.topic_id == index.articles[current_order - 1].id,
        timeout=2000,
    )
    view.next_button.click()
    qtbot.waitUntil(lambda: controller.model.current.topic_id == "scripts.nodes", timeout=2000)

    previous_theme = qconfig.get(qconfig.themeMode)
    try:
        for theme in (Theme.LIGHT, Theme.DARK):
            setTheme(theme, save=False)
            qtbot.wait(1000)
            qtbot.waitUntil(
                lambda: (
                    ("#f3f3f3" if theme == Theme.DARK else "#202020")
                    in view.reader.document().defaultStyleSheet()
                ),
                timeout=1000,
            )
            palette = view.reader.palette()
            stylesheet = view.reader.document().defaultStyleSheet()
            assert palette.color(QPalette.ColorRole.Link).name() in stylesheet
            expected_text = "#f3f3f3" if theme == Theme.DARK else "#202020"
            assert expected_text in stylesheet
            image = view.reader.viewport().grab().toImage()
            window.grab().save(f"/private/tmp/snappy-help-{theme.name.lower()}.png")
            cursor = QTextCursor(view.reader.document())
            cursor.movePosition(QTextCursor.MoveOperation.Start)
            text_rect = view.reader.cursorRect(cursor).adjusted(0, -2, 260, 24)
            luminances = []
            for y in range(max(0, text_rect.top()), min(image.height(), text_rect.bottom())):
                for x in range(max(0, text_rect.left()), min(image.width(), text_rect.right())):
                    luminances.append(_pixel_luminance(image.pixelColor(x, y)))
            assert luminances
            if theme == Theme.DARK:
                assert max(luminances) > 180
            else:
                assert min(luminances) < 100

            section = view._section_items["scripts"]
            view.tree.scrollToItem(section)
            tree_image = view.tree.viewport().grab().toImage()
            row = view.tree.visualItemRect(section)
            tree_luminances = []
            for y in range(max(0, row.top()), min(tree_image.height(), row.bottom())):
                for x in range(max(0, row.left() + 28), min(tree_image.width(), row.left() + 220)):
                    tree_luminances.append(_pixel_luminance(tree_image.pixelColor(x, y)))
            assert tree_luminances
            if theme == Theme.DARK:
                assert max(tree_luminances) > 180
            else:
                assert min(tree_luminances) < 100
    finally:
        setTheme(previous_theme, save=False)
    window.close()


def _pixel_luminance(color):
    return (color.red() * 299 + color.green() * 587 + color.blue() * 114) // 1000


def test_help_navigation_arrow_expands_section_on_single_click(qtbot, monkeypatch):
    settings = _HelpSettings(language="en", topic="")
    monkeypatch.setattr(help_controller_module, "app_settings", settings)
    monkeypatch.setattr(i18n, "_current_language", "en")
    controller = HelpController()
    _window, _stack, _home = _show_home_help_stack(qtbot, controller)
    view = controller.view

    section = view._section_items["scripts"]
    assert not section.isExpanded()
    view.tree.scrollToItem(section)
    qtbot.wait(30)
    rect = view.tree.visualItemRect(section)
    # Fluent TreeWidget paints and hit-tests the disclosure glyph at this point.
    arrow_pos = QPoint(25, rect.center().y())
    qtbot.mouseClick(view.tree.viewport(), Qt.MouseButton.LeftButton, pos=arrow_pos)
    qtbot.waitUntil(lambda: section.isExpanded(), timeout=1000)
    assert view._article_sections["scripts.workspace"] == "scripts"
    rect = view.tree.visualItemRect(section)
    arrow_pos = QPoint(25, rect.center().y())
    qtbot.mouseClick(view.tree.viewport(), Qt.MouseButton.LeftButton, pos=arrow_pos)
    qtbot.waitUntil(lambda: not section.isExpanded(), timeout=1000)


@pytest.mark.parametrize(
    ("language", "heading"),
    (
        ("en", "Script node reference"),
        ("it", "Riferimento dei nodi degli script"),
    ),
)
def test_help_stack_restores_topic_scroll_and_language(qtbot, monkeypatch, language, heading):
    settings = _HelpSettings(language=language, topic="scripts.nodes", scroll=8)
    monkeypatch.setattr(help_controller_module, "app_settings", settings)
    monkeypatch.setattr(i18n, "_current_language", language)
    controller = HelpController()
    _window, stack, home = _show_home_help_stack(qtbot, controller)
    view = controller.view

    qtbot.waitUntil(lambda: view.has_article and view.scroll_value() == 8, timeout=3000)
    assert controller.model.language == language
    assert controller.model.current.topic_id == "scripts.nodes"
    assert view.reader.toPlainText().startswith(heading)

    stack.setCurrentWidget(home)
    qtbot.waitUntil(lambda: not view.has_article, timeout=2000)
    stack.setCurrentWidget(view)
    qtbot.waitUntil(lambda: view.has_article and view.scroll_value() == 8, timeout=3000)
    assert controller.model.current.topic_id == "scripts.nodes"
    assert settings.values[AppSettings.help_last_topic] == "scripts.nodes"
