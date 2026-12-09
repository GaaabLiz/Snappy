"""Search settings tab and its categorized subsections."""

from typing import cast

from pylizlib.qtfw.widgets.card import MasterListSettingCard
from PySide6.QtWidgets import QWidget
from qfluentwidgets import FluentIcon, PushButton, PushSettingCard, SwitchSettingCard

from snappy.application.app import AppSettings
from snappy.application.i18n import tr
from snappy.view.common.setting import ComboSettingCard
from snappy.view.settings.base import SettingsSectionBase, SettingsTabBase


class SearchSettingsTab(SettingsTabBase):
    route_key = "search"
    title_key = "Search"

    class GeneralSection(SettingsSectionBase):
        title_key = "General"

        def build(self) -> None:
            setting_extensions = AppSettings.search_extensions
            self.card_search_extensions = MasterListSettingCard(
                config_item=setting_extensions,
                item_type=MasterListSettingCard.Type.TEXT,
                card_title=tr("Search file extensions"),
                card_icon=FluentIcon.DOCUMENT,
                main_btn=PushButton(tr("Add extension"), self.tab),
                card_content=tr("Manage the extensions available in catalogue search."),
                parent=cast(QWidget, self.tab if setting_extensions.enabled else None),
                dialog_title=tr("Add extension"),
                dialog_content=tr("Enter a file extension (for example .py)"),
                dialog_button_yes=tr("Add"),
                dialog_button_no=tr("Cancel"),
                dialog_error=tr("The extension cannot be empty or already existing"),
                deletion_title=tr("Confirm deletion"),
                deletion_content=tr("Are you sure you want to delete this extension?"),
            )
            self.add_card(setting_extensions, self.card_search_extensions)

            self.card_search_hide_empty_snapshots = SwitchSettingCard(
                FluentIcon.SEARCH,
                tr("Hide snapshots with no results"),
                tr("When opening saved search results, omit snapshots with zero matches."),
                configItem=AppSettings.search_hide_empty_snapshots,
            )
            self.add_card(
                AppSettings.search_hide_empty_snapshots,
                self.card_search_hide_empty_snapshots,
            )

            self.card_search_include_hidden = SwitchSettingCard(
                FluentIcon.SEARCH,
                tr("Include hidden items"),
                tr("Include hidden files and folders in catalogue searches."),
                configItem=AppSettings.search_include_hidden,
            )
            self.add_card(AppSettings.search_include_hidden, self.card_search_include_hidden)

    class AdvancedSection(SettingsSectionBase):
        title_key = "Advanced"

        def build(self) -> None:
            self.card_search_max_results = ComboSettingCard(
                AppSettings.search_max_results,
                FluentIcon.SEARCH,
                tr("Maximum results per snapshot"),
                tr("Maximum number of matches displayed for each snapshot."),
                lambda value: f"{value:,}",
            )
            self.add_card(None, self.card_search_max_results)

            self.card_search_regex_timeout = ComboSettingCard(
                AppSettings.search_regex_timeout,
                FluentIcon.SEARCH,
                tr("Regex timeout"),
                tr("Time allowed for each regular-expression match operation."),
                lambda value: f"{value:g} s",
            )
            self.add_card(None, self.card_search_regex_timeout)

            self.card_search_max_duration = ComboSettingCard(
                AppSettings.search_max_duration_seconds,
                FluentIcon.SEARCH,
                tr("Maximum search duration"),
                tr("Stop a search after this total duration and keep the results found so far."),
                SearchSettingsTab.format_search_duration,
            )
            self.add_card(None, self.card_search_max_duration)

    class DangerZoneSection(SettingsSectionBase):
        title_key = "Danger zone"

        def build(self) -> None:
            self.card_clear_search_history = PushSettingCard(
                text=tr("Clear history"),
                icon=FluentIcon.DELETE,
                title=tr("Clear search history"),
                content=tr(
                    "This permanently deletes all saved searches and their local result files."
                ),
            )
            self.install_tooltip(
                self.card_clear_search_history,
                tr("Permanently delete all saved searches and their result files."),
            )
            self.add_card(
                None,
                self.card_clear_search_history,
                self.tab.settings.signal_clear_search_history_request,
            )

    def __init__(self, settings):
        super().__init__(settings)
        self.build()

    def build(self) -> None:
        self.general_section = self.GeneralSection(self)
        self.advanced_section = self.AdvancedSection(self)
        self.danger_zone_section = self.DangerZoneSection(self)

    @staticmethod
    def format_search_duration(seconds: int) -> str:
        if seconds < 60:
            return f"{seconds} s"
        minutes, remaining_seconds = divmod(seconds, 60)
        if remaining_seconds:
            return f"{minutes} min {remaining_seconds} s"
        return f"{minutes} min"
