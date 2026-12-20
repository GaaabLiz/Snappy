"""Edit an ordered script and its related definitions in a private draft."""

from datetime import datetime, timezone

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    CheckBox,
    LineEdit,
    ListWidget,
    PrimaryPushButton,
    PushButton,
    SegmentedWidget,
    TextEdit,
)

from snappy.application.i18n import tr
from snappy.domain import script_definitions as d
from snappy.model.script_management.definition_draft import AutomationChoiceRequired
from snappy.model.script_management.definition_store import (
    DefinitionKind,
    RevisionConflict,
    SnapshotConflict,
)
from snappy.model.script_management.script_editing import ScriptEditingSession
from snappy.view.common.dialogs import (
    apply_fluent_dialog_theme,
    choose_three,
    show_message,
)
from snappy.view.definition_manager import DefinitionManagerDialog
from snappy.view.script_node_editor import ScriptNodeEditor


class ScriptEditor(QDialog):
    """Edit and save one script without discarding changes after errors.

    The editor owns a private session. Save publishes it and leaves the window
    open. Closing a dirty editor offers Save, Discard and Cancel.
    """

    saved = Signal()

    add_node: PushButton
    edit_node: PushButton
    remove_node: PushButton
    move_up: PushButton
    move_down: PushButton

    def __init__(self, parent: QWidget, session: ScriptEditingSession, *, shareable=False):
        super().__init__(parent)
        apply_fluent_dialog_theme(self)
        self.session = session
        self.shareable = shareable
        self.resize(760, 580)
        layout = QVBoxLayout(self)
        self.tabs = SegmentedWidget(self)
        self.pages = QStackedWidget(self)
        layout.addWidget(self.tabs)
        layout.addWidget(self.pages, 1)
        information = QWidget(self)
        form = QFormLayout(information)
        self.name = LineEdit(information)
        self.name.setText(session.script.name)
        self.description = LineEdit(information)
        self.description.setText(session.script.description)
        self.notes = TextEdit(information)
        self.notes.setPlainText(session.script.notes)
        self.working_directory = LineEdit(information)
        self.working_directory.setText(session.script.working_directory)
        self.working_directory.setPlaceholderText(tr("Automatic working directory"))
        directory_row = QHBoxLayout()
        directory_row.addWidget(self.working_directory)
        self.choose_directory = PushButton(tr("Folder…"), information)
        self.choose_directory.clicked.connect(self._choose_working_directory)
        directory_row.addWidget(self.choose_directory)
        self.stop_on_error = CheckBox(tr("Stop after the first error"), information)
        self.stop_on_error.setChecked(session.script.stop_on_error)
        self.automatic = CheckBox(tr("Enable automatic starts"), information)
        self.automatic.setChecked(session.script.automatic_enabled)
        for label, widget in (
            ("Name", self.name),
            ("Description", self.description),
            ("Notes", self.notes),
        ):
            form.addRow(tr(label), widget)
        form.addRow(tr("Working directory"), directory_row)
        form.addRow(self.stop_on_error)
        form.addRow(self.automatic)
        self.pages.addWidget(information)
        self.tabs.addItem("information", tr("Information"))
        nodes = QWidget(self)
        node_layout = QVBoxLayout(nodes)
        self.node_list = ListWidget(nodes)
        node_layout.addWidget(self.node_list)
        row = QHBoxLayout()
        for attr, label, callback in (
            ("add_node", "Add", self._add),
            ("edit_node", "Edit", self._edit),
            ("remove_node", "Remove", self._remove),
            ("move_up", "Move up", lambda: self._move(-1)),
            ("move_down", "Move down", lambda: self._move(1)),
        ):
            button = PushButton(tr(label), nodes)
            setattr(self, attr, button)
            button.clicked.connect(callback)
            row.addWidget(button)
        node_layout.addLayout(row)
        self.pages.addWidget(nodes)
        self.tabs.addItem("nodes", tr("Nodes"))
        self.tabs.currentItemChanged.connect(
            lambda key: self.pages.setCurrentWidget(information if key == "information" else nodes)
        )
        self.tabs.setCurrentItem("information")
        buttons = QHBoxLayout()
        self.variables = PushButton(tr("Variables"), self)
        self.commands = PushButton(tr("Commands"), self)
        self.save_button = PrimaryPushButton(tr("Save"), self)
        self.close_button = PushButton(tr("Close"), self)
        for button in (self.variables, self.commands, self.save_button, self.close_button):
            buttons.addWidget(button)
        layout.addLayout(buttons)
        self.variables.clicked.connect(lambda: self._manage(DefinitionKind.VARIABLE))
        self.commands.clicked.connect(lambda: self._manage(DefinitionKind.COMMAND))
        self.save_button.clicked.connect(self.save)
        self.close_button.clicked.connect(self.close)
        self.name.textChanged.connect(self._fields_changed)
        self.description.textChanged.connect(self._fields_changed)
        self.notes.textChanged.connect(self._fields_changed)
        self.working_directory.textChanged.connect(self._fields_changed)
        self.stop_on_error.toggled.connect(self._fields_changed)
        self.automatic.toggled.connect(self._fields_changed)
        self.node_list.currentRowChanged.connect(self._selection)
        self._refresh()

    def _choose_working_directory(self):
        """Choose an existing working directory; cancelling leaves the draft unchanged."""
        path = QFileDialog.getExistingDirectory(
            self, tr("Working directory"), self.working_directory.text()
        )
        if path:
            self.working_directory.setText(path)

    def _fields_changed(self, *_):
        self.session.update(
            name=self.name.text().strip(),
            description=self.description.text(),
            notes=self.notes.toPlainText(),
            working_directory=self.working_directory.text().strip(),
            stop_on_error=self.stop_on_error.isChecked(),
            automatic_enabled=self.automatic.isChecked(),
        )
        self._title()

    def _title(self):
        self.setWindowTitle(tr("Edit script") + (" *" if self.session.dirty else ""))

    def _refresh(self, row=-1):
        self.node_list.clear()
        for node in self.session.script.nodes:
            label = next(
                (title for title, cls in ScriptNodeEditor.TYPES if isinstance(node, cls)), ""
            )
            self.node_list.addItem(f"{node.name} · {tr(label)}")
        if self.node_list.count():
            self.node_list.setCurrentRow(min(max(0, row), self.node_list.count() - 1))
        self._selection(self.node_list.currentRow())
        self._title()

    def _selection(self, row):
        selected = 0 <= row < len(self.session.script.nodes)
        self.edit_node.setEnabled(selected)
        self.remove_node.setEnabled(selected)
        self.move_up.setEnabled(selected and row > 0)
        self.move_down.setEnabled(selected and row < len(self.session.script.nodes) - 1)

    def _commands(self):
        resources = {
            key: item.definition for key, item in self.session.draft.base.definitions.items()
        }
        resources.update(self.session.draft.changes)
        for key in self.session.draft.removals:
            resources.pop(key, None)
        return tuple(item for item in resources.values() if isinstance(item, d.Command))

    def _catalogues(self):
        environment = self.session.draft.store.environment
        return environment.catalogues if environment is not None else {}

    def _add(self):
        dialog = ScriptNodeEditor(self, self._commands(), catalogues=self._catalogues())
        if dialog.exec():
            self.session.put_node(dialog.get_node())
            self._refresh(len(self.session.script.nodes) - 1)

    def _edit(self):
        row = self.node_list.currentRow()
        if row < 0:
            return
        dialog = ScriptNodeEditor(
            self, self._commands(), self.session.script.nodes[row], catalogues=self._catalogues()
        )
        if dialog.exec():
            self.session.put_node(dialog.get_node())
            self._refresh(row)

    def _remove(self):
        row = self.node_list.currentRow()
        if row >= 0:
            self.session.remove_node(self.session.script.nodes[row].id)
            self._refresh(row)

    def _move(self, offset):
        row = self.node_list.currentRow()
        if row >= 0:
            self.session.move_node(self.session.script.nodes[row].id, offset)
            self._refresh(row + offset)

    def _manage(self, kind):
        DefinitionManagerDialog(
            self, self.session.draft, kind, save_on_accept=False, shareable=self.shareable
        ).exec()
        self._title()

    def save(self) -> bool:
        """Save all draft changes, reporting errors without closing the editor."""
        if not self.session.dirty:
            return True
        self.session.update(modified_at=datetime.now(timezone.utc))
        try:
            self.session.save()
        except AutomationChoiceRequired as error:
            choice = choose_three(
                self,
                tr("Affected scripts"),
                tr("Disable automatic starts for: ") + ", ".join(error.script_ids),
                tr("Yes"),
                tr("No"),
            )
            if choice == 0:
                return False
            try:
                self.session.save(disable_automations=choice == 1)
            except (
                ValueError,
                OSError,
                RuntimeError,
                RevisionConflict,
                SnapshotConflict,
            ) as failure:
                show_message(self, tr("Save script"), str(failure))
                return False
        except (ValueError, OSError, RuntimeError, RevisionConflict, SnapshotConflict) as error:
            show_message(self, tr("Save script"), str(error))
            return False
        self._title()
        self.saved.emit()
        return True

    def closeEvent(self, event):
        if self.session.dirty:
            choice = choose_three(
                self,
                tr("Unsaved changes"),
                tr("Save changes before closing?"),
                tr("Save"),
                tr("Discard"),
            )
            if choice == 0:
                event.ignore()
                return
            if choice == 1 and not self.save():
                event.ignore()
                return
        event.accept()
        self.done(QDialog.DialogCode.Rejected)

    def reject(self):
        self.close()
