"""Tabbed settings page that owns the application's settings sections."""

from collections.abc import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QStackedWidget, QWidget
from qfluentwidgets import InfoBar, InfoBarPosition, SegmentedWidget

from snappy.application.i18n import tr
from snappy.core.catalogue.custom_fields import CustomField
from snappy.view.common.frame import SnappyQFrame
from snappy.view.settings.application import ApplicationSettingsTab
from snappy.view.settings.backups import BackupsSettingsTab
from snappy.view.settings.favorites import FavoritesSettingsTab
from snappy.view.settings.history import HistorySettingsTab
from snappy.view.settings.information import InformationSettingsTab
from snappy.view.settings.mcp import MCPSettingsTab
from snappy.view.settings.scripts import ScriptsSettingsTab
from snappy.view.settings.search import SearchSettingsTab
from snappy.view.settings.snapshots import SnapshotsSettingsTab


class WidgetSettings(SnappyQFrame):
    """Settings page with one focused tab for each settings section."""

    signal_open_dir_request = Signal()
    signal_close_and_clear_request = Signal()
    signal_open_about_dialog_request = Signal()
    signal_check_updates_request = Signal()
    signal_request_update = Signal()
    signal_ask_catalogue_path = Signal()
    signal_open_tags_dialog = Signal()
    signal_configure_custom_fields = Signal()
    signal_clear_backups_request = Signal()
    signal_clear_history_request = Signal()
    signal_clear_search_history_request = Signal()
    signal_clear_mcp_history_request = Signal()
    signal_ask_backup_path = Signal()
    signal_language_changed = Signal()
    signal_theme_changed = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(
            name=tr("Settings"),
            parent=parent,
            subtitle=tr("Configure the application preferences and default behaviors."),
        )
        self.save_custom_fields: Callable[[tuple[CustomField, ...]], None] | None = None
        self.mcp_controller = None
        self.install_label_title()

        self.tabs = SegmentedWidget(self)
        self.pages = QStackedWidget(self)
        self.master_layout.addSpacing(10)
        self.master_layout.addWidget(self.tabs)
        self.master_layout.addWidget(self.pages, 1)

        self.snapshots_tab = SnapshotsSettingsTab(self)
        self.backups_tab = BackupsSettingsTab(self)
        self.search_tab = SearchSettingsTab(self)
        self.scripts_tab = ScriptsSettingsTab(self)
        self.mcp_tab = MCPSettingsTab(self)
        self.history_tab = HistorySettingsTab(self)
        self.favorites_tab = FavoritesSettingsTab(self)
        self.application_tab = ApplicationSettingsTab(self)
        self.information_tab = InformationSettingsTab(self)
        self.settings_tabs = [
            self.application_tab,
            self.snapshots_tab,
            self.backups_tab,
            self.search_tab,
            self.scripts_tab,
            self.mcp_tab,
            self.history_tab,
            self.favorites_tab,
            self.information_tab,
        ]
        for tab in self.settings_tabs:
            tab.setObjectName(tab.route_key)
            self.pages.addWidget(tab)
            self.tabs.addItem(routeKey=tab.route_key, text=tab.tab_title)
            self._expose_cards(tab)

        self.tabs.currentItemChanged.connect(self._switch_tab)
        first_tab = self.settings_tabs[0]
        self.tabs.setCurrentItem(first_tab.route_key)
        self.pages.setCurrentWidget(first_tab)

    def _expose_cards(self, tab: QWidget) -> None:
        """Retain the existing top-level card access used by controllers and clients."""
        for name, card in vars(tab).items():
            if name.startswith("card_"):
                if isinstance(card, QWidget):
                    setattr(self, name, card)

    def _switch_tab(self, route_key: str) -> None:
        tab = self.findChild(QWidget, route_key)
        if tab is not None:
            self.pages.setCurrentWidget(tab)

    def update_catalogue_path(self, path: str) -> None:
        self.snapshots_tab.update_catalogue_path(path)

    def update_backup_path(self, path: str) -> None:
        self.backups_tab.update_backup_path(path)

    @staticmethod
    def _catalogue_content(path: str) -> str:
        return SnapshotsSettingsTab.catalogue_content(path)

    def show_update_notification(self, title: str, content: str, warning: bool):
        """Display status messages from the background release updater."""
        show_message = InfoBar.warning if warning else InfoBar.info
        show_message(
            title=title,
            content=content,
            orient=Qt.Orientation.Horizontal,
            isClosable=True,
            position=InfoBarPosition.TOP_RIGHT,
            duration=10000,
            parent=self,
        )
