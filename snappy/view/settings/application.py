"""General application settings tab and its logical subsections."""

from qfluentwidgets import (
    FluentIcon,
    OptionsSettingCard,
    PushSettingCard,
    SwitchSettingCard,
)

from snappy.application.app import AppSettings, app
from snappy.application.i18n import tr
from snappy.view.common.setting import ComboSettingCard
from snappy.view.settings.base import SettingsSectionBase, SettingsTabBase


class ApplicationSettingsTab(SettingsTabBase):
    route_key = "application"
    title_key = "Application"

    class GeneralSection(SettingsSectionBase):
        title_key = "General"

        def build(self) -> None:
            self.card_working_folder = PushSettingCard(
                text=tr("Open Folder"),
                icon=FluentIcon.FOLDER,
                title=tr("Working folder of {name}", name=app.name),
                content=app.path.__str__(),
            )
            self.install_tooltip(
                self.card_working_folder,
                tr("Open the current working folder of the application"),
            )
            self.add_card(
                None,
                self.card_working_folder,
                self.tab.settings.signal_open_dir_request,
            )

            self.card_start_with_system = SwitchSettingCard(
                FluentIcon.APPLICATION,
                tr("Launch Snappy at system startup"),
                tr(
                    "Start automatically when you sign in. On Windows, this entry appears in "
                    "Task Manager under Startup apps."
                ),
                configItem=AppSettings.start_with_system,
            )
            self.add_card(AppSettings.start_with_system, self.card_start_with_system)

    class InterfaceSection(SettingsSectionBase):
        title_key = "Interface"

        def build(self) -> None:
            startup_screen_labels = {
                "home": tr("Home"),
                "catalogue": tr("Catalogue"),
                "search": tr("Search"),
                "history": tr("History"),
                "backup": tr("Backups"),
                "scripts": tr("Scripts"),
                "mcp": tr("MCP"),
                "help": tr("Help"),
                "settings": tr("Settings"),
            }
            self.card_startup_screen = ComboSettingCard(
                AppSettings.startup_screen,
                FluentIcon.HOME,
                tr("Startup screen"),
                tr("Choose which dashboard page to open when Snappy starts."),
                startup_screen_labels.__getitem__,
            )
            self.add_card(None, self.card_startup_screen)

            self.card_theme = OptionsSettingCard(
                AppSettings.themeMode,
                icon=FluentIcon.BRUSH,
                title=tr("Application theme"),
                content=tr("Select the application theme"),
                texts=[tr(mode.value) for mode in AppSettings.themeMode.options],
            )
            self.card_theme.optionChanged.connect(
                lambda: self.tab.settings.signal_theme_changed.emit()
            )
            self.install_tooltip(
                self.card_theme, tr("Change the visual appearance of the application")
            )
            self.add_card(None, self.card_theme)

            self.card_language = OptionsSettingCard(
                AppSettings.language,
                icon=FluentIcon.LANGUAGE,
                title=tr("Language"),
                content=tr("Select the application language"),
                texts=[tr("English"), tr("Italian")],
            )
            self.card_language.optionChanged.connect(
                lambda: self.tab.settings.signal_language_changed.emit()
            )
            self.install_tooltip(
                self.card_language, tr("Change the display language of the application")
            )
            self.add_card(None, self.card_language)

            scale_labels = {
                "system": tr("System"),
                0.75: "75%",
                1.0: "100%",
                1.25: "125%",
                1.5: "150%",
                1.75: "175%",
                2.0: "200%",
            }
            self.card_ui_scale = ComboSettingCard(
                AppSettings.ui_scale,
                FluentIcon.ZOOM,
                tr("Interface scale"),
                tr(
                    "Use system display scaling or apply an additional scale to Snappy. "
                    "Changes require restart."
                ),
                scale_labels.__getitem__,
            )
            self.add_card(None, self.card_ui_scale)

    class LogsSection(SettingsSectionBase):
        title_key = "Logs"

        def build(self) -> None:
            self.card_app_log_compression = SwitchSettingCard(
                icon=FluentIcon.DOCUMENT,
                title=tr("Compress application logs"),
                content=tr(
                    "Compress rotated daily logs into ZIP archives. Changes apply at next startup."
                ),
                configItem=AppSettings.app_log_compression,
            )
            self.add_card(AppSettings.app_log_compression, self.card_app_log_compression)

            retention_labels = {
                days: tr("1 day") if days == 1 else tr("{days} days", days=days)
                for days in AppSettings.app_log_retention_days.options
            }
            self.card_app_log_retention = ComboSettingCard(
                AppSettings.app_log_retention_days,
                FluentIcon.HISTORY,
                tr("Log retention"),
                tr("Choose how many days to keep application logs. Changes apply at next startup."),
                retention_labels.__getitem__,
            )
            self.add_card(None, self.card_app_log_retention)

    def __init__(self, settings):
        super().__init__(settings)
        self.build()

    def build(self) -> None:
        self.general_section = self.GeneralSection(self)
        self.interface_section = self.InterfaceSection(self)
        self.logs_section = self.LogsSection(self)
