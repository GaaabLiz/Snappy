"""Dialog for composing and configuring a shell command."""

import re
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from uuid import uuid4

from pylizlib.qt.processes import supports_shell_profile
from pylizlib.qtfw.ui.forms import DefinitionsDialog, FormDialog, field, paragraph
from PySide6.QtCore import (
    QProcessEnvironment,
    QRectF,
    QSortFilterProxyModel,
    QStringListModel,
    Qt,
)
from PySide6.QtGui import (
    QFont,
    QFontMetrics,
    QPalette,
    QStandardItem,
    QStandardItemModel,
    QSyntaxHighlighter,
    QTextCharFormat,
)
from PySide6.QtWidgets import (
    QCompleter,
    QHBoxLayout,
    QStackedWidget,
    QStyle,
    QStyleOptionButton,
    QStylePainter,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    Action,
    CheckBox,
    ComboBox,
    FlowLayout,
    FluentIcon,
    LineEdit,
    ListView,
    PlainTextEdit,
    PushButton,
    RoundMenu,
    SearchLineEdit,
    SegmentedWidget,
    SimpleCardWidget,
    SingleDirectionScrollArea,
    SpinBox,
    isDarkTheme,
    qconfig,
)

from snappy.application.app import AppSettings
from snappy.application.i18n import tr
from snappy.application.palette import AppColor
from snappy.domain.scripts import Command, Shell, ShellProfile, Variable
from snappy.model.script_management.shells import shell_profiles
from snappy.view.common.script_font import script_text_font
from snappy.view.scripts_variables import VariableEditor


class ShellComboBox(ComboBox):
    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setMinimumHeight(46)

    def paintEvent(self, e):
        profile = self.currentData()
        if not isinstance(profile, ShellProfile):
            super().paintEvent(e)
            return
        painter = QStylePainter(self)
        option = QStyleOptionButton()
        self.initStyleOption(option)
        option.text = ""
        painter.drawControl(QStyle.ControlElement.CE_PushButton, option)
        pen = self.palette().color(QPalette.ColorRole.ButtonText)
        FluentIcon.COMMAND_PROMPT.render(painter, QRectF(13, (self.height() - 15) / 2, 15, 15))
        FluentIcon.ARROW_DOWN.render(
            painter, QRectF(self.width() - 24, self.height() / 2 - 5, 10, 10)
        )
        painter.setPen(pen)
        name_font = QFont(self.font())
        name_font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(name_font)
        metrics = QFontMetrics(name_font)
        name = metrics.elidedText(
            profile.name, Qt.TextElideMode.ElideRight, max(0, self.width() - 74)
        )
        x = 36
        baseline = (self.height() + metrics.ascent() - metrics.descent()) // 2
        painter.drawText(x, baseline, name)
        x += metrics.horizontalAdvance(name) + 9
        pen.setAlpha(170 if isDarkTheme() else 160)
        painter.setPen(pen)
        painter.setFont(self.font())
        path = painter.fontMetrics().elidedText(
            profile.executable, Qt.TextElideMode.ElideMiddle, max(0, self.width() - x - 34)
        )
        painter.drawText(x, baseline, path)


class VariablePicker(FormDialog):
    """Search and select a Snappy or system environment variable."""

    def __init__(self, available: Iterable[str], passed: Iterable[str], parent: QWidget):
        super().__init__(tr("Insert variable"), parent, translate=tr)
        self.yesButton.setText(tr("Insert"))
        self.yesButton.setEnabled(False)
        self.selected: str | None = None

        self.tabs = SegmentedWidget(self)
        self.search = SearchLineEdit(self)
        self.search.setPlaceholderText(tr("Filter options…"))
        self.pages = QStackedWidget(self)
        self.pages.setMinimumHeight(245)
        self.filters: list[QSortFilterProxyModel] = []
        form = self.form()
        form.addRow(self.tabs)
        form.addRow(self.search)
        form.addRow(self.pages)

        passed_keys = set(passed)
        snappy = [(f"SNAPPY_VAR_{key}", key in passed_keys) for key in available]
        system = sorted(
            (
                key
                for key in QProcessEnvironment.systemEnvironment().keys()
                if not key.upper().startswith("SNAPPY_VAR_")
            ),
            key=str.casefold,
        )
        self._add_tab("snappy", tr("Snappy variables"), snappy)
        self._add_tab("system", tr("System environment"), [(key, None) for key in system])
        self.tabs.setCurrentItem("snappy")
        self.search.textChanged.connect(self._filter)
        self.search.returnPressed.connect(self.yesButton.click)
        self.pages.currentChanged.connect(self._update_selection)

    def _add_tab(self, key: str, title: str, entries: Iterable[tuple[str, bool | None]]):
        view = ListView(self.pages)
        model = QStandardItemModel(view)
        for name, passed in entries:
            item = QStandardItem(name)
            item.setEditable(False)
            if passed is not None:
                color = AppColor.SUCCESS.color() if passed else AppColor.ERROR.color()
                icon = FluentIcon.ACCEPT if passed else FluentIcon.CLOSE
                item.setIcon(icon.icon(color=color))
                status = tr("Passed to the command") if passed else tr("Not passed to the command")
                item.setToolTip(status)
                item.setAccessibleDescription(status)
            model.appendRow(item)

        filtered = QSortFilterProxyModel(view)
        filtered.setSourceModel(model)
        filtered.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        view.setModel(filtered)
        self.filters.append(filtered)
        self.pages.addWidget(view)
        view.selectionModel().currentChanged.connect(self._update_selection)
        view.doubleClicked.connect(lambda _: self.yesButton.click())
        self.tabs.addItem(
            key, title, onClick=lambda _checked=False: self.pages.setCurrentWidget(view)
        )

    def _filter(self, value: str):
        for index, filtered in enumerate(self.filters):
            filtered.setFilterFixedString(value)
            view = self.pages.widget(index)
            if isinstance(view, ListView):
                view.setCurrentIndex(filtered.index(0, 0))
        self._update_selection()

    def _update_selection(self, *_):
        view = self.pages.currentWidget()
        self.yesButton.setEnabled(isinstance(view, ListView) and view.currentIndex().isValid())

    def validate(self) -> bool:
        view = self.pages.currentWidget()
        if not isinstance(view, ListView) or not view.currentIndex().isValid():
            return False
        self.selected = view.currentIndex().data()
        return True


class CommandEditor(FormDialog):
    def __init__(
        self,
        parent: QWidget,
        variables: Sequence[Variable],
        command: Command | None = None,
        *,
        save_variable: Callable[[Variable], None] | None = None,
    ):
        super().__init__(
            tr("Edit shell command") if command else tr("Create shell command"),
            parent,
            translate=tr,
        )
        self.widget.setFixedSize(
            min(740, max(460, parent.width() - 48)),
            min(740, max(480, parent.height() - 48)),
        )
        self.command_id = command.id if command is not None else uuid4().hex

        scroll = SingleDirectionScrollArea(self)
        scroll.setWidgetResizable(True)
        page = QWidget(scroll)
        body = QVBoxLayout(page)
        body.setContentsMargins(0, 0, 12, 0)
        body.setSpacing(12)
        scroll.setWidget(page)
        scroll.enableTransparentBackground()
        page.setObjectName("shellCommandFields")
        page.setStyleSheet("QWidget#shellCommandFields { background: transparent; }")
        scroll.viewport().setAutoFillBackground(False)
        page.setAutoFillBackground(False)
        self.viewLayout.insertWidget(self.viewLayout.count() - 1, scroll, 1)

        self.name = LineEdit(page)
        field(body, tr("Name"), self.name)
        self.shell = ShellComboBox(page)
        profiles = shell_profiles()
        selected = 0 if profiles else -1
        if command is not None:
            selected = next(
                (
                    i
                    for i, profile in enumerate(profiles)
                    if (profile.executable, profile.family) == (command.executable, command.shell)
                ),
                len(profiles),
            )
            if selected == len(profiles):
                profiles.append(ShellProfile(tr("Saved shell"), command.executable, command.shell))
        for profile in profiles:
            self.shell.addItem(
                f"{profile.name}  ·  {profile.executable}",
                icon=FluentIcon.COMMAND_PROMPT,
                userData=profile,
            )
        self.shell.setCurrentIndex(selected)
        self.shell.setEnabled(bool(profiles))
        field(body, tr("Shell"), self.shell)
        if not profiles:
            body.addWidget(paragraph(tr("Add a shell in Scripts settings to continue."), page))

        self.variables = PassedVariables(
            (variable.key for variable in variables), command.variables if command else (), page
        )
        self.save_variable = save_variable
        self.variables.create_button.setEnabled(save_variable is not None)
        self.variables.create_button.clicked.connect(self._create_variable)
        self.text = ShellCommandInput(page, self.variables, self._profile, self.show_error)
        field(body, tr("Command"), self.text)
        field(body, tr("Variables to pass"), self.variables)
        self.execution_mode = ComboBox(page)
        self.execution_mode.addItem(tr("In background"), userData=False)
        self.execution_mode.addItem(tr("Interactive terminal"), userData=True)
        field(body, tr("Execution mode"), self.execution_mode)
        self.load_profile = CheckBox(tr("Load the shell profile"), page)
        field(body, tr("Shell startup"), self.load_profile)
        self.shell.currentIndexChanged.connect(self._refresh_profile_option)
        self._refresh_profile_option()

        self.output_encoding = LineEdit(page)
        self.output_encoding.setPlaceholderText(tr("Automatic, or enter a text encoding"))
        field(body, tr("Output encoding"), self.output_encoding)
        self.timeout = SpinBox(page)
        self.timeout.setFixedWidth(130)
        self.timeout.setRange(1, 86_400)
        self.timeout.setValue(60)
        field(body, tr("Timeout (seconds)"), self.timeout)

        if command is not None:
            self.name.setText(command.name)
            self.text.setPlainText(command.text)
            self.timeout.setValue(command.timeout_seconds)
            self.execution_mode.setCurrentIndex(int(command.interactive))
            self.output_encoding.setText(command.output_encoding)
            self.load_profile.setChecked(command.load_profile and self.load_profile.isEnabled())

    def _create_variable(self):
        if self.save_variable is None:
            return
        dialog = VariableEditor(self)
        dialog.key.setText(self.variables.entry.text().strip())
        while dialog.exec():
            variable = dialog.get_variable()
            try:
                self.save_variable(variable)
            except (ValueError, OSError) as error:
                dialog.show_error(str(error))
                continue
            self.variables.add_created(variable.key)
            return

    def _refresh_profile_option(self):
        profile = self._profile()
        supported = profile is not None and supports_shell_profile(
            profile.executable, profile.family
        )
        self.load_profile.setEnabled(supported)
        if not supported:
            self.load_profile.setChecked(False)
        self.load_profile.setToolTip(
            tr("Load the startup files supported by this shell.")
            if supported
            else tr("The selected shell does not support loading a startup profile.")
        )

    def _profile(self) -> ShellProfile | None:
        return self.shell.currentData()

    def validate(self) -> bool:
        for missing, message, widget in (
            (not self.name.text().strip(), tr("Enter a command name."), self.name),
            (self._profile() is None, tr("Choose a shell."), self.shell),
            (not self.text.toPlainText().strip(), tr("Enter the shell command."), self.text),
        ):
            if missing:
                self.show_error(message)
                widget.setFocus()
                return False
        return True

    def get_command(self) -> Command:
        profile = self._profile()
        assert profile is not None
        return Command(
            self.command_id,
            self.name.text().strip(),
            profile.family,
            profile.executable,
            self.text.toPlainText(),
            tuple(self.variables.selected),
            self.timeout.value(),
            self.output_encoding.text().strip(),
            self.load_profile.isChecked(),
            bool(self.execution_mode.currentData()),
        )


class ArgumentHighlighter(QSyntaxHighlighter):
    @staticmethod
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

    def highlightBlock(self, text: str):
        style = QTextCharFormat()
        style.setBackground(AppColor.COMMAND_ARGUMENT.color())
        for offset, length in self._argument_spans(text):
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


class ShellCommandInput(PlainTextEdit):
    @staticmethod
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
        AppSettings.script_font_size.valueChanged.connect(self._update_font)
        self._update_font()
        self.setMinimumHeight(155)
        self.highlighter = ArgumentHighlighter(self.document())
        qconfig.themeChanged.connect(self.highlighter.rehighlight)

    def _update_font(self):
        self.setFont(script_text_font())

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
                reference = self.variable_reference(dialog.selected, profile)
            except ValueError as error:
                self.show_error(str(error))
                return
            cursor.insertText(reference)
            self.setTextCursor(cursor)
            self.show_error("")


class CommandsDialog(DefinitionsDialog[Command]):
    def __init__(self, parent, items, edit, validate):
        super().__init__(
            tr("Manage commands"),
            parent,
            items,
            lambda item: item.name,
            edit,
            validate,
            translate=tr,
        )
