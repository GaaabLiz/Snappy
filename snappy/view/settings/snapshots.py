"""Snapshot catalogue settings tab."""

from typing import cast

from pylizlib.qtfw.widgets.card import MasterListSettingCard
from PySide6.QtWidgets import QWidget
from qfluentwidgets import FluentIcon, PushButton, PushSettingCard, SwitchSettingCard

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.view.common.setting import ComboSettingCard
from snappy.view.settings.base import SettingsTabBase


class SnapshotsSettingsTab(SettingsTabBase):
    route_key = "snapshots"
    title_key = "Snapshots"

    def __init__(self, settings):
        super().__init__(settings)
        self.build()

    def build(self) -> None:
        group = self.add_group(tr("Snapshots"))

        setting_catalogue = AppSettings.catalogue_path
        self.card_general_catalogue = PushSettingCard(
            text=tr("Choose directory"),
            icon=FluentIcon.BOOK_SHELF,
            title=tr("Catalogue path"),
            content=self.catalogue_content(app_settings.get(setting_catalogue)),
        )
        self.install_tooltip(
            self.card_general_catalogue,
            tr("Select the main catalogue directory for configurations"),
        )
        self.add_card(
            group,
            setting_catalogue,
            self.card_general_catalogue,
            self.settings.signal_ask_catalogue_path,
        )

        setting_tags = AppSettings.config_tags
        self.card_fav_tags = MasterListSettingCard(
            config_item=setting_tags,
            item_type=MasterListSettingCard.Type.TEXT,
            card_title=tr("Configuration tags"),
            card_icon=FluentIcon.TAG,
            main_btn=PushButton(tr("Add tag"), self),
            card_content=tr("Add one or more tags to assign to configurations"),
            parent=cast(QWidget, self if setting_tags.enabled else None),
            dialog_title=tr("Add tag"),
            dialog_content=tr("Enter the tag name"),
            dialog_button_yes=tr("Add"),
            dialog_button_no=tr("Cancel"),
            dialog_error=tr("The tag cannot be empty or already existing"),
            deletion_title=tr("Confirm deletion"),
            deletion_content=tr("Are you sure you want to delete this tag?"),
        )
        self.install_tooltip(
            self.card_fav_tags, tr("Manage the tags available for your configurations")
        )
        self.add_card(group, setting_tags, self.card_fav_tags)

        setting_custom_data = AppSettings.snap_custom_data
        self.card_snap_custom_data = PushSettingCard(
            tr("Configure"),
            FluentIcon.QUICK_NOTE,
            tr("Snapshots - Custom data"),
            tr("Define custom variables to be used within snapshots"),
            self,
        )
        self.install_tooltip(
            self.card_snap_custom_data,
            tr("Define custom variables to be used within snapshots"),
        )
        self.add_card(
            group,
            setting_custom_data,
            self.card_snap_custom_data,
            self.settings.signal_configure_custom_fields,
        )

        setting_clear_folders = AppSettings.clear_snap_attached_folders_before_install
        self.card_clear_snap_attached_folders_before_install = SwitchSettingCard(
            icon=FluentIcon.BASKETBALL,
            title=tr("Clear attached folders before installation"),
            content=tr(
                "Before installing a configuration, clear the local attached folders (on this PC)"
            ),
            configItem=setting_clear_folders,
        )
        self.install_tooltip(
            self.card_clear_snap_attached_folders_before_install,
            tr("Automatically clean up local folders attached to a snapshot before installing it"),
        )
        self.add_card(
            group, setting_clear_folders, self.card_clear_snap_attached_folders_before_install
        )

        setting_permissions = AppSettings.install_with_everyone_full_control
        self.card_install_with_everyone_full_control = SwitchSettingCard(
            icon=FluentIcon.SETTING,
            title=tr("Grant Everyone full control"),
            content=tr(
                "On Windows, grant Everyone full control of installed folders and their contents."
            ),
            configItem=setting_permissions,
        )
        self.add_card(group, setting_permissions, self.card_install_with_everyone_full_control)

        self.card_copy_strategy = ComboSettingCard(
            AppSettings.copy_strategy,
            FluentIcon.COPY,
            tr("Copy strategy"),
            tr("Verified copies retry when the source changes during copying."),
            {"standard": tr("Standard"), "verified": tr("Verified")}.__getitem__,
        )
        self.add_card(group, None, self.card_copy_strategy)

        self.card_copy_metadata = ComboSettingCard(
            AppSettings.copy_metadata_mode,
            FluentIcon.COPY,
            tr("Metadata to preserve"),
            tr("Extended mode also preserves additional filesystem metadata where supported."),
            {"basic": tr("Basic"), "extended": tr("Extended")}.__getitem__,
        )
        self.add_card(group, None, self.card_copy_metadata)

        self.card_allow_legacy_snapshots = SwitchSettingCard(
            icon=FluentIcon.FOLDER,
            title=tr("Allow legacy snapshots"),
            content=tr("Allow installation of older snapshots that lack an integrity manifest."),
            configItem=AppSettings.allow_legacy_snapshots,
        )
        self.add_card(group, AppSettings.allow_legacy_snapshots, self.card_allow_legacy_snapshots)

        setting_verification = AppSettings.verify_backup_before_removal
        self.card_verify_backup_before_removal = SwitchSettingCard(
            icon=FluentIcon.SAVE,
            title=tr("Verify backup before deletion"),
            content=tr(
                "Verify the backup and keep the original folders in hidden recovery folders nearby."
            ),
            configItem=setting_verification,
        )
        self.add_card(group, setting_verification, self.card_verify_backup_before_removal)

    def update_catalogue_path(self, path: str) -> None:
        self.card_general_catalogue.setContent(self.catalogue_content(path))

    @staticmethod
    def catalogue_content(path: str) -> str:
        if not app_settings.get(AppSettings.catalogue_remote_enabled):
            return tr("Local folder · {path}", path=path)
        filesystem = app_settings.get(AppSettings.catalogue_remote_filesystem) or tr(
            "Unknown filesystem"
        )
        source = app_settings.get(AppSettings.catalogue_remote_source) or tr("Unknown share")
        catalogue_id = app_settings.get(AppSettings.catalogue_remote_id) or tr("Unknown identity")
        return tr(
            "Remote share · {filesystem} · {source}\n{path}\nUUID {catalogue_id}",
            filesystem=filesystem,
            source=source,
            path=path,
            catalogue_id=catalogue_id,
        )
