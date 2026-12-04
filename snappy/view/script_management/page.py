"""Script list and execution output surfaces."""

from collections.abc import Sequence

from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QTableWidgetItem, QWidget
from qfluentwidgets import (
    Action,
    BodyLabel,
    CommandBar,
    FluentIcon,
    PlainTextEdit,
    RoundMenu,
    TransparentDropDownPushButton,
)

from snappy.application.i18n import tr
from snappy.model.script_management.domain import RunRecord, Script
from snappy.view.script_management.editors import ScriptDialog
from snappy.view.script_management.wizard import TRIGGER_NAMES, action_name
from snappy.view.util.frame import SnappyQFrame
from snappy.view.util.table import SnappyTableWidget


class ScriptsPage(SnappyQFrame):
    def __init__(self):
        super().__init__(tr("Scripts"), subtitle=tr("Manage local scripts, commands and triggers."))
        self.install_label_title()
        bar = CommandBar(self)
        self.create_action = Action(FluentIcon.ADD, tr("Create script"), self)
        self.variables = Action(FluentIcon.EDIT, tr("Manage variables"), self)
        self.commands = Action(FluentIcon.COMMAND_PROMPT, tr("Manage commands"), self)
        for action in (self.create_action, self.variables, self.commands):
            bar.addAction(action)

        menu = RoundMenu(parent=self)
        self.history = Action(FluentIcon.HISTORY, tr("Execution history"), self)
        self.triggers = Action(FluentIcon.MENU, tr("Trigger list"), self)
        menu.addActions([self.history, self.triggers])
        view = TransparentDropDownPushButton(tr("View"), self, FluentIcon.VIEW)
        view.setMenu(menu)
        bar.addWidget(view)

        bar.addSeparator()
        self.run = Action(FluentIcon.PLAY, tr("Run script"), self)
        self.edit = Action(FluentIcon.EDIT, tr("Edit"), self)
        self.remove = Action(FluentIcon.DELETE, tr("Remove"), self)
        for action in (self.run, self.edit, self.remove):
            bar.addAction(action)

        self.table = SnappyTableWidget(self, column_weights=(0.32, 0.26, 0.27, 0.15))
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels([tr("Name"), tr("Action"), tr("Run"), tr("Status")])
        self.master_layout.addWidget(bar)
        self.master_layout.addWidget(self.table, 1)
        self.output_label = BodyLabel("", self)
        self.output_label.setTextFormat(Qt.TextFormat.PlainText)
        self.output = PlainTextEdit(self)
        self.output.setReadOnly(True)
        self.output.document().setMaximumBlockCount(500)
        self.output.setFixedHeight(160)
        self.output_label.hide()
        self.output.hide()
        self.master_layout.addWidget(self.output_label)
        self.master_layout.addWidget(self.output)

    def update_scripts(self, scripts: Sequence[Script]):
        self.table.setRowCount(len(scripts))
        for index, script in enumerate(scripts):
            values = (
                script.name,
                action_name(script),
                tr(TRIGGER_NAMES[script.trigger]) if script.trigger else tr("Manually"),
                tr("Enabled") if script.enabled else tr("Disabled"),
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                self.table.setItem(index, column, item)
        self.table.clearSelection()
        self.table.setCurrentCell(-1, -1)

    def begin_output(self, name: str):
        self.output.clear()
        self.output_label.setText(tr("Running “{name}”…", name=name))
        self.output_label.show()
        self.output.show()

    def append_output(self, chunk: str):
        self.output.moveCursor(QTextCursor.MoveOperation.End)
        self.output.insertPlainText(chunk)
        self.output.ensureCursorVisible()

    def finish_output(self, run: RunRecord):
        self.output_label.setText(tr("Script completed") if run.success else tr("Script failed"))
        if run.reason:
            self.append_output("\n" + run.reason)


def show_table(parent: QWidget, title: str, headers: list[str], rows: Sequence[Sequence[str]]):
    dialog = ScriptDialog(title, parent)
    dialog.widget.setMinimumWidth(min(850, max(530, parent.width() - 50)))
    table = SnappyTableWidget(dialog, column_weights=(1,) * len(headers))
    table.setColumnCount(len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setRowCount(len(rows))
    table.setMinimumHeight(285)
    for row, values in enumerate(rows):
        for column, value in enumerate(values):
            item = QTableWidgetItem(value)
            item.setData(Qt.ItemDataRole.ToolTipRole, value)
            table.setItem(row, column, item)
    dialog.form().addRow(table)
    dialog.yesButton.hide()
    dialog.cancelButton.setText(tr("Close"))
    dialog.exec()
