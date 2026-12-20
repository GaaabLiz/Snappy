"""Review a script or command's dependencies without publishing changes."""

from dataclasses import replace

from pylizlib.qtfw.ui.forms import FormDialog
from PySide6.QtWidgets import QWidget
from qfluentwidgets import ListWidget, PushButton

from snappy.application.i18n import tr
from snappy.domain import script_definitions as d
from snappy.model.script_management.definition_draft import DefinitionDraft
from snappy.model.script_management.dependencies import (
    DependencyStatus,
    analyze_dependencies,
    copy_command_for_script,
    usages,
)
from snappy.view.command_definition_editor import CommandDefinitionEditor
from snappy.view.common.dialogs import choose_three, confirm
from snappy.view.variable_definition_editor import VariableDefinitionEditor


class DependencyReviewDialog(FormDialog):
    """Show dependencies and collect explicit resolutions in the enclosing draft.

    Shared variable values are not accepted automatically: the variable editor
    asks the user to confirm a value before the definition is added to the draft.
    No definitions are written until the enclosing draft is saved.
    """

    def __init__(
        self,
        parent: QWidget,
        resource: d.Script | d.Command,
        draft: DefinitionDraft,
        *,
        commands: tuple[d.Command, ...] = (),
        variables: tuple[d.Variable, ...] = (),
    ):
        super().__init__(tr("Resolve dependencies"), parent, translate=tr)
        self.resource = resource
        self.draft = draft
        self._initial_changes = dict(draft.changes)
        self._initial_removals = dict(draft.removals)
        self.rejected.connect(self._restore_draft)
        self.incoming_commands = {item.id: item for item in commands}
        self.incoming_variables = {item.key: item for item in variables}
        self.list = ListWidget(self)
        self.resolve_button = PushButton(tr("Resolve selected"), self)
        self.resolve_button.clicked.connect(self._resolve_selected)
        self.list.currentRowChanged.connect(lambda row: self.resolve_button.setEnabled(row >= 0))
        form = self.form()
        form.addRow(self.list)
        form.addRow(self.resolve_button)
        self._refresh()

    def _restore_draft(self):
        """Discard choices made inside a cancelled dependency review."""
        self.draft.changes = dict(self._initial_changes)
        self.draft.removals = dict(self._initial_removals)

    def _local(self):
        resources = {key: record.definition for key, record in self.draft.base.definitions.items()}
        resources.update(self.draft.changes)
        for key in self.draft.removals:
            resources.pop(key, None)
        return (
            tuple(item for item in resources.values() if isinstance(item, d.Command)),
            tuple(item for item in resources.values() if isinstance(item, d.Variable)),
            tuple(item for item in resources.values() if isinstance(item, d.Script)),
        )

    def _refresh(self):
        commands, variables, _ = self._local()
        self.decisions = analyze_dependencies(
            self.resource,
            tuple(self.incoming_commands.values()),
            tuple(self.incoming_variables.values()),
            commands,
            variables,
        )
        self.list.clear()
        for item in self.decisions:
            labels = {
                "value": tr("Value"),
                "type": tr("Type"),
                "text": tr("Command"),
                "shell": tr("Shell"),
                "executable": tr("Executable"),
                "variables": tr("Variables"),
                "timeout_seconds": tr("Timeout"),
                "output_encoding": tr("Output encoding"),
                "load_profile": tr("Shell profile"),
                "interactive": tr("Interactive terminal"),
            }
            detail = ", ".join(labels.get(name, name) for name in item.differences)
            if (
                isinstance(item.incoming, d.Variable)
                and isinstance(item.local, d.Variable)
                and "value" in item.differences
            ):
                detail += (
                    f"; {tr('Local value')}: {item.local.value!s}"
                    f"; {tr('Shared value')}: {item.incoming.value!s}"
                )
            if item.incoming is not None:
                detail += f"; {tr('Author')}: {item.incoming.author}"
            detail = detail.strip("; ")
            status = {
                DependencyStatus.REUSE: tr("Reuse"),
                DependencyStatus.MISSING: tr("Missing"),
                DependencyStatus.CONFLICT: tr("Conflict"),
                DependencyStatus.NEEDS_VALUE: tr("Value required"),
            }[item.status]
            kind = tr("Variable") if item.kind == "variable" else tr("Command")
            self.list.addItem(
                f"{kind}: {item.identity} — {status}" + (f" ({detail})" if detail else "")
            )
        self.resolve_button.setEnabled(False)

    def _resolve_selected(self):
        row = self.list.currentRow()
        if row < 0:
            return
        decision = self.decisions[row]
        if decision.status == DependencyStatus.REUSE:
            return
        if decision.kind == "variable":
            commands, _, scripts = self._local()
            if decision.status == DependencyStatus.CONFLICT:
                affected = usages(
                    decision.identity, commands=commands, scripts=scripts, kind="variable"
                )
                message = tr("Replace this variable? Commands using it: ") + ", ".join(affected)
                if not confirm(self, tr("Variable conflict"), message):
                    return
            incoming_variable = decision.incoming
            if incoming_variable is not None and not isinstance(incoming_variable, d.Variable):
                raise ValueError("Invalid variable dependency")
            dialog = VariableDefinitionEditor(self, incoming_variable)
            if decision.incoming is None:
                dialog.key.setText(decision.identity)
            if dialog.exec():
                self.draft.put(dialog.get_variable())
                self._refresh()
            return
        if decision.status == DependencyStatus.CONFLICT:
            if (
                not isinstance(self.resource, d.Script)
                or not isinstance(decision.incoming, d.Command)
                or not isinstance(decision.local, d.Command)
            ):
                self.show_error(tr("Resolve this command conflict before continuing."))
                return
            message = (
                tr("Choose the local command or create a copy of the imported command.")
                + "\n\n"
                + tr("Imported command:")
                + "\n"
                + decision.incoming.text
                + "\n\n"
                + tr("Local command:")
                + "\n"
                + decision.local.text
            )
            choice = choose_three(
                self, tr("Command conflict"), message, tr("Use local"), tr("Create copy")
            )
            if choice == 1:
                self.incoming_commands[decision.identity] = decision.local
            elif choice == 2:
                self.resource, copied = copy_command_for_script(self.resource, decision.incoming)
                self.draft.put(copied)
                self.incoming_commands[copied.id] = copied
            self._refresh()
            return
        if decision.incoming is not None:
            if not isinstance(decision.incoming, d.Command):
                raise ValueError("Invalid command dependency")
            message = (
                tr("Author:")
                + " "
                + decision.incoming.author
                + "\n"
                + tr("Shell:")
                + " "
                + decision.incoming.executable
                + "\n\n"
                + decision.incoming.text
            )
            if confirm(self, tr("Review command"), message):
                self.draft.put(decision.incoming)
                self._refresh()
            return
        _, variables, _ = self._local()
        pending_variables = []
        dialog = CommandDefinitionEditor(
            self, variables, add_variable_draft=pending_variables.append
        )
        if dialog.exec():
            for variable in pending_variables:
                self.draft.put(variable)
            self.draft.put(replace(dialog.get_definition(), id=decision.identity))
            self._refresh()

    def validate(self) -> bool:
        self._refresh()
        unresolved = [item for item in self.decisions if item.status is not DependencyStatus.REUSE]
        if unresolved:
            details = []
            for item in unresolved:
                kind = tr("Variable") if item.kind == "variable" else tr("Command")
                name = item.incoming.name if isinstance(item.incoming, d.Command) else item.identity
                next_step = {
                    DependencyStatus.MISSING: tr("Add or import this definition."),
                    DependencyStatus.CONFLICT: tr(
                        "Choose how to resolve the conflicting definitions."
                    ),
                    DependencyStatus.NEEDS_VALUE: tr("Enter a value for this variable."),
                }[item.status]
                details.append(f"• {kind} {name} — {next_step}")
            message = tr(
                "Select each unresolved item and choose Resolve selected before continuing."
            )
            self.show_error(message + "\n" + "\n".join(details))
            return False
        self.show_error("")
        return True
