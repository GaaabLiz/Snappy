"""Fluent editors for reusable script definitions."""

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QFileDialog, QFormLayout, QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import (
    CaptionLabel,
    LineEdit,
    ListWidget,
    MessageBoxBase,
    PushButton,
    StrongBodyLabel,
    SubtitleLabel,
)

from snappy.application.i18n import tr
from snappy.model.script_management.domain import Variable


def field(layout: QVBoxLayout, label: str, widget: QWidget):
    heading = StrongBodyLabel(label, widget.parentWidget())
    heading.setBuddy(widget)
    group = QVBoxLayout()
    group.setContentsMargins(0, 5, 0, 5)
    group.setSpacing(6)
    group.addWidget(heading)
    group.addWidget(widget)
    layout.addLayout(group)


def paragraph(text: str, parent: QWidget) -> CaptionLabel:
    label = CaptionLabel(text, parent)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


class ValidationMessage(CaptionLabel):
    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(True)
        self.setTextColor(QColor("#9c201b"), QColor("#ffaaa3"))
        self.hide()

    def show_message(self, message: str):
        self.setText(message)
        self.setVisible(bool(message))


class ScriptDialog(MessageBoxBase):
    def __init__(self, title: str, parent: QWidget):
        super().__init__(parent)
        self.widget.setMinimumWidth(530)
        self.viewLayout.addWidget(SubtitleLabel(title, self))
        self.yesButton.setText(tr("Save"))
        self.cancelButton.setText(tr("Cancel"))
        self.error = ValidationMessage(self.widget)
        self.viewLayout.addWidget(self.error)

    def form(self) -> QFormLayout:
        form = QFormLayout()
        self.viewLayout.insertLayout(self.viewLayout.count() - 1, form)
        return form

    def show_error(self, message: str):
        self.error.show_message(message)


def path_picker(field: LineEdit, parent: QWidget, *, directory: bool = False) -> QWidget:
    widget = QWidget(parent)
    layout = QHBoxLayout(widget)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(field)
    browse = PushButton(tr("Browse…"), widget)
    layout.addWidget(browse)

    def choose():
        path = (
            QFileDialog.getExistingDirectory(widget, tr("Select a folder"), field.text())
            if directory
            else QFileDialog.getOpenFileName(widget, tr("Select a file"), field.text())[0]
        )
        if path:
            field.setText(path)

    browse.clicked.connect(choose)
    return widget


class VariableEditor(ScriptDialog):
    def __init__(self, parent: QWidget, variable: Variable | None = None):
        super().__init__(tr("Script variable"), parent)
        self.key = LineEdit(self)
        self.value = LineEdit(self)
        if variable is not None:
            self.key.setText(variable.key)
            self.value.setText(variable.value)
        form = self.form()
        form.addRow(tr("Name"), self.key)
        form.addRow(tr("Value"), self.value)
        self.key.setPlaceholderText("PROJECT_DIR")

    def get_variable(self) -> Variable:
        return Variable(self.key.text().strip(), self.value.text())


class DefinitionsDialog[T](ScriptDialog):
    """Edit a list of reusable definitions in one save."""

    def __init__(
        self,
        title: str,
        parent: QWidget,
        items: tuple[T, ...],
        label: Callable[[T], str],
        edit: Callable[[QWidget, T | None], T | None],
        validate_items: Callable[[tuple[T, ...]], None],
    ):
        super().__init__(title, parent)
        self.items = list(items)
        self._label = label
        self._edit = edit
        self._validate_items = validate_items
        self.list = ListWidget(self)
        self.list.setMinimumHeight(190)
        form = self.form()
        form.addRow(self.list)
        buttons = QWidget(self)
        bar = QHBoxLayout(buttons)
        bar.setContentsMargins(0, 0, 0, 0)
        for label_text, callback in (
            (tr("Add"), self._add),
            (tr("Edit"), self._edit_selected),
            (tr("Remove"), self._remove),
        ):
            button = PushButton(label_text, self)
            button.clicked.connect(callback)
            bar.addWidget(button)
        form.addRow(buttons)
        self._reload()

    def _reload(self, row: int = -1):
        self.list.clear()
        for item in self.items:
            self.list.addItem(self._label(item))
        self.list.setCurrentRow(row)

    def _add(self):
        item = self._edit(self, None)
        if item is not None:
            self.items.append(item)
            self._reload(len(self.items) - 1)

    def _edit_selected(self):
        row = self.list.currentRow()
        if row >= 0 and (item := self._edit(self, self.items[row])) is not None:
            self.items[row] = item
            self._reload(row)

    def _remove(self):
        row = self.list.currentRow()
        if row >= 0:
            previous = self.items.pop(row)
            try:
                self._validate_items(tuple(self.items))
            except ValueError as error:
                self.items.insert(row, previous)
                self.show_error(str(error))
                return
            self.show_error("")
            self._reload(min(row, len(self.items) - 1))

    def validate(self) -> bool:
        try:
            self._validate_items(tuple(self.items))
        except ValueError as error:
            self.show_error(str(error))
            return False
        return True
