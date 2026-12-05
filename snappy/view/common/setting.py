"""Snappy's app-settings adapter for the reusable Fluent options card."""

from collections.abc import Callable

from pylizlib.qtfw.ui import OptionsComboSettingCard
from qfluentwidgets import FluentIcon, OptionsConfigItem

from snappy.application.app import app_settings


class ComboSettingCard(OptionsComboSettingCard):
    """Bind the shared options card to Snappy's application configuration."""

    def __init__(
        self,
        item: OptionsConfigItem,
        icon: FluentIcon,
        title: str,
        content: str,
        label: Callable[..., str] = str,
    ):
        super().__init__(app_settings, item, icon, title, content, format_option=label)

    def setValue(self, value: object) -> None:
        """Keep the former method name for existing Snappy call sites."""
        self.set_value(value)


__all__ = ["ComboSettingCard"]
