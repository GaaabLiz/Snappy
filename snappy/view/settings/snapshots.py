"""Snapshot settings tab and its categorized subsections."""

from typing import cast

from pylizlib.qtfw.widgets.card import MasterListSettingCard
from PySide6.QtWidgets import QWidget
from qfluentwidgets import FluentIcon, PushButton, PushSettingCard, SwitchSettingCard

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.domain.custom_fields import CustomField
from snappy.view.common.setting import ComboSettingCard
from snappy.view.setting_custom import CustomFieldsTable
from snappy.view.settings.base import SettingsSectionBase, SettingsTabBase


class SnapshotsSettingsTab(SettingsTabBase):
    route_key = "snapshots"
    title_key = "Snapshots"
    card_general_catalogue: PushSettingCard

    class CatalogueSection(SettingsSectionBase):
        title_key = "Catalogue"

        def build(self) -> None:
            tab = cast(SnapshotsSettingsTab, self.tab)
            setting_catalogue = AppSettings.catalogue_path
            self.card_general_catalogue = PushSettingCard(
                text=tr("Choose directory"),
                icon=FluentIcon.BOOK_SHELF,
                title=tr("Catalogue path"),
                content=tab.catalogue_content(app_settings.get(setting_catalogue)),
            )
            self.install_tooltip(
                self.card_general_catalogue,
                tr("Select the main catalogue directory for configurations"),
            )
            self.add_card(
                setting_catalogue,
                self.card_general_catalogue,
                self.tab.settings.signal_ask_catalogue_path,
            )

    class TagsSection(SettingsSectionBase):
        title_key = "Tags"

        def build(self) -> None:
            setting_tags = AppSettings.config_tags
            self.card_fav_tags = MasterListSettingCard(
                config_item=setting_tags,
                item_type=MasterListSettingCard.Type.TEXT,
                card_title=tr("Snapshot tags"),
                card_icon=FluentIcon.TAG,
                main_btn=PushButton(tr("Add tag"), self.tab),
                card_content=tr("Add one or more tags to assign to snapshots"),
                parent=cast(QWidget, self.tab if setting_tags.enabled else None),
                dialog_title=tr("Add tag"),
                dialog_content=tr("Enter the tag name"),
                dialog_button_yes=tr("Add"),
                dialog_button_no=tr("Cancel"),
                dialog_error=tr("The tag cannot be empty or already existing"),
                deletion_title=tr("Confirm deletion"),
                deletion_content=tr("Are you sure you want to delete this tag?"),
            )
            self.install_tooltip(
                self.card_fav_tags, tr("Manage the tags available for your snapshots")
            )
            self.add_card(setting_tags, self.card_fav_tags)

    class CustomDataSection(SettingsSectionBase):
        title_key = "Custom data"

        def build(self) -> None:
            setting_custom_data = AppSettings.snap_custom_data
            self.card_snap_custom_data = CustomFieldsTable(
                app_settings.get(setting_custom_data),
                self._save_custom_fields,
                self.tab,
            )
            self.add_card(setting_custom_data, self.card_snap_custom_data)

        def _save_custom_fields(self, fields: tuple[CustomField, ...]) -> None:
            save = self.tab.settings.save_custom_fields
            if save is None:
                raise OSError(tr("Custom data save service is unavailable."))
            save(fields)

    class PermissionsSection(SettingsSectionBase):
        title_key = "Permissions"

        def build(self) -> None:
            setting_permissions = AppSettings.install_with_everyone_full_control
            self.card_install_with_everyone_full_control = SwitchSettingCard(
                icon=FluentIcon.SETTING,
                title=tr("Grant Everyone full control"),
                content=tr(
                    "On Windows, grant Everyone full control of installed folders "
                    "and their contents."
                ),
                configItem=setting_permissions,
            )
            self.add_card(setting_permissions, self.card_install_with_everyone_full_control)

    class CompatibilitySection(SettingsSectionBase):
        title_key = "Compatibility"

        def build(self) -> None:
            self.card_allow_legacy_snapshots = SwitchSettingCard(
                icon=FluentIcon.FOLDER,
                title=tr("Allow legacy snapshots"),
                content=tr(
                    "Allow installation of older snapshots that lack an integrity manifest."
                ),
                configItem=AppSettings.allow_legacy_snapshots,
            )
            self.add_card(AppSettings.allow_legacy_snapshots, self.card_allow_legacy_snapshots)

    class AdvancedSection(SettingsSectionBase):
        title_key = "Advanced"

        def build(self) -> None:
            setting_clear_folders = AppSettings.clear_snap_attached_folders_before_install
            self.card_clear_snap_attached_folders_before_install = SwitchSettingCard(
                icon=FluentIcon.BASKETBALL,
                title=tr("Clear attached folders before installation"),
                content=tr(
                    "Before installing a configuration, clear the local attached folders "
                    "(on this PC)"
                ),
                configItem=setting_clear_folders,
            )
            self.install_tooltip(
                self.card_clear_snap_attached_folders_before_install,
                tr(
                    "Automatically clean up local folders attached to a snapshot before "
                    "installing it"
                ),
            )
            self.add_card(
                setting_clear_folders,
                self.card_clear_snap_attached_folders_before_install,
            )

            self.card_copy_strategy = ComboSettingCard(
                AppSettings.copy_strategy,
                FluentIcon.COPY,
                tr("Copy strategy"),
                tr("Verified copies retry when the source changes during copying."),
                {"standard": tr("Standard"), "verified": tr("Verified")}.__getitem__,
            )
            self.add_card(None, self.card_copy_strategy)

            self.card_copy_metadata = ComboSettingCard(
                AppSettings.copy_metadata_mode,
                FluentIcon.COPY,
                tr("Metadata to preserve"),
                tr("Extended mode also preserves additional filesystem metadata where supported."),
                {"basic": tr("Basic"), "extended": tr("Extended")}.__getitem__,
            )
            self.add_card(None, self.card_copy_metadata)

            setting_verification = AppSettings.verify_backup_before_removal
            self.card_verify_backup_before_removal = SwitchSettingCard(
                icon=FluentIcon.SAVE,
                title=tr("Verify backup before deletion"),
                content=tr(
                    "Verify the backup and keep the original folders in hidden recovery folders "
                    "nearby."
                ),
                configItem=setting_verification,
            )
            self.add_card(setting_verification, self.card_verify_backup_before_removal)

    def __init__(self, settings):
        super().__init__(settings)
        self.build()

    def build(self) -> None:
        self.catalogue_section = self.CatalogueSection(self)
        self.tags_section = self.TagsSection(self)
        self.custom_data_section = self.CustomDataSection(self)
        self.permissions_section = self.PermissionsSection(self)
        self.compatibility_section = self.CompatibilitySection(self)
        self.advanced_section = self.AdvancedSection(self)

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
