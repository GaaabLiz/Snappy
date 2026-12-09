"""Application action-history settings tab."""

from qfluentwidgets import FluentIcon, PushSettingCard

from snappy.application.i18n import tr
from snappy.view.settings.base import SettingsSectionBase, SettingsTabBase


class HistorySettingsTab(SettingsTabBase):
    route_key = "history"
    title_key = "History"

    class DangerZoneSection(SettingsSectionBase):
        title_key = "Danger zone"

        def build(self) -> None:
            self.card_clear_history = PushSettingCard(
                tr("Clear history"),
                FluentIcon.DELETE,
                tr("Clear action history"),
                tr("Delete all actions recorded in the application history."),
                self.tab,
            )
            self.install_tooltip(
                self.card_clear_history,
                tr("Permanently delete all recorded actions from the application history."),
            )
            self.add_card(
                None,
                self.card_clear_history,
                self.tab.settings.signal_clear_history_request,
            )

    def __init__(self, settings):
        super().__init__(settings)
        self.build()

    def build(self) -> None:
        self.danger_zone_section = self.DangerZoneSection(self)
