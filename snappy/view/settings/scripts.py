"""Script execution settings tab."""

from PySide6.QtWidgets import QFileDialog
from qfluentwidgets import FluentIcon, PushButton, PushSettingCard, SwitchSettingCard

from snappy.application.app import PATH_SCRIPTS, AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.view.common.setting import ComboSettingCard
from snappy.view.setting_custom import _ScriptsShellSettingsCard
from snappy.view.settings.base import SettingsSectionBase, SettingsTabBase


class ScriptsSettingsTab(SettingsTabBase):
    route_key = "scripts"
    title_key = "Scripts"

    class ShellSection(SettingsSectionBase):
        title_key = "Shell settings"

        def build(self) -> None:
            self.card_script_shells = _ScriptsShellSettingsCard(self.tab)
            self.add_card(
                AppSettings.script_shells,
                self.card_script_shells,
            )

    class GeneralSection(SettingsSectionBase):
        title_key = "General"

        def build(self) -> None:
            setting_working_directory = AppSettings.script_default_working_directory
            self.card_script_working_directory = PushSettingCard(
                text=tr("Choose directory"),
                icon=FluentIcon.FOLDER,
                title=tr("Default working directory for new scripts"),
                content=app_settings.get(setting_working_directory) or PATH_SCRIPTS.as_posix(),
            )
            self.install_tooltip(
                self.card_script_working_directory,
                tr(
                    "Used only for new scripts; if unset, commands use the Snappy Scripts folder. "
                    "Existing scripts stay unchanged."
                ),
            )
            self.reset_script_working_directory = PushButton(
                tr("Use Snappy Scripts folder"), self.card_script_working_directory
            )
            self.card_script_working_directory.hBoxLayout.insertWidget(
                self.card_script_working_directory.hBoxLayout.count() - 1,
                self.reset_script_working_directory,
            )
            self.card_script_working_directory.hBoxLayout.insertSpacing(
                self.card_script_working_directory.hBoxLayout.count() - 1, 16
            )
            self.reset_script_working_directory.setEnabled(
                bool(app_settings.get(setting_working_directory))
            )
            self.card_script_working_directory.clicked.connect(
                self.tab._choose_script_working_directory
            )
            self.reset_script_working_directory.clicked.connect(
                lambda: app_settings.set(setting_working_directory, "")
            )
            setting_working_directory.valueChanged.connect(
                self.tab._show_script_working_directory
            )
            self.add_card(setting_working_directory, self.card_script_working_directory)

            setting_notify_success = AppSettings.script_notify_automatic_success
            self.card_script_notify_success = SwitchSettingCard(
                FluentIcon.INFO,
                tr("Notify when automatic scripts succeed"),
                tr("Errors and warnings are always shown."),
                configItem=setting_notify_success,
            )
            self.add_card(setting_notify_success, self.card_script_notify_success)

            setting_continue = AppSettings.script_continue_on_error
            self.card_script_continue_on_error = SwitchSettingCard(
                FluentIcon.COMMAND_PROMPT,
                tr("Continue script after a command fails"),
                tr("Run remaining commands and treat the script as successful."),
                configItem=setting_continue,
            )
            self.add_card(setting_continue, self.card_script_continue_on_error)

    class LogSection(SettingsSectionBase):
        title_key = "Logs"

        def build(self) -> None:
            retention = AppSettings.script_log_retention_days
            retention_labels = {0: "Forever", 30: "30 days", 90: "90 days", 365: "1 year"}
            self.card_script_log_retention = ComboSettingCard(
                retention,
                FluentIcon.HISTORY,
                tr("Keep script logs"),
                tr("Automatically delete expired console logs and keep execution summaries."),
                label=lambda days: tr(retention_labels[days]),
            )
            self.add_card(None, self.card_script_log_retention)

    class AdvancedSection(SettingsSectionBase):
        title_key = "Advanced"

        def build(self) -> None:
            self.card_script_cancel_grace_period = ComboSettingCard(
                AppSettings.script_cancel_grace_period_seconds,
                FluentIcon.COMMAND_PROMPT,
                tr("Wait before force-stopping a command"),
                tr(
                    "After cancellation, send SIGTERM and wait before forcing command termination "
                    "on macOS and Linux."
                ),
                label=lambda seconds: f"{seconds:g} s",
            )
            self.add_card(None, self.card_script_cancel_grace_period)

            self.card_script_replacement_size = ComboSettingCard(
                AppSettings.script_replacement_max_file_mib,
                FluentIcon.DOCUMENT,
                tr("Maximum file size for text replacement"),
                tr("Increasing this limit uses more memory and can make replacements take longer."),
                label=lambda size: f"{size} MiB",
            )
            self.add_card(None, self.card_script_replacement_size)

            self.card_script_regex_timeout = ComboSettingCard(
                AppSettings.script_replacement_regex_timeout_seconds,
                FluentIcon.SEARCH,
                tr("Regex replacement timeout"),
                tr("Maximum time allowed for a single regex replacement."),
                label=lambda seconds: f"{seconds} s",
            )
            self.add_card(None, self.card_script_regex_timeout)

            self.card_script_font_size = ComboSettingCard(
                AppSettings.script_font_size,
                FluentIcon.FONT,
                tr("Script text size"),
                tr("Used in the execution console and shell command editor."),
                label=lambda size: f"{size} pt",
            )
            self.add_card(None, self.card_script_font_size)

    def __init__(self, settings):
        super().__init__(settings)
        self.build()

    def build(self) -> None:
        self.shell_section = self.ShellSection(self)
        self.general_section = self.GeneralSection(self)
        self.log_section = self.LogSection(self)
        self.advanced_section = self.AdvancedSection(self)

    def _choose_script_working_directory(self) -> None:
        current = (
            app_settings.get(AppSettings.script_default_working_directory)
            or PATH_SCRIPTS.as_posix()
        )
        directory = QFileDialog.getExistingDirectory(
            self, tr("Select the default working directory for new scripts"), current
        )
        if directory:
            app_settings.set(AppSettings.script_default_working_directory, directory)

    def _show_script_working_directory(self, directory: str) -> None:
        self.card_script_working_directory.setContent(directory or PATH_SCRIPTS.as_posix())
        self.general_section.reset_script_working_directory.setEnabled(bool(directory))
