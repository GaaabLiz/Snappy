"""Command text highlighting and environment variable selection."""

import re
from collections.abc import Callable, Iterable
from pathlib import Path

from PySide6.QtCore import QProcessEnvironment, QStringListModel, Qt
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
from snappy.view.script_management.selection import ReferenceDialog

_TOKEN = re.compile(r"""(?:'(?:[^']*)'|"(?:(?:\\.)|[^"\\])*"|\\.|[^\s'"\\])+(?=\s|$)""")


class ArgumentHighlighter(QSyntaxHighlighter):
    def highlightBlock(self, text: str):
        style = QTextCharFormat()
        style.setBackground(QColor("#3a3836" if isDarkTheme() else "#e5e9ef"))
        offset = 0
        previous = 0
        for match in _TOKEN.finditer(text):
            offset += len(text[previous : match.start()].encode("utf-16-le")) // 2
            size = len(match.group().encode("utf-16-le")) // 2
            self.setFormat(offset, size, style)
            offset += size
            previous = match.end()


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
        self.add_button = PushButton(FluentIcon.ADD, tr("Add"), self)
        self.add_button.clicked.connect(self._add_typed)
        self.entry.textChanged.connect(self._update_add_button)
        row.addWidget(self.add_button)
        layout.addLayout(row)
        self._refresh()

    def _add_typed(self):
        self.add(self.entry.text().strip())

    def _update_add_button(self, text: str):
        self.add_button.setEnabled(
            text.strip() in self.available and text.strip() not in self.selected
        )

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
        self._update_add_button(self.entry.text())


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
        self.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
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
        names = []
        for key in self.variables.available:
            passed = key in self.variables.selected
            state = tr("Passed to the command") if passed else tr("Not passed to the command")
            name = f"SNAPPY_VAR_{key}"
            names.append((name, f"{'✓' if passed else '✕'}  {name}  ·  {state}"))
        reserved = {name for name, _ in names}
        names.extend(
            (key, f"{key}  ·  {tr('System environment')}")
            for key in sorted(QProcessEnvironment.systemEnvironment().keys(), key=str.casefold)
            if key not in reserved
        )
        dialog = ReferenceDialog(tr("Insert variable"), names, self.window())
        if dialog.exec() and dialog.selected is not None:
            try:
                reference = variable_reference(dialog.selected, profile)
            except ValueError as error:
                self.show_error(str(error))
                return
            cursor.insertText(reference)
            self.setTextCursor(cursor)
            self.show_error("")
