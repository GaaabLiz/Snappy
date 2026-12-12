"""Application information settings tab."""

from qfluentwidgets import FluentIcon, PushSettingCard, SwitchSettingCard

from snappy.application.app import AppSettings, app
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

        self.card_auto_update = SwitchSettingCard(
            FluentIcon.SYNC,
            tr("Check for updates automatically"),
            tr("Check GitHub Releases daily and download available updates."),
            configItem=AppSettings.auto_check_updates,
        )
        self.add_card(group, AppSettings.auto_check_updates, self.card_auto_update)

        self.card_check_updates = PushSettingCard(
            text=tr("Check now"),
            icon=FluentIcon.SYNC,
            title=tr("Application updates"),
            content=tr("Download an available update and install it when Snappy closes."),
            parent=self,
        )
        self.card_check_updates.clicked.connect(self.settings.signal_check_updates_request.emit)
        self.add_card(group, None, self.card_check_updates)
