"""Expandable shell preferences and editor."""

import os
from pathlib import Path

from PySide6.QtWidgets import QHBoxLayout, QWidget
from qfluentwidgets import ComboBox, ExpandGroupSettingCard, FluentIcon, LineEdit, PushButton

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.model.script_management.domain import Shell
from snappy.model.script_management.shells import (
    ShellProfile,
    save_shells,
    shell_path_key,
    shell_profiles,
)
from snappy.view.script_management.editors import ScriptDialog, path_picker


class ShellEditor(ScriptDialog):
    def __init__(self, parent: QWidget):
        super().__init__(tr("Add shell"), parent)
        self.name = LineEdit(self)
        self.path = LineEdit(self)
        self.family = ComboBox(self)
        for shell, label in (
            (Shell.POSIX, "sh / Bash / Zsh / Fish"),
            (Shell.POWERSHELL, "PowerShell"),
            (Shell.CMD, "Command Prompt"),
        ):
            self.family.addItem(label, userData=shell)
        self.profile: ShellProfile | None = None
        form = self.form()
        form.addRow(tr("Name"), self.name)
        form.addRow(tr("Shell executable"), path_picker(self.path, self))
        form.addRow(tr("Shell family"), self.family)

    def validate(self) -> bool:
        name = self.name.text().strip()
        path = Path(self.path.text().strip())
        if not name or not path.is_absolute() or not path.is_file() or not os.access(path, os.X_OK):
            self.show_error(tr("Enter a name and choose an executable file with an absolute path."))
            return False
        key = shell_path_key(str(path))
        if any(shell_path_key(shell.executable) == key for shell in shell_profiles()):
            self.show_error(tr("This shell is already listed."))
            return False
        self.profile = ShellProfile(name, str(path), self.family.currentData())
        return True


class ShellSettingsCard(ExpandGroupSettingCard):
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
