"""Build manual and automatic scripts in a guided Fluent dialog."""

from dataclasses import replace
from pathlib import Path
from uuid import uuid4

from pylizlib.core.os.snap import Snapshot
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFormLayout, QHBoxLayout, QStackedWidget, QVBoxLayout, QWidget
from qfluentwidgets import (
    BodyLabel,
    CheckBox,
    ComboBox,
    LineEdit,
    ListWidget,
    PlainTextEdit,
    PushButton,
)

from snappy.application.i18n import tr
from snappy.model.script_management.domain import (
    LIVE_SNAPSHOT_TRIGGERS,
    CreateBackup,
    ReplaceText,
    RunCommands,
    Script,
    ScriptConfiguration,
    Trigger,
)
from snappy.model.script_management.storage import validate_configuration
from snappy.view.script_management.editors import CommandEditor, ScriptDialog, path_picker

TRIGGER_NAMES = {
    Trigger.SNAPSHOT_INSTALLED: "Snapshot installed",
    Trigger.SNAPSHOT_CREATED: "Snapshot created",
    Trigger.SNAPSHOT_EDITED: "Snapshot modified",
    Trigger.SNAPSHOT_DELETED: "Snapshot deleted",
    Trigger.BACKUP_CREATED: "Manual backup created",
    Trigger.BACKUP_DELETED: "Manual backup deleted",
}


def action_name(script: Script) -> str:
    if isinstance(script.action, ReplaceText):
        return tr("Replace text in a file")
    if isinstance(script.action, CreateBackup):
        return tr("Create snapshot backup")
    return tr("Shell commands")


class CommandSequence(QWidget):
    """Select existing commands and arrange them in execution order."""

    def __init__(self, config: ScriptConfiguration, parent: QWidget):
        super().__init__(parent)
        self.config = config
        self.editor_parent = parent
        self.ids: list[str] = []
        self.available = ComboBox(self)
        self.list = ListWidget(self)
        self.list.setFixedHeight(110)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.available)
        layout.addWidget(self.list)
        buttons = QHBoxLayout()
        for label, slot in (
            (tr("Add"), self._add),
            (tr("Remove"), self._remove),
            (tr("Move up"), lambda: self._move(-1)),
            (tr("Move down"), lambda: self._move(1)),
            (tr("New command"), self._create),
        ):
            button = PushButton(label, self)
            button.clicked.connect(slot)
            buttons.addWidget(button)
        layout.addLayout(buttons)
        self.reload()

    def reload(self, row: int = -1):
        self.available.clear()
        labels = {command.id: command.name for command in self.config.commands}
        for key, name in labels.items():
            self.available.addItem(name, userData=key)
        self.list.clear()
        for command_id in self.ids:
            self.list.addItem(labels[command_id])
        self.list.setCurrentRow(row)

    def _add(self):
        if command_id := self.available.currentData():
            self.ids.append(command_id)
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
        dialog = CommandEditor(self.editor_parent, self.config.variables)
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


class ScriptWizard(ScriptDialog):
    def __init__(
        self,
        config: ScriptConfiguration,
        catalogue_path: Path,
        snapshots: list[Snapshot],
        parent: QWidget,
        script: Script | None = None,
    ):
        super().__init__(tr("Edit script") if script else tr("Create script"), parent)
        self.config = config
        self.original = script
        self.script_id = script.id if script else uuid4().hex
        self.catalogue_path = catalogue_path
        self.snapshots = {snapshot.id: snapshot for snapshot in snapshots}
        self.result_config: ScriptConfiguration | None = None
        self.stack = QStackedWidget(self)
        self.viewLayout.insertWidget(self.viewLayout.count() - 1, self.stack)
        self.back = PushButton(tr("Back"), self)
        self.buttonLayout.insertWidget(0, self.back)
        self.back.clicked.connect(lambda: self._show_step(self.stack.currentIndex() - 1))

        self.name = LineEdit(self)
        self.kind = ComboBox(self)
        self.kind.addItem(tr("Internal script"), userData=False)
        self.kind.addItem(tr("Custom script"), userData=True)
        self.enabled = CheckBox(tr("Enabled"), self)
        self.enabled.setChecked(True)
        identity = self._page()
        identity.addRow(tr("Name"), self.name)
        identity.addRow(tr("Script type"), self.kind)
        identity.addRow(self.enabled)

        self.mode = ComboBox(self)
        self.trigger = ComboBox(self)
        for event, name in TRIGGER_NAMES.items():
            self.trigger.addItem(tr(name), userData=event.value)
        self.scope = CheckBox(tr("Current catalogue only"), self)
        self.scope.setChecked(True)
        self.filter = self._snapshot_picker(tr("Any snapshot"))
        mode = self._page()
        mode.addRow(tr("Run"), self.mode)
        mode.addRow(tr("Trigger"), self.trigger)
        mode.addRow(self.scope)
        mode.addRow(tr("Snapshot filter"), self.filter)

        self.action = ComboBox(self)
        self.inputs = QStackedWidget(self)
        self.details = self._page()
        self.details.addRow(tr("Action"), self.action)
        self.details.addRow(self.inputs)
        self._build_action_pages()

        self.summary = BodyLabel("", self)
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        self.summary.setWordWrap(True)
        self._page().addRow(self.summary)

        self.kind.currentIndexChanged.connect(self._configure_mode)
        self.mode.currentIndexChanged.connect(self._configure_actions)
        self.trigger.currentIndexChanged.connect(self._configure_actions)
        self.filter.currentIndexChanged.connect(self._update_folders)
        self.action.currentIndexChanged.connect(self._show_action)
        self._configure_mode()
        if script is not None:
            self._load_script(script)
        self._show_step(0)

    def _page(self):
        page = QWidget(self.stack)
        layout = QFormLayout(page)
        layout.setContentsMargins(0, 8, 0, 8)
        self.stack.addWidget(page)
        return layout

    def _snapshot_picker(self, placeholder: str | None = None) -> ComboBox:
        box = ComboBox(self)
        if placeholder is not None:
            box.addItem(placeholder, userData="")
        for snapshot in self.snapshots.values():
            box.addItem(f"{snapshot.name} [{snapshot.id}]", userData=snapshot.id)
        return box

    def _build_action_pages(self):
        text = QWidget(self)
        form = QFormLayout(text)
        self.file = LineEdit(self)
        self.file_picker = path_picker(self.file, self)
        self.folder = ComboBox(self)
        self.relative = LineEdit(self)
        self.find_text = PlainTextEdit(self)
        self.replacement = PlainTextEdit(self)
        self.find_text.setFixedHeight(65)
        self.replacement.setFixedHeight(65)
        form.addRow(tr("Local file"), self.file_picker)
        form.addRow(tr("Associated folder"), self.folder)
        form.addRow(tr("Relative file"), self.relative)
        form.addRow(tr("Text to find"), self.find_text)
        form.addRow(tr("Replacement"), self.replacement)
        self.inputs.addWidget(text)
        self.text_form = form

        backup = QWidget(self)
        form = QFormLayout(backup)
        self.backup_snapshot = self._snapshot_picker()
        self.backup_type = ComboBox(self)
        self.backup_type.addItem(tr("Stored snapshot"), userData=False)
        self.backup_type.addItem(tr("Local folders"), userData=True)
        form.addRow(tr("Snapshot"), self.backup_snapshot)
        form.addRow(tr("Backup source"), self.backup_type)
        self.inputs.addWidget(backup)

        shell = QWidget(self)
        form = QFormLayout(shell)
        self.sequence = CommandSequence(self.config, self)
        self.directory = LineEdit(self)
        self.directory.setPlaceholderText(tr("Snappy Scripts folder"))
        form.addRow(self.sequence)
        form.addRow(tr("Working directory"), path_picker(self.directory, self, directory=True))
        self.inputs.addWidget(shell)

    def _configure_mode(self):
        previous = self.mode.currentData()
        self.mode.clear()
        self.mode.addItem(tr("Manually"), userData=False)
        self.mode.addItem(tr("On trigger"), userData=True)
        custom = bool(self.kind.currentData())
        if custom:
            self.mode.setItemEnabled(1, False)
        elif previous:
            self.mode.setCurrentIndex(1)
        self._configure_actions()

    def _current_trigger(self) -> Trigger | None:
        return Trigger(self.trigger.currentData()) if self.mode.currentData() else None

    def _configure_actions(self):
        trigger = self._current_trigger()
        previous = self.action.currentData()
        self.trigger.setEnabled(trigger is not None)
        self.scope.setEnabled(trigger is not None)
        self.filter.setEnabled(trigger is not None)
        self.action.clear()
        if self.kind.currentData():
            self.action.addItem(tr("Shell commands"), userData=2)
        else:
            if trigger in (None, Trigger.SNAPSHOT_INSTALLED):
                self.action.addItem(tr("Replace text in a file"), userData=0)
            self.action.addItem(tr("Create snapshot backup"), userData=1)
        index = self.action.findData(previous)
        if index >= 0:
            self.action.setCurrentIndex(index)

        selected = self.backup_snapshot.currentData()
        self.backup_snapshot.clear()
        if trigger in LIVE_SNAPSHOT_TRIGGERS:
            self.backup_snapshot.addItem(tr("Snapshot from the trigger"), userData="")
        for snapshot in self.snapshots.values():
            self.backup_snapshot.addItem(f"{snapshot.name} [{snapshot.id}]", userData=snapshot.id)
        index = self.backup_snapshot.findData(selected)
        if index >= 0:
            self.backup_snapshot.setCurrentIndex(index)
        self._show_action()

    def _show_action(self):
        page = self.action.currentData()
        if page is None:
            return
        automatic = self._current_trigger() is not None
        self.inputs.setCurrentIndex(page)
        self.text_form.setRowVisible(self.file_picker, not automatic)
        self.text_form.setRowVisible(self.folder, automatic)
        self.text_form.setRowVisible(self.relative, automatic)
        self._update_folders()

    def _update_folders(self):
        selected = self.folder.currentData()
        self.folder.clear()
        snapshot = self.snapshots.get(self.filter.currentData())
        if snapshot is not None:
            for association in snapshot.directories:
                self.folder.addItem(str(association.original_path), userData=association.folder_id)
        index = self.folder.findData(selected)
        if index >= 0:
            self.folder.setCurrentIndex(index)

    def _load_script(self, script: Script):
        self.name.setText(script.name)
        self.enabled.setChecked(script.enabled)
        self.kind.setCurrentIndex(int(isinstance(script.action, RunCommands)))
        self.mode.setCurrentIndex(int(script.trigger is not None))
        if script.trigger is not None:
            self.trigger.setCurrentIndex(self.trigger.findData(script.trigger.value))
        self.scope.setChecked(bool(script.catalogue_path))
        if script.snapshot_id and self.filter.findData(script.snapshot_id) < 0:
            self.filter.addItem(script.snapshot_id, userData=script.snapshot_id)
        self.filter.setCurrentIndex(self.filter.findData(script.snapshot_id))
        action = script.action
        if isinstance(action, ReplaceText):
            self.action.setCurrentIndex(self.action.findData(0))
            self.find_text.setPlainText(action.find)
            self.replacement.setPlainText(action.replacement)
            if script.trigger is None:
                self.file.setText(action.path)
            else:
                self.relative.setText(action.path)
                if self.folder.findData(action.folder_id) < 0:
                    self.folder.addItem(action.folder_id, userData=action.folder_id)
                self.folder.setCurrentIndex(self.folder.findData(action.folder_id))
        elif isinstance(action, CreateBackup):
            self.action.setCurrentIndex(self.action.findData(1))
            if action.snapshot_id and self.backup_snapshot.findData(action.snapshot_id) < 0:
                self.backup_snapshot.addItem(action.snapshot_id, userData=action.snapshot_id)
            self.backup_snapshot.setCurrentIndex(self.backup_snapshot.findData(action.snapshot_id))
            self.backup_type.setCurrentIndex(int(action.local))
        else:
            self.sequence.ids = list(action.command_ids)
            self.sequence.reload()
            self.directory.setText(action.working_directory)

    def _make_script(self) -> Script:
        trigger = self._current_trigger()
        page = self.action.currentData()
        if page == 0:
            action = ReplaceText(
                self.relative.text().strip() if trigger else self.file.text().strip(),
                self.find_text.toPlainText(),
                self.replacement.toPlainText(),
                (self.folder.currentData() or "") if trigger else "",
            )
        elif page == 1:
            action = CreateBackup(
                self.backup_snapshot.currentData() or "", bool(self.backup_type.currentData())
            )
        else:
            action = RunCommands(tuple(self.sequence.ids), self.directory.text().strip())
        scoped = (
            trigger is not None and (self.scope.isChecked() or bool(self.filter.currentData()))
        ) or (isinstance(action, CreateBackup) and bool(action.snapshot_id))
        original_path = self.original.catalogue_path if self.original is not None else ""
        return Script(
            self.script_id,
            self.name.text().strip(),
            action,
            trigger,
            self.enabled.isChecked(),
            (original_path or str(self.catalogue_path)) if scoped else "",
            (self.filter.currentData() or "") if trigger else "",
        )

    def _show_step(self, step: int):
        self.stack.setCurrentIndex(step)
        self.back.setVisible(step > 0)
        self.yesButton.setText(tr("Save") if step == 3 else tr("Next"))
        self.show_error("")

    def validate(self) -> bool:
        step = self.stack.currentIndex()
        if step == 0 and not self.name.text().strip():
            self.show_error(tr("Enter a script name."))
            return False
        if step < 2:
            self._show_step(step + 1)
            return False
        script = self._make_script()
        config = self.sequence.config
        scripts = tuple(script if item.id == script.id else item for item in config.scripts)
        if self.original is None:
            scripts = (*scripts, script)
        candidate = replace(config, scripts=scripts)
        try:
            validate_configuration(candidate)
        except ValueError as error:
            self.show_error(str(error))
            return False
        if step == 2:
            mode = tr(TRIGGER_NAMES[script.trigger]) if script.trigger else tr("Manually")
            detail = self._summary_detail(script)
            self.summary.setText(
                "\n".join(filter(None, (script.name, mode, action_name(script), detail)))
            )
            self._show_step(3)
            return False
        self.result_config = candidate
        return True

    def _summary_detail(self, script: Script) -> str:
        action = script.action
        if isinstance(action, ReplaceText):
            return " / ".join(
                filter(None, (self.folder.currentText() if script.trigger else "", action.path))
            )
        if isinstance(action, CreateBackup):
            return f"{self.backup_snapshot.currentText()} · {self.backup_type.currentText()}"
        return "\n".join(
            self.sequence.list.item(i).text() for i in range(self.sequence.list.count())
        )
