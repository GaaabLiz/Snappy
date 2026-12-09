"""Favorites settings tab."""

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

    def __init__(self, settings):
        super().__init__(settings)
        self.build()

    def build(self) -> None:
        self.general_section = self.GeneralSection(self)
