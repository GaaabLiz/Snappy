"""Backup settings tab and its categorized subsections."""

from typing import cast

from PySide6.QtWidgets import QFileDialog
from qfluentwidgets import FluentIcon, PushButton, PushSettingCard, SwitchSettingCard

from snappy.application.app import AppSettings, app, app_settings
from snappy.application.i18n import tr
from snappy.view.common.setting import ComboSettingCard
from snappy.view.settings.base import SettingsSectionBase, SettingsTabBase


class BackupsSettingsTab(SettingsTabBase):
    route_key = "backups"
    title_key = "Backups"
    card_backup_path: PushSettingCard
    card_archive_temp: PushSettingCard
    reset_archive_temp: PushButton

    class GeneralSection(SettingsSectionBase):
        title_key = "General"

        def build(self) -> None:
            tab = cast(BackupsSettingsTab, self.tab)
            setting_backup_path = AppSettings.backup_path
            self.card_backup_path = PushSettingCard(
                text=tr("Choose directory"),
                icon=FluentIcon.SAVE,
                title=tr("Backup path"),
                content=app_settings.get(setting_backup_path),
            )
            self.install_tooltip(
                self.card_backup_path,
                tr("Choose the directory where your backups will be saved"),
            )
            self.add_card(
                setting_backup_path,
                self.card_backup_path,
                self.tab.settings.signal_ask_backup_path,
            )

            setting_archive_temp = AppSettings.archive_temp_directory
            self.card_archive_temp = PushSettingCard(
                text=tr("Choose directory"),
                icon=FluentIcon.FOLDER,
                title=tr("Temporary archive directory"),
                content=app_settings.get(setting_archive_temp) or tr("Automatic location"),
            )
            tab.reset_archive_temp = PushButton(
                tr("Use automatic location"), self.card_archive_temp
            )
            self.card_archive_temp.hBoxLayout.insertWidget(
                self.card_archive_temp.hBoxLayout.count() - 1,
                tab.reset_archive_temp,
            )
            self.card_archive_temp.hBoxLayout.insertSpacing(
                self.card_archive_temp.hBoxLayout.count() - 1, 16
            )
            tab.reset_archive_temp.setEnabled(bool(app_settings.get(setting_archive_temp)))
            tab.reset_archive_temp.clicked.connect(
                lambda: app_settings.set(setting_archive_temp, "")
            )
            self.card_archive_temp.clicked.connect(tab._choose_archive_temp_directory)
            setting_archive_temp.valueChanged.connect(tab._show_archive_temp_directory)
            self.add_card(setting_archive_temp, self.card_archive_temp)

            setting_delete_to_trash = AppSettings.backup_delete_to_trash
            self.card_backup_delete_to_trash = SwitchSettingCard(
                icon=FluentIcon.DELETE,
                title=tr("Move deleted backups to Trash"),
                content=tr(
                    "Send deleted backup archives to the system Trash so they can be recovered. "
                    "Turn off to delete them permanently."
                ),
                configItem=setting_delete_to_trash,
            )
            self.install_tooltip(
                self.card_backup_delete_to_trash,
                tr(
                    "Use the system Trash for deleted backup archives; "
                    "turn off to permanently delete them."
                ),
            )
            self.add_card(setting_delete_to_trash, self.card_backup_delete_to_trash)

    class AutomaticBackupsSection(SettingsSectionBase):
        title_key = "Automatic backups"

        def build(self) -> None:
            setting_before_install = AppSettings.backup_before_install
            self.card_backup_before_install = SwitchSettingCard(
                icon=FluentIcon.SAVE,
                title=tr("Enable pre-installation backup"),
                content=tr(
                    "Back up the contents of existing local destination folders before "
                    "installing the snapshot"
                ),
                configItem=setting_before_install,
            )
            self.install_tooltip(
                self.card_backup_before_install,
                tr("Enable or disable automatic backup before installing a configuration"),
            )
            self.add_card(setting_before_install, self.card_backup_before_install)

            setting_before_edit = AppSettings.backup_before_edit
            self.card_backup_before_edit = SwitchSettingCard(
                icon=FluentIcon.SAVE,
                title=tr("Enable pre-edit backup"),
                content=tr(
                    "Back up the current snapshot version stored in the catalogue before "
                    "editing or updating it"
                ),
                configItem=setting_before_edit,
            )
            self.install_tooltip(
                self.card_backup_before_edit,
                tr("Enable or disable automatic backup before editing a configuration"),
            )
            self.add_card(setting_before_edit, self.card_backup_before_edit)

            setting_before_update = AppSettings.backup_before_update
            self.card_backup_before_update = SwitchSettingCard(
                icon=FluentIcon.SAVE,
                title=tr("Enable pre-update backup"),
                content=tr(
                    "Back up the stored snapshot and existing local folders before updating "
                    "with local files"
                ),
                configItem=setting_before_update,
            )
            self.install_tooltip(
                self.card_backup_before_update,
                tr(
                    "Create one backup of the current snapshot and one of its existing local "
                    "folders before updating it"
                ),
            )
            self.add_card(setting_before_update, self.card_backup_before_update)

            setting_before_delete = AppSettings.backup_before_delete
            self.card_backup_before_delete = SwitchSettingCard(
                icon=FluentIcon.SAVE,
                title=tr("Enable pre-deletion backup"),
                content=tr(
                    "Back up the current snapshot version stored in the catalogue before "
                    "deleting it"
                ),
                configItem=setting_before_delete,
            )
            self.install_tooltip(
                self.card_backup_before_delete,
                tr("Enable or disable automatic backup before deleting a configuration"),
            )
            self.add_card(setting_before_delete, self.card_backup_before_delete)

    class AdvancedSection(SettingsSectionBase):
        title_key = "Advanced"

        def build(self) -> None:
            self.card_archive_size = ComboSettingCard(
                AppSettings.max_archive_gib,
                FluentIcon.SAVE,
                tr("Maximum expanded archive size"),
                tr("Maximum total uncompressed size in a snapshot archive."),
                lambda value: f"{value} GiB",
            )
            self.add_card(None, self.card_archive_size)

            self.card_archive_entries = ComboSettingCard(
                AppSettings.max_archive_entries,
                FluentIcon.SAVE,
                tr("Maximum archive entries"),
                tr("Maximum number of files, folders and metadata entries in a snapshot archive."),
                lambda value: f"{value:,}",
            )
            self.add_card(None, self.card_archive_entries)

            self.card_backup_compression = ComboSettingCard(
                AppSettings.backup_compression_level,
                FluentIcon.SAVE,
                tr("Backup ZIP compression"),
                tr(
                    "Choose the tradeoff between backup speed and ZIP size. Already-compressed "
                    "images and videos may shrink very little."
                ),
                lambda value: tr(
                    {
                        1: "Faster (level 1)",
                        6: "Default (level 6)",
                        9: "More compact (level 9)",
                    }[value]
                ),
            )
            self.add_card(None, self.card_backup_compression)

    class DangerZoneSection(SettingsSectionBase):
        title_key = "Danger zone"

        def build(self) -> None:
            self.card_clear_backups = PushSettingCard(
                text=tr("Clear backups"),
                icon=FluentIcon.DELETE,
                title=tr("Clear Backups of {name}", name=app.name),
                content=tr(
                    "This operation will delete all backup files created by the application."
                ),
            )
            self.install_tooltip(
                self.card_clear_backups,
                tr("Permanently delete all application backups to free up space"),
            )
            self.add_card(
                None,
                self.card_clear_backups,
                self.tab.settings.signal_clear_backups_request,
            )

    def __init__(self, settings):
        super().__init__(settings)
        self.build()

    def build(self) -> None:
        self.general_section = self.GeneralSection(self)
        self.automatic_backups_section = self.AutomaticBackupsSection(self)
        self.advanced_section = self.AdvancedSection(self)
        self.danger_zone_section = self.DangerZoneSection(self)

    def _choose_archive_temp_directory(self) -> None:
        current = app_settings.get(AppSettings.archive_temp_directory)
        directory = QFileDialog.getExistingDirectory(
            self, tr("Select the temporary archive directory"), current
        )
        if directory:
            app_settings.set(AppSettings.archive_temp_directory, directory)

    def _show_archive_temp_directory(self, directory: str) -> None:
        self.card_archive_temp.setContent(directory or tr("Automatic location"))
        self.reset_archive_temp.setEnabled(bool(directory))

    def update_backup_path(self, path: str) -> None:
        self.card_backup_path.setContent(path)
