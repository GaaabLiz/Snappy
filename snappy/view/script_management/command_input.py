"""Command text highlighting and environment variable selection."""

import re
from collections.abc import Callable, Iterable
from pathlib import Path

from PySide6.QtCore import QStringListModel, Qt
from PySide6.QtGui import QColor, QFontDatabase, QSyntaxHighlighter, QTextCharFormat
from PySide6.QtWidgets import QCompleter, QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import (
    Action,
    FlowLayout,
    FluentIcon,
    LineEdit,
    PlainTextEdit,
    PushButton,
    RoundMenu,
    SimpleCardWidget,
    isDarkTheme,
    qconfig,
)

from snappy.application.i18n import tr
from snappy.model.script_management.domain import Shell
from snappy.model.script_management.shells import ShellProfile
from snappy.view.script_management.scripts_variable_picker_dialog import VariablePicker


def _argument_spans(text: str):
    """Scan once, keeping quoted and escaped whitespace in the current argument."""
    start = None
    quote = ""
    escaped = False
    offset = 0
    for character in text:
        if start is None and not character.isspace():
            start = offset
        if escaped:
            escaped = False
        elif character == "\\" and quote != "'":
            escaped = True
        elif quote:
            if character == quote:
                quote = ""
        elif character in "'\"":
            quote = character
        elif character.isspace() and start is not None:
            yield start, offset - start
            start = None
        offset += 1 + (ord(character) > 0xFFFF)
    if start is not None:
        yield start, offset - start


class ArgumentHighlighter(QSyntaxHighlighter):
    def highlightBlock(self, text: str):
        style = QTextCharFormat()
        style.setBackground(QColor("#3a3836" if isDarkTheme() else "#e5e9ef"))
        for offset, length in _argument_spans(text):
            self.setFormat(offset, length, style)


class PassedVariables(SimpleCardWidget):
    def __init__(self, available: Iterable[str], selected: Iterable[str], parent: QWidget):
        super().__init__(parent)
        self.available = tuple(dict.fromkeys(available))
        self.selected = list(dict.fromkeys(selected))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 9, 10, 9)
        self.chips = FlowLayout()
        layout.addLayout(self.chips)

        row = QHBoxLayout()
        self.entry = LineEdit(self)
        self.entry.setPlaceholderText(tr("Add an environment variable…"))
        self.model = QStringListModel(self)
        self.completer = QCompleter(self.model, self)
        self.completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.entry.setCompleter(self.completer)
        self.completer.activated.connect(self.add)
        self.entry.returnPressed.connect(self._add_typed)
        row.addWidget(self.entry, 1)
        self.create_button = PushButton(FluentIcon.ADD, tr("Create variable"), self)
        row.addWidget(self.create_button)
        layout.addLayout(row)
        self._refresh()

    def _add_typed(self):
        self.add(self.entry.text().strip())

    def add_created(self, key: str):
        if key not in self.available:
            self.available = (*self.available, key)
        self.add(key)

    def add(self, key: str):
        if key in self.available and key not in self.selected:
            self.selected.append(key)
            self.entry.clear()
            self._refresh()

    def _remove(self, key: str):
        self.selected.remove(key)
        self._refresh()

    def _refresh(self):
        while self.chips.count():
            if (widget := self.chips.takeAt(0)) is not None:
                widget.hide()
                widget.deleteLater()
        for key in self.selected:
            chip = PushButton(f"{key}  ×", self)
            chip.setAccessibleName(tr("Remove variable {name}", name=key))
            chip.clicked.connect(lambda _, name=key: self._remove(name))
            self.chips.addWidget(chip)
        self.model.setStringList([key for key in self.available if key not in self.selected])


def variable_reference(name: str, profile: ShellProfile) -> str:
    if profile.family is Shell.CMD:
        if not any(char in name for char in "%\r\n"):
            return f"%{name}%"
    elif profile.family is Shell.POWERSHELL:
        if re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9]*", name):
            return f"$env:{name}"
        if not any(char in name for char in "\r\n"):
            escaped = name.replace("\x60", "\x60\x60").replace("}", "\x60}")
            return f"${{env:{escaped}}}"
    elif re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9]*", name):
        if Path(profile.executable).stem.lower() == "fish":
            return f"${name}"
        return f"${{{name}}}"
    raise ValueError(tr("This variable name cannot be inserted for the selected shell."))


class ShellCommandInput(PlainTextEdit):
    def __init__(
        self,
        parent: QWidget,
        variables: PassedVariables,
        profile: Callable[[], ShellProfile | None],
        show_error: Callable[[str], None],
    ):
        super().__init__(parent)
        self.variables = variables
        self.profile = profile
        self.show_error = show_error
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        font.setPointSize(15)
        self.setFont(font)
        self.setMinimumHeight(155)
        self.highlighter = ArgumentHighlighter(self.document())
        qconfig.themeChanged.connect(self.highlighter.rehighlight)

    def contextMenuEvent(self, e):
        menu = RoundMenu(parent=self)
        cursor = self.textCursor()
        if e.reason() == e.Reason.Mouse:
            clicked = self.cursorForPosition(e.pos())
            if not cursor.hasSelection() or not (
                cursor.selectionStart() <= clicked.position() <= cursor.selectionEnd()
            ):
                self.setTextCursor(clicked)
        for label, icon, slot, enabled in (
            ("Cut", FluentIcon.CUT, self.cut, self.textCursor().hasSelection()),
            ("Copy", FluentIcon.COPY, self.copy, self.textCursor().hasSelection()),
            ("Paste", FluentIcon.PASTE, self.paste, self.canPaste()),
            ("Select all", FluentIcon.CHECKBOX, self.selectAll, not self.document().isEmpty()),
        ):
            action = Action(icon, tr(label), menu)
            action.setEnabled(enabled)
            action.triggered.connect(slot)
            menu.addAction(action)
        menu.addSeparator()
        insert = Action(FluentIcon.ADD, tr("Insert variable"), menu)
        insert.setEnabled(self.profile() is not None)
        insert.triggered.connect(self._choose_variable)
        menu.addAction(insert)
        menu.exec(e.globalPos())

    def _choose_variable(self):
        profile = self.profile()
        if profile is None:
            return
        cursor = self.textCursor()
        dialog = VariablePicker(self.variables.available, self.variables.selected, self.window())
        if dialog.exec() and dialog.selected is not None:
            try:
                reference = variable_reference(dialog.selected, profile)
            except ValueError as error:
                self.show_error(str(error))
                return
            cursor.insertText(reference)
            self.setTextCursor(cursor)
            self.show_error("")
