"""Script list and execution output surfaces."""

from collections.abc import Sequence
from pathlib import Path

from pylizlib.core.os.snap import Snapshot
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QTableWidgetItem, QVBoxLayout, QWidget
from qfluentwidgets import (
    Action,
    BodyLabel,
    CaptionLabel,
    CommandBar,
    FluentIcon,
    PlainTextEdit,
    RoundMenu,
    SimpleCardWidget,
    SubtitleLabel,
    TransparentDropDownPushButton,
)

from snappy.application.i18n import tr
from snappy.model.script_management.domain import RunRecord, ScriptConfiguration
from snappy.view.script_management.editors import ScriptDialog
from snappy.view.script_management.script_card import ScriptCard
from snappy.view.util.frame import SnappyQFrame
from snappy.view.util.table import SnappyTableWidget


class ScriptsPage(SnappyQFrame):
    shown = Signal()
    run_requested = Signal(str)
    enabled_requested = Signal(str, bool)
    edit_requested = Signal(str)
    remove_requested = Signal(str)

    def __init__(self):
        super().__init__(tr("Scripts"), subtitle=tr("Manage local scripts, commands and triggers."))
        self.install_label_title()
        self.master_layout.setContentsMargins(26, 18, 26, 10)
        self.master_layout.setSpacing(12)
        self.bar = CommandBar(self)
        self.bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.create_action = Action(FluentIcon.ADD, tr("Create script"), self)
        self.variables = Action(FluentIcon.EDIT, tr("Manage variables"), self)
        self.commands = Action(FluentIcon.COMMAND_PROMPT, tr("Manage commands"), self)
        self.bar.addActions([self.create_action, self.variables, self.commands])

        menu = RoundMenu(parent=self)
        self.history = Action(FluentIcon.HISTORY, tr("Execution history"), self)
        self.triggers = Action(FluentIcon.MENU, tr("Trigger list"), self)
        menu.addActions([self.history, self.triggers])
        view = TransparentDropDownPushButton(tr("View"), self, FluentIcon.VIEW)
        view.setMenu(menu)
        self.bar.addWidget(view)
        self.master_layout.addWidget(self.bar)

        self.output_card = SimpleCardWidget(self)
        self.output_card.setBorderRadius(8)
        output_layout = QVBoxLayout(self.output_card)
        output_layout.setContentsMargins(14, 10, 14, 12)
        self.output_label = BodyLabel("", self.output_card)
        self.output_label.setTextFormat(Qt.TextFormat.PlainText)
        self.output = PlainTextEdit(self.output_card)
        self.output.setReadOnly(True)
        self.output.document().setMaximumBlockCount(500)
        self.output.setFixedHeight(112)
        output_layout.addWidget(self.output_label)
        output_layout.addWidget(self.output)
        self.output_card.hide()
        self.master_layout.addWidget(self.output_card)

        self.master_layout.addSpacing(10)
        self.install_scroll_on(self.master_layout)
        sections = self.get_scroll_layout()
        sections.setContentsMargins(0, 0, 12, 12)
        sections.setSpacing(20)
        sections.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.automatic = _ScriptSection(
            tr("Automatic scripts"), tr("No automatic scripts yet."), self
        )
        self.custom = _ScriptSection(tr("Manual scripts"), tr("No manual scripts yet."), self)
        sections.addWidget(self.automatic)
        sections.addWidget(self.custom)
        self.cards: dict[str, ScriptCard] = {}
        self._running = False

    def showEvent(self, e):
        super().showEvent(e)
        self.shown.emit()

    def update_scripts(
        self,
        config: ScriptConfiguration,
        catalogue_path: Path,
        snapshots: Sequence[Snapshot],
    ):
        expanded = {key for key, card in self.cards.items() if card.expand_button.isChecked()}
        self.automatic.clear()
        self.custom.clear()
        self.cards.clear()

        commands = {command.id: command.name for command in config.commands}
        by_id = {snapshot.id: snapshot for snapshot in snapshots}
        for script in config.scripts:
            section = self.automatic if script.trigger is not None else self.custom
            names = (
                by_id
                if not script.catalogue_path or Path(script.catalogue_path) == catalogue_path
                else {}
            )
            card = ScriptCard(script, commands, names, section)
            self.cards[script.id] = card
            card.run_requested.connect(self.run_requested)
            card.enabled_requested.connect(self.enabled_requested)
            card.edit_requested.connect(self.edit_requested)
            card.remove_requested.connect(self.remove_requested)
            card.expand_button.setChecked(script.id in expanded)
            card.set_running(self._running)
            section.add_card(card)

    def set_running(self, running: bool):
        self._running = running
        for card in self.cards.values():
            card.set_running(running)

    def begin_output(self, name: str):
        self.output.clear()
        self.output_label.setText(tr("Running “{name}”…", name=name))
        self.output_card.show()

    def append_output(self, chunk: str):
        self.output.moveCursor(QTextCursor.MoveOperation.End)
        self.output.insertPlainText(chunk)
        self.output.ensureCursorVisible()

    def finish_output(self, run: RunRecord):
        status = tr("Script completed") if run.success else tr("Script failed")
        self.output_label.setText(f"{status}  ·  {run.script_name}")
        if run.reason:
            self.append_output("\n" + run.reason)


class _ScriptSection(QWidget):
    def __init__(self, title: str, empty_text: str, parent: QWidget):
        super().__init__(parent)
        self.layout_root = QVBoxLayout(self)
        self.layout_root.setContentsMargins(0, 0, 0, 0)
        self.layout_root.setSpacing(8)
        self.layout_root.addWidget(SubtitleLabel(title, self))
        self.empty = CaptionLabel(empty_text, self)
        self.layout_root.addWidget(self.empty)
        self.card_layout = QVBoxLayout()
        self.card_layout.setSpacing(8)
        self.layout_root.addLayout(self.card_layout)

    def clear(self):
        while (item := self.card_layout.takeAt(0)) is not None:
            if (card := item.widget()) is not None:
                card.hide()
                card.deleteLater()
        self.empty.show()

    def add_card(self, card: ScriptCard):
        self.empty.hide()
        self.card_layout.addWidget(card)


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
