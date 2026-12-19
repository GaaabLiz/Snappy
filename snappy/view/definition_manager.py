"""Manage command or variable definitions through one private draft."""

from pylizlib.qtfw.ui.forms import FormDialog
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QWidget
from qfluentwidgets import ListWidget, PushButton

from snappy.application.i18n import tr
from snappy.domain import script_definitions as d
from snappy.model.script_management.definition_draft import (
    AutomationChoiceRequired,
    DefinitionDraft,
    DefinitionInUse,
)
from snappy.model.script_management.definition_store import (
    DefinitionKind,
    RevisionConflict,
    SnapshotConflict,
    definition_key,
)
from snappy.view.command_definition_editor import CommandDefinitionEditor
from snappy.view.common.dialogs import choose_three
from snappy.view.dependency_review import DependencyReviewDialog
from snappy.view.variable_definition_editor import VariableDefinitionEditor


class DefinitionManagerDialog(FormDialog):
    """Edit one resource list and save its draft only after confirmation.

    Closing the dialog discards the draft. Removing a resource in use reports
    its dependents and leaves it intact. The same dialog is usable standalone
    with a test profile or inside a later script editor.
    """

    export_requested = Signal(object)
    import_requested = Signal()

    def __init__(
        self,
        parent: QWidget,
        draft: DefinitionDraft,
        kind: DefinitionKind,
        *,
        save_on_accept: bool = True,
        shareable: bool = False,
    ):
        if kind not in (DefinitionKind.VARIABLE, DefinitionKind.COMMAND):
            raise ValueError("Only variables and commands have definition editors")
        super().__init__(tr("Manage definitions"), parent, translate=tr)
        if save_on_accept and not shareable:
            self.setMinimumWidth(840)
            self.widget.setMinimumWidth(760)
        self.draft = draft
        self.import_checks = []
        self._initial_changes = dict(draft.changes)
        self._initial_removals = dict(draft.removals)
        self.rejected.connect(self._restore_draft)
        self.kind = kind
        self.save_on_accept = save_on_accept
        self.shareable = shareable
        self.list = ListWidget(self)
        self.add_button = PushButton(tr("Add"), self)
        self.edit_button = PushButton(tr("Edit"), self)
        self.remove_button = PushButton(tr("Remove"), self)
        self.export_button = PushButton(tr("Export"), self)
        self.import_button = PushButton(tr("Import"), self)
        self.import_button.setVisible(save_on_accept and not shareable)
        self.export_button.setVisible(save_on_accept and not shareable)
        form = self.form()
        form.addRow(self.list)
        self.action_buttons_widget = QWidget(self)
        self.action_buttons_layout = QHBoxLayout(self.action_buttons_widget)
        self.action_buttons_layout.setContentsMargins(0, 0, 0, 0)
        self.action_buttons_layout.setSpacing(8)
        self.action_buttons = (
            self.add_button,
            self.edit_button,
            self.remove_button,
            self.export_button,
            self.import_button,
        )
        for button in self.action_buttons:
            self.action_buttons_layout.addWidget(button)
        self.action_buttons_layout.addStretch(1)
        form.addRow(self.action_buttons_widget)
        self.list.currentRowChanged.connect(self._selection)
        self.add_button.clicked.connect(self._add)
        self.edit_button.clicked.connect(self._edit)
        self.remove_button.clicked.connect(self._remove)
        self.export_button.clicked.connect(self._export)
        self.import_button.clicked.connect(self.import_requested.emit)
        self._refresh()

    def _restore_draft(self):
        """Cancel this dialog's edits without discarding the enclosing draft."""
        self.draft.changes = dict(self._initial_changes)
        self.draft.removals = dict(self._initial_removals)

    def _resources(self):
        result = {key: item.definition for key, item in self.draft.base.definitions.items()}
        result.update(self.draft.changes)
        for key in self.draft.removals:
            result.pop(key, None)
        return result

    def _refresh(self):
        resources = self._resources()
        self.keys = sorted(
            (key for key in resources if key.kind == self.kind), key=lambda key: key.identity
        )
        self.list.clear()
        for key in self.keys:
            item = resources[key]
            self.list.addItem(item.key if isinstance(item, d.Variable) else item.name)
        self._selection(-1)

    def _selection(self, row):
        selected = 0 <= row < len(self.keys)
        self.edit_button.setEnabled(selected)
        self.remove_button.setEnabled(selected)
        self.export_button.setEnabled(
            selected
            and self.keys[row] in self.draft.base.definitions
            and not self.draft.changes
            and not self.draft.removals
        )
        self.export_button.setToolTip(tr("Save changes before exporting."))

    def _export(self):
        row = self.list.currentRow()
        if 0 <= row < len(self.keys):
            self.export_requested.emit(self.keys[row])

    def _editor(self, resource=None, *, add_variable_draft=None):
        if self.kind is DefinitionKind.VARIABLE:
            return VariableDefinitionEditor(self, resource, shareable=self.shareable)
        variables = tuple(
            item for item in self._resources().values() if isinstance(item, d.Variable)
        )
        return CommandDefinitionEditor(
            self,
            variables,
            resource,
            add_variable_draft=add_variable_draft,
            shareable=self.shareable,
        )

    def _edit_resource(self, resource=None):
        pending_variables = []
        dialog = self._editor(resource, add_variable_draft=pending_variables.append)
        if dialog.exec():
            result = (
                dialog.get_variable()
                if self.kind is DefinitionKind.VARIABLE
                else dialog.get_definition()
            )
            existing = self._resources()
            keys = [definition_key(item) for item in pending_variables]
            if resource is None:
                keys.append(definition_key(result))
            if len(set(keys)) != len(keys) or any(key in existing for key in keys):
                self.show_error(tr("A definition with this identity already exists."))
                return
            previous_changes = dict(self.draft.changes)
            previous_removals = dict(self.draft.removals)
            for variable in pending_variables:
                self.draft.put(variable)
            if isinstance(result, d.Command) and not self.shareable:
                review = DependencyReviewDialog(self, result, self.draft)
                if not review.exec():
                    self.draft.changes = previous_changes
                    self.draft.removals = previous_removals
                    return
            self.draft.put(result)
            self._refresh()

    def _add(self):
        self._edit_resource()

    def _edit(self):
        row = self.list.currentRow()
        if 0 <= row < len(self.keys):
            self._edit_resource(self._resources()[self.keys[row]])

    def _remove(self):
        row = self.list.currentRow()
        if not 0 <= row < len(self.keys):
            return
        try:
            self.draft.remove(self.keys[row])
        except DefinitionInUse as error:
            self.show_error(tr("Used by: ") + ", ".join(error.dependents))
            return
        self.show_error("")
        self._refresh()

    def validate(self) -> bool:
        if not self.save_on_accept:
            return True
        if not self.draft.changes and not self.draft.removals:
            return True
        try:
            for check in self.import_checks:
                check()
            self.draft.save()
        except AutomationChoiceRequired as error:
            message = tr("Disable automatic starts for: ") + ", ".join(error.script_ids)
            result = choose_three(self, tr("Affected scripts"), message, tr("Yes"), tr("No"))
            if result == 0:
                return False
            try:
                for check in self.import_checks:
                    check()
                self.draft.save(disable_automations=result == 1)
            except (
                ValueError,
                OSError,
                RuntimeError,
                RevisionConflict,
                SnapshotConflict,
            ) as failure:
                self.show_error(str(failure))
                return False
        except (ValueError, OSError, RuntimeError, RevisionConflict, SnapshotConflict) as failure:
            self.show_error(str(failure))
            return False
        self.show_error("")
        return True
