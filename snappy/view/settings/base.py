"""Shared foundation for the settings tabs."""

from abc import ABCMeta, abstractmethod
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QVBoxLayout, QWidget
from qfluentwidgets import ScrollArea, ToolTipFilter, ToolTipPosition

from snappy.application.i18n import tr
from snappy.view.util.setting import SettingGroupManager

if TYPE_CHECKING:
    from snappy.view.settings.page import WidgetSettings


class _SettingsTabMeta(ABCMeta, type(QWidget)):
    """Combine Python abstract-class checks with Qt's widget metaclass."""


class SettingsTabBase(QWidget, metaclass=_SettingsTabMeta):
    """Scrollable settings section with shared group and card helpers."""

    route_key: str
    title_key: str

    def __init__(self, settings: "WidgetSettings"):
        super().__init__(settings)
        self.settings = settings
        self.tab_title = tr(self.title_key)

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        self.scroll_area = ScrollArea(self)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.enableTransparentBackground()

        self.content = QWidget(self.scroll_area)
        self.content.setObjectName("settingsTabContent")
        self.content.setStyleSheet("#settingsTabContent { background: transparent; }")
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(16, 8, 16, 16)
        self.content_layout.setSpacing(10)
        self.content_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        self.scroll_area.setWidget(self.content)
        root_layout.addWidget(self.scroll_area)

    @abstractmethod
    def build(self) -> None:
        """Create this tab's setting groups and cards."""

    def add_group(self, title: str) -> SettingGroupManager:
        """Create and place a setting group in this tab."""
        group = SettingGroupManager(title, self)
        group.install_group_on(self.content_layout)
        return group

    @staticmethod
    def add_card(group, setting, card, signal=None):
        """Add a card through the shared settings visibility and signal rules."""
        group.add_widget(setting, card, signal)
        return card

    @staticmethod
    def install_tooltip(widget: QWidget, text: str) -> None:
        """Install the standard delayed tooltip used by settings cards."""
        widget.setToolTip(text)
        widget.installEventFilter(ToolTipFilter(widget, 2500, ToolTipPosition.TOP))
