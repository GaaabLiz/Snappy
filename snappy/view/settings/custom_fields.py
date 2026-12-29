"""Dialogs and setting cards for Snappy's custom configuration options."""

import os
from collections.abc import Callable
from pathlib import Path

from pylizlib.qtfw.ui.forms import FormDialog, path_picker
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    ComboBox,
    ExpandGroupSettingCard,
    FluentIcon,
    FluentStyleSheet,
    LineEdit,
    ListWidget,
    PrimaryPushButton,
    PushButton,
    TitleLabel,
)

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.core.catalogue.custom_fields import CustomField
from snappy.model.scripts.editor import Shell, ShellProfile
from snappy.model.scripts.shells import (
    save_shells,
    shell_path_key,
    shell_profiles,
)
from snappy.view.common.table import SnappyTableWidget


class ShellEditor(FormDialog):
    """Dialog for adding a shell executable to the custom settings."""

    def __init__(self, parent: QWidget):
        super().__init__(tr("Add shell"), parent, translate=tr)
        self.name = LineEdit(self)
        self.path = LineEdit(self)
        self.family = ComboBox(self)
        for shell, label in (
            (Shell.POSIX, "sh / Bash / Zsh / Fish"),
            (Shell.POWERSHELL, "PowerShell"),
            (Shell.CMD, tr("Command Prompt")),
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


def _dialog_layout(dialog: QDialog) -> QVBoxLayout:
    FluentStyleSheet.DIALOG.apply(dialog)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(24, 24, 24, 24)
    layout.setSpacing(12)
    layout.addWidget(TitleLabel(dialog.windowTitle(), dialog))
    return layout


def _dialog_buttons(dialog: QDialog, accept_label: str) -> QHBoxLayout:
    accept = PrimaryPushButton(accept_label, dialog)
    accept.setDefault(True)
    accept.clicked.connect(dialog.accept)
    cancel = PushButton(tr("Cancel"), dialog)
    cancel.clicked.connect(dialog.reject)

    buttons = QHBoxLayout()
    buttons.addStretch()
    buttons.addWidget(accept)
    buttons.addWidget(cancel)
    return buttons


class CustomFieldEditor(QDialog):
    """Edit a single definition and its ordered list of choices."""

    def __init__(
        self,
        existing_keys: set[str],
        field: CustomField | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setWindowTitle(tr("Edit custom field") if field else tr("Add custom field"))
        self.setMinimumWidth(460)
        self._existing_keys = existing_keys
        self.result_field: CustomField | None = None

        self.key = LineEdit(self)
        self.key.setText(field.key if field else "")
        self.key.setReadOnly(field is not None)
        self.kind = ComboBox(self)
        self.kind.addItem(tr("Free text"), userData="text")
        self.kind.addItem(tr("Predefined values"), userData="enum")

        self.options = ListWidget(self)
        if field:
            self.options.addItems(field.values)
        self.option_input = LineEdit(self)
        self.option_input.setPlaceholderText(tr("New allowed value"))
        add_option = PushButton(tr("Add"), self)
        add_option.setAutoDefault(False)
        add_option.clicked.connect(self._add_option)
        self.remove_option = PushButton(tr("Remove"), self)
        self.remove_option.setAutoDefault(False)
        self.remove_option.setEnabled(False)
        self.remove_option.clicked.connect(self._remove_option)
        self.options.currentRowChanged.connect(lambda row: self.remove_option.setEnabled(row >= 0))
        option_buttons = QHBoxLayout()
        option_buttons.addWidget(self.option_input, 1)
        option_buttons.addWidget(add_option)
        option_buttons.addWidget(self.remove_option)
        option_editor = QWidget(self)
        option_layout = QVBoxLayout(option_editor)
        option_layout.setContentsMargins(0, 0, 0, 0)
        option_layout.addWidget(BodyLabel(tr("Allowed values"), option_editor))
        option_layout.addWidget(self.options)
        option_layout.addLayout(option_buttons)

        self.error = BodyLabel(self)
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.setWordWrap(True)
        form = QFormLayout()
        form.addRow(BodyLabel(tr("Key"), self), self.key)
        form.addRow(BodyLabel(tr("Value type"), self), self.kind)
        layout = _dialog_layout(self)
        layout.addLayout(form)
        layout.addWidget(option_editor, 1)
        layout.addWidget(self.error)
        layout.addLayout(_dialog_buttons(self, tr("Apply")))

        if field and field.kind == "enum":
            self.kind.setCurrentIndex(1)
        option_editor.setHidden(self.kind.currentData() != "enum")
        self.kind.currentIndexChanged.connect(
            lambda: option_editor.setHidden(self.kind.currentData() != "enum")
        )

    def _values(self) -> tuple[str, ...]:
        return tuple(self.options.item(index).text() for index in range(self.options.count()))

    def _add_option(self):
        value = self.option_input.text().strip()
        if not value or value in self._values():
            self.error.setText(tr("Allowed values must be non-empty and unique."))
            return
        self.options.addItem(value)
        self.option_input.clear()
        self.error.clear()

    def _remove_option(self):
        row = self.options.currentRow()
        if row >= 0:
            self.options.takeItem(row)

    def accept(self):
        key = self.key.text().strip()
        if not key or key in self._existing_keys:
            self.error.setText(tr("The field key must be non-empty and unique."))
            return
        if self.kind.currentData() == "enum":
            if self.option_input.text().strip():
                self.error.setText(tr("Add the pending value before applying the field."))
                return
            values = self._values()
            if not values:
                self.error.setText(tr("Add at least one allowed value."))
                return
            self.result_field = CustomField(key, "enum", values)
        else:
            self.result_field = CustomField(key)
        super().accept()


class CustomFieldsTable(QWidget):
    """Edit and immediately persist the custom field definitions in a table."""

    def __init__(
        self,
        fields: tuple[CustomField, ...],
        save: Callable[[tuple[CustomField, ...]], None],
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self._fields = list(fields)

        add = PushButton(tr("Add"), self)
        add.setAutoDefault(False)
        add.clicked.connect(lambda: self._edit_field())
        self.remove = PushButton(tr("Remove"), self)
        self.remove.setAutoDefault(False)
        self.remove.setEnabled(False)
        self.remove.clicked.connect(self._remove_field)
        actions = QHBoxLayout()
        actions.addWidget(add)
        actions.addWidget(self.remove)
        actions.addStretch()

        self.table = SnappyTableWidget(self, column_weights=(1.0, 1.3, 2.7))
        self.table.setColumnCount(3)
        self.table.setHorizontalHeaderLabels([tr("Key"), tr("Value type"), tr("Allowed values")])
        self.table.setMinimumHeight(280)
        self.table.itemSelectionChanged.connect(
            lambda: self.remove.setEnabled(bool(self.table.selectedItems()))
        )
        self.table.cellDoubleClicked.connect(lambda row, _: self._edit_field(row))

        self.error = BodyLabel(self)
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addLayout(actions)
        layout.addWidget(self.table)
        layout.addWidget(self.error)
        self._save = save
        self._reload()

        # SettingCardGroup's expand layout sizes children using their current height,
        # so give this non-card widget its intended geometry before adding it to the group.
        height = max(self.sizeHint().height(), 360)
        self.setMinimumHeight(height)
        self.resize(max(self.sizeHint().width(), 1), height)

    def _reload(self) -> None:
        self.table.clearSelection()
        self.table.setRowCount(len(self._fields))
        for row, field in enumerate(self._fields):
            values = ", ".join(field.values)
            kind = tr("Predefined values") if field.kind == "enum" else tr("Free text")
            for column, value in enumerate((field.key, kind, values)):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                self.table.setItem(row, column, item)

    def _save_fields(self, fields: list[CustomField]) -> bool:
        try:
            self._save(tuple(fields))
        except OSError as error:
            self.error.setText(tr("Unable to save custom fields. {error}", error=str(error)))
            return False
        self._fields = fields
        self.error.clear()
        self._reload()
        return True

    def _edit_field(self, row: int | None = None) -> None:
        original = self._fields[row] if row is not None else None
        existing_keys = {field.key for field in self._fields if field is not original}
        editor = CustomFieldEditor(existing_keys, original, self)
        if not editor.exec() or editor.result_field is None:
            return

        fields = list(self._fields)
        if row is None:
            fields.append(editor.result_field)
            row = len(fields) - 1
        else:
            fields[row] = editor.result_field
        if self._save_fields(fields):
            self.table.selectRow(row)

    def _remove_field(self) -> None:
        row = self.table.currentRow()
        if row < 0:
            return
        fields = list(self._fields)
        del fields[row]
        if self._save_fields(fields) and fields:
            self.table.selectRow(min(row, len(fields) - 1))


class CustomFieldsDialog(QDialog):
    """Apply a draft of the field definitions as one settings change."""

    def __init__(
        self,
        fields: tuple[CustomField, ...],
        save: Callable[[tuple[CustomField, ...]], None],
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setWindowTitle(tr("Snapshots - Custom data"))
        self.resize(650, 400)
        self._fields = list(fields)
        self._save = save

        add = PushButton(tr("Add"), self)
        add.setAutoDefault(False)
        add.clicked.connect(lambda: self._edit_field())
        self.remove = PushButton(tr("Remove"), self)
        self.remove.setAutoDefault(False)
        self.remove.setEnabled(False)
        self.remove.clicked.connect(self._remove_field)
        actions = QHBoxLayout()
        actions.addWidget(add)
        actions.addWidget(self.remove)
        actions.addStretch()

        self.table = SnappyTableWidget(self, column_weights=(1, 1, 1))
        self.table.setColumnCount(3)
        self.table.setHorizontalHeaderLabels([tr("Key"), tr("Value type"), tr("Allowed values")])
        self.table.itemSelectionChanged.connect(
            lambda: self.remove.setEnabled(bool(self.table.selectedItems()))
        )
        self.table.cellDoubleClicked.connect(lambda row, _: self._edit_field(row))
        self._reload()

        self.error = BodyLabel(self)
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.setWordWrap(True)
        layout = _dialog_layout(self)
        layout.addLayout(actions)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.error)
        layout.addLayout(_dialog_buttons(self, tr("Save")))

    def _reload(self):
        self.table.clearSelection()
        self.table.setRowCount(len(self._fields))
        for row, field in enumerate(self._fields):
            values = ", ".join(field.values)
            kind = tr("Predefined values") if field.kind == "enum" else tr("Free text")
            for column, value in enumerate((field.key, kind, values)):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                self.table.setItem(row, column, item)

    def _edit_field(self, row: int | None = None):
        original = self._fields[row] if row is not None else None
        existing_keys = {field.key for field in self._fields if field is not original}
        editor = CustomFieldEditor(existing_keys, original, self)
        if not editor.exec() or editor.result_field is None:
            return
        if row is None:
            self._fields.append(editor.result_field)
            row = len(self._fields) - 1
        else:
            self._fields[row] = editor.result_field
        self._reload()
        self.table.selectRow(row)

    def _remove_field(self):
        if self.table.selectedItems():
            del self._fields[self.table.currentRow()]
            self._reload()

    def accept(self):
        try:
            self._save(tuple(self._fields))
        except OSError as error:
            self.error.setText(tr("Unable to save custom fields. {error}", error=str(error)))
            return
        super().accept()


# Script interpreter settings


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
