"""Editor for the order and membership of a script's reusable commands."""

from collections.abc import Callable
from dataclasses import replace

from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import CaptionLabel, FluentIcon, ListWidget, PushButton, StrongBodyLabel

from snappy.application.i18n import tr
from snappy.model.script_management.domain import ScriptConfiguration, Variable
from snappy.model.script_management.storage import validate_configuration
from snappy.view.script_management.scripts_command_editor_dialog import CommandEditor
from snappy.view.script_management.selection import ReferenceDialog


class CommandSequence(QWidget):
    """Choose, create and arrange the shell commands of a manual script."""

    def __init__(
        self,
        config: ScriptConfiguration,
        wizard: QWidget,
        parent: QWidget,
        save_variable: Callable[[Variable], None] | None = None,
    ):
        super().__init__(parent)
        self.config = config
        self.wizard = wizard
        self.save_variable = save_variable
        self.ids: list[str] = []
        self.list = ListWidget(self)
        self.list.setFixedHeight(132)
        self.empty = CaptionLabel(tr("Add commands in the order they should run."), self)
        self.empty.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(StrongBodyLabel(tr("Command sequence"), self))
        add_bar = QHBoxLayout()
        self.add = PushButton(tr("Add command"), self, FluentIcon.ADD)
        self.add.clicked.connect(self._choose)
        new = PushButton(tr("New command"), self)
        new.clicked.connect(self._create)
        add_bar.addWidget(self.add)
        add_bar.addWidget(new)
        add_bar.addStretch()
        layout.addLayout(add_bar)
        layout.addWidget(self.empty)
        layout.addWidget(self.list)

        self.reorder = QWidget(self)
        buttons = QHBoxLayout(self.reorder)
        buttons.setContentsMargins(0, 0, 0, 0)
        self.up = PushButton(tr("Move up"), self, FluentIcon.UP)
        self.down = PushButton(tr("Move down"), self, FluentIcon.DOWN)
        self.remove = PushButton(tr("Remove"), self, FluentIcon.REMOVE)
        self.up.clicked.connect(lambda: self._move(-1))
        self.down.clicked.connect(lambda: self._move(1))
        self.remove.clicked.connect(self._remove)
        buttons.addStretch()
        for button in (self.up, self.down, self.remove):
            buttons.addWidget(button)
        layout.addWidget(self.reorder)
        self.list.currentRowChanged.connect(self._update_buttons)
        self.reload()

    def reload(self, row: int = -1):
        labels = {command.id: command.name for command in self.config.commands}
        self.list.clear()
        for i, command_id in enumerate(self.ids, 1):
            self.list.addItem(f"{i}.  {labels[command_id]}")
        self.list.setCurrentRow(row)
        self.empty.setVisible(not self.ids)
        self.list.setVisible(bool(self.ids))
        self.reorder.setVisible(bool(self.ids))
        self._update_buttons()

    def _update_buttons(self):
        row = self.list.currentRow()
        self.add.setEnabled(bool(self.config.commands))
        self.up.setEnabled(row > 0)
        self.down.setEnabled(0 <= row < len(self.ids) - 1)
        self.remove.setEnabled(row >= 0)

    def _choose(self):
        dialog = ReferenceDialog(
            tr("Add command"), ((item.id, item.name) for item in self.config.commands), self.wizard
        )
        if dialog.exec() and dialog.selected is not None:
            self.ids.append(dialog.selected)
            self.reload(len(self.ids) - 1)

    def _remove(self):
        row = self.list.currentRow()
        if row >= 0:
            self.ids.pop(row)
            self.reload(min(row, len(self.ids) - 1))

    def _move(self, direction: int):
        row = self.list.currentRow()
        target = row + direction
        if row >= 0 and 0 <= target < len(self.ids):
            self.ids[row], self.ids[target] = self.ids[target], self.ids[row]
            self.reload(target)

    def _create(self):
        def save(variable: Variable):
            assert self.save_variable is not None
            self.save_variable(variable)
            self.config = replace(self.config, variables=(*self.config.variables, variable))

        dialog = CommandEditor(
            self.wizard,
            self.config.variables,
            save_variable=save if self.save_variable is not None else None,
        )
        while dialog.exec():
            command = dialog.get_command()
            candidate = replace(self.config, commands=(*self.config.commands, command))
            try:
                validate_configuration(candidate)
            except ValueError as error:
                dialog.show_error(str(error))
                continue
            self.config = candidate
            self.ids.append(command.id)
            self.reload(len(self.ids) - 1)
            return
