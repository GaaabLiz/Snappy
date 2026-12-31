from PySide6.QtCore import Qt

from snappy.application.app import AppSettings
from snappy.controller import help as help_controller_module
from snappy.controller.help import HelpController


def test_help_is_lazy_and_open_topic_supports_history(qtbot, monkeypatch):
    class Settings:
        def __init__(self):
            self.values = {}

        def get(self, key):
            if key is AppSettings.language:
                return "en"
            return self.values.get(key, 0 if key is AppSettings.help_last_scroll else "")

        def set(self, key, value):
            self.values[key] = value

    settings = Settings()
    monkeypatch.setattr(help_controller_module, "app_settings", settings)

    controller = HelpController()
    qtbot.addWidget(controller.view)

    assert controller.model.index is None
    assert not controller.view._ui_initialized

    controller.open_topic("snapshots.install")

    assert controller.model.current.topic_id == "snapshots.install"
    assert "Install a snapshot" in controller.view.reader.toPlainText()
    assert controller.view.breadcrumb.text() == "Snapshots  /  Install a snapshot"
    assert controller.model.index is not None
    assert controller.view._ui_initialized

    controller.open_topic("mcp.configuration")
    assert controller.model.current.topic_id == "mcp.configuration"
    assert controller.model.can_go_back

    controller._move_history(-1)
    assert controller.model.current.topic_id == "snapshots.install"
    assert controller.view.reader.toPlainText().startswith("Install a snapshot")
    assert settings.values[AppSettings.help_last_topic] == "snapshots.install"

    controller.view.show()
    qtbot.waitUntil(lambda: controller.view.has_article, timeout=1000)
    controller.view.search.setText("install snapshot")
    qtbot.waitUntil(
        lambda: (
            controller.view._search_mode
            and "snapshots.install" in controller.view._search_matches
            and "snapshots.install" in controller.view._article_items
        ),
        timeout=2000,
    )
    result = controller.view._article_items["snapshots.install"]
    assert result.data(0, Qt.ItemDataRole.UserRole) == "snapshots.install"
    assert "Install a snapshot" in result.text(0)
    controller.view._on_item_clicked(result)
    assert controller.model.current.topic_id == "snapshots.install"
    assert controller.view.reader.extraSelections()

    controller.view.search.setText("zzzxxyynotfoundmanualterm")
    qtbot.waitUntil(
        lambda: (
            controller.view.tree.topLevelItemCount() == 1
            and controller.view.tree.topLevelItem(0).data(0, Qt.ItemDataRole.UserRole) is None
        ),
        timeout=2000,
    )
    assert "No results" in controller.view.tree.topLevelItem(0).text(0)
    controller.view.hide()
    assert not controller.view.has_article
    assert controller.model.current.topic_id == "snapshots.install"
    controller.view.show()
    qtbot.waitUntil(lambda: controller.view.has_article, timeout=1000)
