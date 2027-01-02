from PySide6.QtCore import Qt


def test_help_e2e(running_dashboard, qtbot):
    """Navigate to Help, search the shipped corpus, and open a real article."""
    dashboard = running_dashboard
    assert dashboard.help.model.index is None

    dashboard.view.switchTo(dashboard.help.view)
    qtbot.waitUntil(
        lambda: dashboard.view.stackedWidget.currentWidget() == dashboard.help.view, timeout=2000
    )

    help_view = dashboard.help.view
    qtbot.waitUntil(lambda: dashboard.help.model.current is not None, timeout=2000)
    language = dashboard.help.model.language
    help_view.search.setText("installa snapshot" if language == "it" else "install snapshot")
    qtbot.waitUntil(
        lambda: (
            help_view._search_mode
            and "snapshots.install" in help_view._search_matches
            and "snapshots.install" in help_view._article_items
        ),
        timeout=3000,
    )

    expected_id = "snapshots.install"
    result = help_view._article_items[expected_id]
    help_view.tree.scrollToItem(result)
    qtbot.waitUntil(
        lambda: (
            help_view.tree.visualItemRect(result).isValid()
            and help_view.tree.viewport()
            .rect()
            .contains(help_view.tree.visualItemRect(result).center())
        ),
        timeout=2000,
    )
    qtbot.mouseClick(
        help_view.tree.viewport(),
        Qt.MouseButton.LeftButton,
        pos=help_view.tree.visualItemRect(result).center(),
    )
    qtbot.waitUntil(lambda: dashboard.help.model.current.topic_id == expected_id, timeout=2000)
    assert "snapshot" in help_view.reader.toPlainText().casefold()
    assert help_view.reader.extraSelections()
