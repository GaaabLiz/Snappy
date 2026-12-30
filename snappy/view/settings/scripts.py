"""Script execution settings tab."""

from typing import cast

from pylizlib.core.os.git import GitUnavailableError, resolve_git
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal
from PySide6.QtWidgets import QFileDialog
from qfluentwidgets import FluentIcon, PushButton, PushSettingCard, SwitchSettingCard

from snappy.application.app import PATH_SCRIPTS, AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.view.common.setting import ComboSettingCard
from snappy.view.settings.base import SettingsSectionBase, SettingsTabBase
from snappy.view.settings.custom_fields import _ScriptsShellSettingsCard


class _GitProbeSignals(QObject):
    finished = Signal(object, int, object)


class _GitProbe(QRunnable):
    """Check Git away from the GUI thread; the result never contains process output."""

    def __init__(self, token, generation: int, configured: str):
        super().__init__()
        self.token = token
        self.generation = generation
        self.configured = configured
        self.signals = _GitProbeSignals()

    def run(self):
        try:
            path = resolve_git(self.configured)
        except GitUnavailableError:
            path = None
        self.signals.finished.emit(self.token, self.generation, path)


class ScriptsSettingsTab(SettingsTabBase):
    route_key = "scripts"
    title_key = "Scripts"
    card_git: PushSettingCard
    card_script_working_directory: PushSettingCard

    class ShellSection(SettingsSectionBase):
        title_key = "Shell settings"

        def build(self) -> None:
            self.card_script_shells = _ScriptsShellSettingsCard(self.tab)
            self.add_card(
                AppSettings.script_shells,
                self.card_script_shells,
            )

    class ToolsSection(SettingsSectionBase):
        title_key = "External tools"

        def build(self) -> None:
            tab = cast(ScriptsSettingsTab, self.tab)
            setting = AppSettings.script_git_path
            self.card_git = PushSettingCard(
                tr("Choose executable"),
                FluentIcon.COMMAND_PROMPT,
                tr("Git executable"),
                tr("Checking Git…"),
                self.tab,
            )
            self.reset_git = PushButton(tr("Use PATH"), self.card_git)
            self.card_git.hBoxLayout.insertWidget(
                self.card_git.hBoxLayout.count() - 1, self.reset_git
            )
            self.card_git.clicked.connect(tab._choose_git)
            self.reset_git.clicked.connect(lambda: app_settings.set(setting, ""))
            setting.valueChanged.connect(tab._probe_git)
            self.add_card(setting, self.card_git)

    class GeneralSection(SettingsSectionBase):
        title_key = "General"

        def build(self) -> None:
            tab = cast(ScriptsSettingsTab, self.tab)
            setting_working_directory = AppSettings.script_default_working_directory
            self.card_script_working_directory = PushSettingCard(
                text=tr("Choose directory"),
                icon=FluentIcon.FOLDER,
                title=tr("Default working directory for new scripts"),
                content=app_settings.get(setting_working_directory)
                or tr("Automatic per execution"),
            )
            self.install_tooltip(
                self.card_script_working_directory,
                tr(
                    "Used only for new scripts. When unset, each execution gets its own directory. "
                    "Existing scripts stay unchanged."
                ),
            )
            self.reset_script_working_directory = PushButton(
                tr("Use automatic directory"), self.card_script_working_directory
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
            self.card_script_working_directory.clicked.connect(tab._choose_script_working_directory)
            self.reset_script_working_directory.clicked.connect(
                lambda: app_settings.set(setting_working_directory, "")
            )
            setting_working_directory.valueChanged.connect(tab._show_script_working_directory)
            self.add_card(setting_working_directory, self.card_script_working_directory)

            execution = AppSettings.script_execution_workers
            self.card_execution_workers = ComboSettingCard(
                execution,
                FluentIcon.COMMAND_PROMPT,
                tr("Script execution workers"),
                tr("Fewer workers reduce peak memory but may delay queued commands."),
            )
            self.add_card(None, self.card_execution_workers)
            events = AppSettings.script_event_workers
            self.card_event_workers = ComboSettingCard(
                events,
                FluentIcon.COMMAND_PROMPT,
                tr("Automatic event workers"),
                tr("Limit parallel preparation of automatic scripts."),
                label=lambda value: str(value) if value else tr("Automatic"),
            )
            self.add_card(None, self.card_event_workers)

            setting_notify_success = AppSettings.script_notify_automatic_success
            self.card_script_notify_success = SwitchSettingCard(
                FluentIcon.INFO,
                tr("Notify when automatic scripts succeed"),
                tr("Errors and warnings are always shown."),
                configItem=setting_notify_success,
            )
            self.add_card(setting_notify_success, self.card_script_notify_success)

            behavior = AppSettings.script_terminal_close_behavior
            labels = {"confirm": "Ask and stop execution", "keep": "Keep execution running"}
            self.card_terminal_behavior = ComboSettingCard(
                behavior,
                FluentIcon.COMMAND_PROMPT,
                tr("Closing an active terminal"),
                tr("Choose whether closing the terminal stops or keeps the execution."),
                label=lambda value: tr(labels[value]),
            )
            self.add_card(None, self.card_terminal_behavior)

    class LogSection(SettingsSectionBase):
        title_key = "Logs"

        def build(self) -> None:
            retention = AppSettings.script_log_retention_days
            retention_labels = {0: "Forever", 30: "30 days", 90: "90 days", 365: "1 year"}
            self.card_script_log_retention = ComboSettingCard(
                retention,
                FluentIcon.HISTORY,
                tr("Keep script logs"),
                tr(
                    "Automatically delete expired console logs and clear their output previews "
                    "from history. Dismissed runs and attached logs are removed after the "
                    "execution retention period when recovery is closed."
                ),
                label=lambda days: tr(retention_labels[days]),
            )
            self.add_card(None, self.card_script_log_retention)
            days = AppSettings.script_execution_retention_days
            self.card_execution_retention = ComboSettingCard(
                days,
                FluentIcon.FOLDER,
                tr("Keep execution directories"),
                tr(
                    "Remove expired automatic working directories. Once recovery is closed, "
                    "dismissed run definitions and previews are cleared. Dismissed records and "
                    "attached logs are permanently deleted after this period when any automatic "
                    "directory has been removed."
                ),
                label=lambda value: tr("{days} days", days=value),
            )
            self.add_card(None, self.card_execution_retention)

    class AdvancedSection(SettingsSectionBase):
        title_key = "Advanced"

        def build(self) -> None:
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
        self._git_token = object()
        self._git_generation = 0
        self._git_jobs = {}
        self.build()
        self._probe_git(app_settings.get(AppSettings.script_git_path))

    def build(self) -> None:
        self.tools_section = self.ToolsSection(self)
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
        self.card_script_working_directory.setContent(directory or tr("Automatic per execution"))
        self.general_section.reset_script_working_directory.setEnabled(bool(directory))

    def _choose_git(self) -> None:
        current = app_settings.get(AppSettings.script_git_path)
        path, _ = QFileDialog.getOpenFileName(self, tr("Choose Git executable"), current)
        if path:
            app_settings.set(AppSettings.script_git_path, path)

    def _probe_git(self, configured: str) -> None:
        self._git_generation += 1
        generation = self._git_generation
        self.tools_section.reset_git.setEnabled(bool(configured))
        self.card_git.setContent(tr("Checking Git…"))
        job = _GitProbe(self._git_token, generation, configured)
        job.signals.finished.connect(self._git_checked)
        self._git_jobs[generation] = job
        QThreadPool.globalInstance().start(job)

    def _git_checked(self, token, generation: int, path) -> None:
        if token is not self._git_token:
            return
        self._git_jobs.pop(generation, None)
        if generation != self._git_generation:
            return
        self.card_git.setContent(
            tr("Git available: {path}", path=str(path)) if path else tr("Git is unavailable.")
        )
