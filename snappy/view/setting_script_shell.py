"""Settings UI for the script interpreters available in Snappy."""

from PySide6.QtWidgets import QHBoxLayout, QWidget
from qfluentwidgets import ExpandGroupSettingCard, FluentIcon, PushButton

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.model.script_management.shells import (
    ShellProfile,
    save_shells,
    shell_path_key,
    shell_profiles,
)
from snappy.view.script_management.scripts_shell_editor_dialog import ShellEditor


class _ScriptsShellSettingsCard(ExpandGroupSettingCard):
    """Display configured script interpreters and let users manage them."""

    def __init__(self, parent: QWidget):
        super().__init__(
            FluentIcon.COMMAND_PROMPT,
            tr("Shells"),
            tr("Interpreters available when creating CLI commands."),
            parent,
        )
        self.add_row = QWidget(self)
        layout = QHBoxLayout(self.add_row)
        layout.addStretch()
        add = PushButton(tr("Add shell"), self.add_row)
        add.clicked.connect(self._add)
        layout.addWidget(add)
        AppSettings.script_shells.valueChanged.connect(self._reload)
        self._reload()

    def _reload(self):
        for widget in tuple(self.widgets):
            self.removeGroupWidget(widget)
            if widget is not self.add_row:
                widget.deleteLater()
        for profile in shell_profiles():
            remove = PushButton(tr("Remove"), self)
            remove.clicked.connect(lambda _, item=profile: self._remove(item))
            self.addGroup(FluentIcon.COMMAND_PROMPT, profile.name, profile.executable, remove)
        self.addGroupWidget(self.add_row)

    def _add(self):
        dialog = ShellEditor(self.window())
        if dialog.exec() and dialog.profile is not None:
            save_shells([*shell_profiles(), dialog.profile])

    def _remove(self, profile: ShellProfile):
        setting = AppSettings.ignored_script_shells
        ignored = app_settings.get(setting)
        key = shell_path_key(profile.executable)
        if key not in ignored:
            app_settings.set(setting, [*ignored, key])
        save_shells([item for item in shell_profiles() if item != profile])
