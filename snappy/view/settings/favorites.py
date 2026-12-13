"""Favorites settings tab."""

import sys
from typing import cast

from pylizlib.qtfw.widgets.card import MasterListSettingCard
from PySide6.QtWidgets import QWidget
from qfluentwidgets import FluentIcon, PushButton

from snappy.application.app import AppSettings
from snappy.application.i18n import tr
from snappy.view.settings.base import SettingsSectionBase, SettingsTabBase


class FavoritesSettingsTab(SettingsTabBase):
    route_key = "favorites"
    title_key = "Favorites"

    class GeneralSection(SettingsSectionBase):
        title_key = "General"

        def build(self) -> None:
            setting_fav_dirs = AppSettings.starred_dirs
            self.card_fav_dirs = MasterListSettingCard(
                config_item=setting_fav_dirs,
                item_type=MasterListSettingCard.Type.FOLDER,
                card_title=tr("Starred folders"),
                card_icon=FluentIcon.FOLDER,
                main_btn=PushButton(tr("Add folder"), self.tab),
                card_content=tr("Add one or more starred folders"),
                parent=cast(QWidget, self.tab if setting_fav_dirs.enabled else None),
                dialog_title=tr("Select folder"),
            )
            self.install_tooltip(
                self.card_fav_dirs, tr("Manage your favorite folders for quick access")
            )
            self.add_card(setting_fav_dirs, self.card_fav_dirs)

            setting_fav_files = AppSettings.starred_files
            self.card_fav_files = MasterListSettingCard(
                config_item=setting_fav_files,
                item_type=MasterListSettingCard.Type.FILE,
                card_title=tr("Starred files"),
                card_icon=FluentIcon.DOCUMENT,
                main_btn=PushButton(tr("Add file"), self.tab),
                card_content=tr("Add one or more starred files"),
                parent=cast(QWidget, self.tab if setting_fav_files.enabled else None),
                dialog_title=tr("Select file"),
                dialog_file_filter=tr("All Files (*.*)"),
            )
            self.install_tooltip(
                self.card_fav_files, tr("Manage your favorite files for quick access")
            )
            self.add_card(setting_fav_files, self.card_fav_files)

            setting_fav_exes = AppSettings.starred_exes
            self.card_fav_exes = MasterListSettingCard(
                config_item=setting_fav_exes,
                item_type=MasterListSettingCard.Type.FILE,
                card_title=tr("Starred executables"),
                card_icon=FluentIcon.APPLICATION,
                main_btn=PushButton(tr("Choose an executable"), self.tab),
                card_content=tr("Add executable files to your favorites."),
                parent=cast(QWidget, self.tab if setting_fav_exes.enabled else None),
                dialog_title=tr("Select executable"),
                dialog_file_filter=(
                    tr("Executable Files (*.exe);;All Files (*.*)")
                    if sys.platform == "win32"
                    else tr("All Files (*)")
                ),
            )
            self.add_card(setting_fav_exes, self.card_fav_exes)

            setting_fav_services = AppSettings.starred_services
            self.card_fav_services = MasterListSettingCard(
                config_item=setting_fav_services,
                item_type=MasterListSettingCard.Type.TEXT,
                card_title=tr("Starred services"),
                card_icon=FluentIcon.SETTING,
                main_btn=PushButton(tr("Add service"), self.tab),
                card_content=tr(
                    "Save a Windows service name, a macOS launchd label, or a Linux "
                    "systemd unit as a favorite."
                ),
                parent=cast(QWidget, self.tab if setting_fav_services.enabled else None),
                dialog_title=tr("Enter a service name or identifier"),
                dialog_content=tr("Use the service identifier for this operating system."),
                dialog_button_yes=tr("Add"),
                dialog_button_no=tr("Cancel"),
                dialog_error=tr("The service name cannot be empty or already existing"),
                deletion_title=tr("Confirm deletion"),
                deletion_content=tr("Are you sure you want to delete this service?"),
            )
            self.add_card(setting_fav_services, self.card_fav_services)

    def __init__(self, settings):
        super().__init__(settings)
        self.build()

    def build(self) -> None:
        self.general_section = self.GeneralSection(self)
