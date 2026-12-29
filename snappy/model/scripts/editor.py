"""Coordinate editor drafts, validation and publication without widget dependencies."""

import getpass
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import datetime, timezone

from pylizlib.core.os.shells import Shell as Shell
from pylizlib.core.os.shells import ShellProfile as ShellProfile

from snappy.core.scripts import domain as d
from snappy.core.scripts.definitions.draft import DefinitionDraft
from snappy.core.scripts.dependencies import analyze_dependencies
from snappy.core.scripts.domain import PreviousValue, validate_variable
from snappy.core.scripts.editing.session import ScriptEditingSession
from snappy.core.scripts.editing.variables import update_variable
from snappy.core.scripts.repositories.templates import RepositoryTemplateDraft
from snappy.core.scripts.validation import (
    find_editor_problems,
    validate_structure,
    validate_template,
)


@dataclass(frozen=True)
class Variable:
    key: str
    value: str


@dataclass(frozen=True)
class Command:
    id: str
    name: str
    shell: Shell
    executable: str
    text: str
    variables: tuple[str, ...] = ()
    timeout_seconds: int = 60
    output_encoding: str = ""
    load_profile: bool = False
    interactive: bool = False


def publish_definitions(
    draft: DefinitionDraft, checks: Iterable[Callable], *, disable_automations: bool | None = None
):
    """Repeat import checks on every publication attempt, including confirmation retries."""
    for check in checks:
        check()
    return draft.save(disable_automations=disable_automations)


class ScriptEditorModel:
    def __init__(self, session: ScriptEditingSession):
        self.session = session

    def problems(self, resources):
        environment = self.session.draft.environment
        return find_editor_problems(
            self.session.script,
            commands=tuple(item for item in resources if isinstance(item, d.Command)),
            variables=tuple(item for item in resources if isinstance(item, d.Variable)),
            available_shells=environment.shell_profiles if environment is not None else None,
            available_catalogues=environment.catalogues if environment is not None else None,
        )

    def dependencies(self):
        resources = self.session.draft.resources().values()
        commands = tuple(item for item in resources if isinstance(item, d.Command))
        variables = tuple(item for item in resources if isinstance(item, d.Variable))
        return analyze_dependencies(self.session.script, (), (), commands, variables)

    def publish(self, *, disable_automations: bool | None = None):
        if disable_automations is None:
            self.session.update(modified_at=datetime.now(timezone.utc))
        return self.session.save(disable_automations=disable_automations)

    def template_changes(self):
        self.session.update(modified_at=datetime.now(timezone.utc))
        validate_template(self.session.script)
        if not isinstance(self.session.draft, RepositoryTemplateDraft):
            raise TypeError("Repository template drafts are required")
        return self.session.draft.proposed_edits(self.session.script)

    def accept_template(self, snapshot):
        script = next(
            item.definition
            for item in snapshot.files
            if isinstance(item.definition, d.Script)
            and item.definition.id == self.session.script.id
        )
        self.session = ScriptEditingSession(RepositoryTemplateDraft(snapshot), script)


def command_definition(command: Command, original: d.Command | None, description: str) -> d.Command:
    now = datetime.now(timezone.utc)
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
        description,
        command.timeout_seconds,
        command.output_encoding,
        command.load_profile,
        command.interactive,
    )
    validate_structure(definition)
    return definition


def variable_definition(
    key: str,
    kind: d.VariableType,
    description: str,
    original: d.Variable | None,
    *,
    shareable: bool,
    value: str | float | int | None,
) -> d.Variable:
    now = datetime.now(timezone.utc)
    if value is None:
        result = d.Variable(
            key,
            kind,
            original.author if original else getpass.getuser(),
            original.created_at if original else now,
            now,
            description,
            None,
            original.history if original else (),
        )
        validate_variable(result, local=False)
        return result
    if original:
        if shareable:
            # The current value is shared only by explicit choice; do not
            # silently add another value to the repository's history.
            result = replace(
                original,
                type=kind,
                value=value,
                modified_at=now,
                description=description,
            )
        else:
            result = update_variable(original, value=value, kind=kind, changed_at=now)
            result = replace(result, description=description)
    else:
        result = d.Variable(
            key,
            kind,
            getpass.getuser(),
            now,
            now,
            description,
            value,
            () if shareable else (PreviousValue(value, now),),
        )
    validate_variable(result, local=True)
    return result


def validate_node_edit(node: d.Node, script: d.Script | None, bindings: tuple) -> None:
    now = datetime.now(timezone.utc)
    if script is None:
        validate_structure(d.Script("preview", "Preview", "", now, now, (node,)))
    else:
        validate_structure(
            replace(
                script,
                nodes=tuple(node if item.id == node.id else item for item in script.nodes),
                field_bindings=tuple(
                    item for item in script.field_bindings if item.node_id != node.id
                )
                + bindings,
            ),
            node_id=node.id,
        )
