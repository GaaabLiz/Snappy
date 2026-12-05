"""Dialog for composing and configuring a shell command."""

from collections.abc import Callable, Sequence
from uuid import uuid4

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QFont, QFontMetrics, QPalette
from PySide6.QtWidgets import QStyle, QStyleOptionButton, QStylePainter, QVBoxLayout, QWidget
from qfluentwidgets import (
    ComboBox,
    FluentIcon,
    LineEdit,
    SingleDirectionScrollArea,
    SpinBox,
    isDarkTheme,
)

from snappy.application.i18n import tr
from snappy.model.script_management.domain import Command, Variable
from snappy.model.script_management.shells import ShellProfile, shell_profiles
from snappy.view.script_management.command_input import PassedVariables, ShellCommandInput
from snappy.view.script_management.editors import ScriptDialog, VariableEditor, field, paragraph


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


class CommandEditor(ScriptDialog):
    def __init__(
        self,
        parent: QWidget,
        variables: Sequence[Variable],
        command: Command | None = None,
        *,
        save_variable: Callable[[Variable], None] | None = None,
    ):
        super().__init__(
            tr("Edit shell command") if command else tr("Create shell command"), parent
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
            self.output_encoding.setText(command.output_encoding)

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
        )
