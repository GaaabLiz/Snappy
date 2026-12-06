"""Expandable shell preferences and editor."""

import os
from pathlib import Path

from pylizlib.qtfw.ui.forms import FormDialog, path_picker
from PySide6.QtWidgets import QWidget
from qfluentwidgets import ComboBox, LineEdit

from snappy.application.i18n import tr
from snappy.model.script_management.domain import Shell
from snappy.model.script_management.shells import (
    ShellProfile,
    shell_path_key,
    shell_profiles,
)


class ShellEditor(FormDialog):
    def __init__(self, parent: QWidget):
        super().__init__(tr("Add shell"), parent, translate=tr)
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
        form.addRow(tr("Shell executable"), path_picker(self.path, self, translate=tr))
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
