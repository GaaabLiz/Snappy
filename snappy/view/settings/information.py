"""Application information settings tab."""

from qfluentwidgets import FluentIcon, PushSettingCard

from snappy.application.app import app
from snappy.application.i18n import tr
from snappy.view.settings.base import SettingsTabBase


class InformationSettingsTab(SettingsTabBase):
    route_key = "information"
    title_key = "Information"

    def __init__(self, settings):
        super().__init__(settings)
        self.build()

    def build(self) -> None:
        group = self.add_group(tr("Information"))
        self.card_info_app = PushSettingCard(
            text=tr("Information"),
            icon=FluentIcon.APPLICATION,
            title=tr("About {name}", name=app.name),
            content=app.version,
        )
        self.install_tooltip(
            self.card_info_app, tr("View information about the application version")
        )
        self.add_card(
            group, None, self.card_info_app, self.settings.signal_open_about_dialog_request
        )
