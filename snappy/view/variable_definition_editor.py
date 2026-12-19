"""Edit one script variable as an unsaved draft."""

import getpass
from dataclasses import replace
from datetime import datetime, timezone
from typing import cast

from pylizlib.qtfw.ui.forms import FormDialog
from PySide6.QtCore import QRegularExpression
from PySide6.QtGui import QRegularExpressionValidator, QValidator
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QWidget
from qfluentwidgets import BodyLabel, CheckBox, ComboBox, LineEdit, PushButton

from snappy.application.i18n import tr
from snappy.domain.script_definitions import (
    PreviousValue,
    Variable,
    VariableType,
    validate_variable,
)
from snappy.model.script_management.variable_editing import compatible_history, update_variable


class VariableDefinitionEditor(FormDialog):
    """Edit a variable without persisting it; the enclosing draft owns the result.

    Previous values remain suggestions and are filtered when the type changes.
    A selected file path can be new; existence is checked by the action using it.
    """

    def __init__(self, parent: QWidget, variable: Variable | None = None, *, shareable=False):
        super().__init__(tr("Script variable"), parent, translate=tr)
        self.original = variable
        self.shareable = shareable
        self.key = LineEdit(self)
        self.kind = ComboBox(self)
        self.value = LineEdit(self)
        self.description = LineEdit(self)
        self.suggestions = ComboBox(self)
        self.browse = PushButton(tr("File…"), self)
        self.browse_folder = PushButton(tr("Folder…"), self)
        for label, kind in (
            (tr("String"), VariableType.STRING),
            (tr("Number"), VariableType.NUMBER),
            (tr("Path"), VariableType.PATH),
        ):
            self.kind.addItem(label, userData=kind)
        path_row = QWidget(self)
        layout = QHBoxLayout(path_row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.value)
        layout.addWidget(self.browse)
        layout.addWidget(self.browse_folder)
        form = self.form()
        form.addRow(tr("Key"), self.key)
        form.addRow(tr("Type"), self.kind)
        self.include_value = None
        if shareable:
            self.include_value = CheckBox(tr("Include current value in repository"), self)
            self.include_value.setChecked(variable is not None and variable.value is not None)
            self.include_value.toggled.connect(self._shared_value_toggled)
            form.addRow(self.include_value)
        form.addRow(tr("Value"), path_row)
        form.addRow(tr("Previous values"), self.suggestions)
        self.suggestions_label = form.labelForField(self.suggestions)
        form.addRow(tr("Description"), self.description)
        if variable:
            self.key.setText(variable.key)
            self.key.setReadOnly(True)
            self.kind.setCurrentIndex(list(VariableType).index(variable.type))
            if variable.value is not None:
                self.value.setText(str(variable.value))
            self.description.setText(variable.description)
            form.addRow(tr("Author"), BodyLabel(variable.author, self))
            form.addRow(tr("Created"), BodyLabel(variable.created_at.isoformat(), self))
            form.addRow(tr("Modified"), BodyLabel(variable.modified_at.isoformat(), self))
        self.kind.currentIndexChanged.connect(self._refresh_suggestions)
        self.suggestions.currentIndexChanged.connect(self._select_suggestion)
        self.browse.clicked.connect(self._choose_path)
        self.browse_folder.clicked.connect(self._choose_folder)
        self._refresh_suggestions()
        if self.include_value is not None:
            self._shared_value_toggled(self.include_value.isChecked())

    def _shared_value_toggled(self, included):
        self.value.setEnabled(included)
        self.browse.setEnabled(included)
        self.browse_folder.setEnabled(included)
        self.suggestions.setEnabled(included and self.suggestions.count() > 1)

    def _refresh_suggestions(self):
        variable_type = self.kind.currentData()
        is_path = variable_type == VariableType.PATH
        self.browse.setVisible(is_path)
        self.browse_folder.setVisible(is_path)
        if variable_type == VariableType.NUMBER:
            self.value.setValidator(
                QRegularExpressionValidator(
                    QRegularExpression(
                        r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]*)?"
                    ),
                    self.value,
                )
            )
        else:
            self.value.setValidator(cast(QValidator, None))
        self.suggestions.blockSignals(True)
        self.suggestions.clear()
        self.suggestions.addItem(tr("Choose a previous value"), userData=None)
        if self.original:
            for previous in compatible_history(self.original, self.kind.currentData()):
                timestamp = previous.changed_at.astimezone().isoformat(timespec="seconds")
                self.suggestions.addItem(
                    f"{previous.value}  ·  {timestamp}",
                    userData=previous.value,
                )
        self.suggestions.blockSignals(False)
        has_suggestions = self.suggestions.count() > 1
        self.suggestions.setVisible(has_suggestions)
        if self.suggestions_label is not None:
            self.suggestions_label.setVisible(has_suggestions)
        self.suggestions.setEnabled(
            has_suggestions and (self.include_value is None or self.include_value.isChecked())
        )

    def _select_suggestion(self):
        value = self.suggestions.currentData()
        if value is not None:
            self.value.setText(str(value))

    def _choose_path(self):
        path, _ = QFileDialog.getSaveFileName(self, tr("Select a path"), self.value.text())
        if path:
            self.value.setText(path)

    def _choose_folder(self):
        path = QFileDialog.getExistingDirectory(self, tr("Select a folder"), self.value.text())
        if path:
            self.value.setText(path)

    def get_variable(self) -> Variable:
        kind = self.kind.currentData()
        if self.include_value is not None and not self.include_value.isChecked():
            now = datetime.now(timezone.utc)
            original = self.original
            result = Variable(
                self.key.text().strip(),
                kind,
                original.author if original else getpass.getuser(),
                original.created_at if original else now,
                now,
                self.description.text(),
                None,
                original.history if original else (),
            )
            validate_variable(result, local=False)
            return result
        text = self.value.text()
        if kind == VariableType.NUMBER:
            try:
                value = int(text) if text.strip().lstrip("+-").isdigit() else float(text)
            except ValueError as error:
                raise ValueError(tr("Enter a valid number.")) from error
        else:
            value = text
        now = datetime.now(timezone.utc)
        if self.original:
            if self.shareable:
                # The current value is shared only by explicit choice; do not
                # silently add another value to the repository's history.
                result = replace(
                    self.original,
                    type=kind,
                    value=value,
                    modified_at=now,
                    description=self.description.text(),
                )
            else:
                result = update_variable(self.original, value=value, kind=kind, changed_at=now)
                result = replace(result, description=self.description.text())
        else:
            result = Variable(
                self.key.text().strip(),
                kind,
                getpass.getuser(),
                now,
                now,
                self.description.text(),
                value,
                () if self.shareable else (PreviousValue(value, now),),
            )
        validate_variable(result, local=True)
        return result

    def validate(self) -> bool:
        try:
            self.get_variable()
        except ValueError as error:
            self.show_error(str(error))
            return False
        self.show_error("")
        return True
