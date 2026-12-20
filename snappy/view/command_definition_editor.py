"""Edit reusable shell command definitions without publishing their drafts."""

import codecs
import getpass
from collections.abc import Callable, Sequence
from datetime import datetime, timezone

from pylizlib.qtfw.ui.forms import field
from PySide6.QtWidgets import QWidget
from qfluentwidgets import LineEdit

from snappy.application.i18n import tr
from snappy.domain import script_definitions as d
from snappy.domain.scripts import Command as ExistingCommand
from snappy.domain.scripts import Shell
from snappy.domain.scripts import Variable as ExistingVariable
from snappy.model.script_management.validation import validate_structure
from snappy.view.common.script_errors import describe_script_error
from snappy.view.scripts_commands import CommandEditor, shell_profiles
from snappy.view.variable_definition_editor import VariableDefinitionEditor


class CommandDefinitionEditor(CommandEditor):
    """Reuse the shell editor while returning a new, unsaved command definition.

    Variables created here are sent to the enclosing draft, not to the store.
    A shell received from another machine must match a locally configured profile.
    """

    def __init__(
        self,
        parent: QWidget,
        variables: Sequence[d.Variable],
        command: d.Command | None = None,
        *,
        add_variable_draft: Callable[[d.Variable], None] | None = None,
        shareable: bool = False,
    ):
        self.original_definition = command
        self.shareable = shareable
        self.add_variable_draft = add_variable_draft
        old_command = None
        unknown_shell = False
        if command is not None:
            try:
                family = Shell(command.shell)
            except ValueError:
                family = Shell.POSIX
                unknown_shell = True
            old_command = ExistingCommand(
                command.id,
                command.name,
                family,
                command.executable,
                command.text,
                command.variables,
                command.timeout_seconds,
                command.output_encoding,
                command.load_profile,
                command.interactive,
            )
        super().__init__(
            parent,
            [ExistingVariable(item.key, str(item.value or "")) for item in variables],
            old_command,
            save_variable=(lambda value: None) if add_variable_draft else None,
        )
        if unknown_shell:
            # Never silently reinterpret an unknown imported shell family.
            self.shell.setCurrentIndex(-1)
        self.description = LineEdit(self.name.parentWidget())
        if command:
            self.description.setText(command.description)
        field(self.fields_layout, tr("Description"), self.description)

    def _create_variable(self):
        if self.add_variable_draft is None:
            return
        dialog = VariableDefinitionEditor(self, shareable=self.shareable)
        dialog.key.setText(self.variables.entry.text().strip())
        while dialog.exec():
            try:
                variable = dialog.get_variable()
                self.add_variable_draft(variable)
            except ValueError as error:
                dialog.show_error(describe_script_error(error))
                continue
            self.variables.add_created(variable.key)
            return

    def get_definition(self) -> d.Command:
        command = super().get_command()
        now = datetime.now(timezone.utc)
        original = self.original_definition
        definition = d.Command(
            command.id,
            command.name,
            original.author if original else getpass.getuser(),
            original.created_at if original else now,
            now,
            command.text,
            command.shell.value,
            command.executable,
            command.variables,
            self.description.text(),
            command.timeout_seconds,
            command.output_encoding,
            command.load_profile,
            command.interactive,
        )
        validate_structure(definition)
        return definition

    def validate(self) -> bool:
        if not super().validate():
            return False
        profile = self._profile()
        if profile is None or (
            not self.shareable
            and not any(
                (profile.family, profile.executable) == (item.family, item.executable)
                for item in shell_profiles()
            )
        ):
            self.show_error(tr("Choose a shell available on this computer."))
            return False
        try:
            if self.output_encoding.text().strip():
                codecs.getincrementaldecoder(self.output_encoding.text().strip())
            self.get_definition()
        except (ValueError, LookupError) as error:
            self.show_error(describe_script_error(error))
            return False
        self.show_error("")
        return True
