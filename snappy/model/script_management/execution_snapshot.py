"""Capture the published configuration for one script execution.

A running script must not change when a user edits its definition. This module
only prepares immutable run data; it does not start commands or create files.
"""

from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import uuid4

from snappy.domain import script_definitions as d
from snappy.model.script_management.definition_store import (
    DefinitionKey,
    DefinitionKind,
    DefinitionSnapshot,
    DefinitionStore,
)
from snappy.model.script_management.validation import validate_event_context


@dataclass(frozen=True)
class PreparedExecution:
    """One execution and the command and variable definitions captured for it.

    Node identities are retained even when display names coincide. Each call
    receives a fresh execution ID and an independent copy of mutable JSON values.
    """

    execution: d.Execution
    commands: tuple[d.Command, ...]
    variables: tuple[d.Variable, ...]


def prepare_execution(
    store: DefinitionStore,
    script_id: str,
    trigger_id: str,
    *,
    context: d.EventContext | None = None,
) -> PreparedExecution:
    """Capture a consistent published snapshot for a manual or automatic start.

    Missing or unavailable dependencies prevent the start. Automatic starts
    additionally require the actual matching event and enabled automation.
    """
    return prepare_from_snapshot(store.snapshot(), script_id, trigger_id, context=context)


def prepare_from_snapshot(
    snapshot: DefinitionSnapshot,
    script_id: str,
    trigger_id: str,
    *,
    context: d.EventContext | None = None,
) -> PreparedExecution:
    """Prepare one run from an already captured, consistent definition set.

    Automatic dispatch uses the same snapshot for every matching trigger, so
    edits made during selection cannot mix different versions of dependencies.
    """
    record = snapshot.definitions.get(DefinitionKey(DefinitionKind.SCRIPT, script_id))
    if record is None or not isinstance(record.definition, d.Script):
        raise ValueError("Script is missing or unavailable")
    script = record.definition
    trigger = next(
        (node for node in script.nodes if isinstance(node, d.Trigger) and node.id == trigger_id),
        None,
    )
    if isinstance(trigger, d.ManualTrigger):
        if context is not None:
            raise ValueError("Manual starts cannot use an automatic event")
    elif isinstance(trigger, d.AutomaticTrigger):
        if not script.automatic_enabled or context is None or context.event != trigger.event:
            raise ValueError("Automatic start is disabled or does not match the event")
        validate_event_context(context)
        if (
            trigger.catalogue_scope is d.CatalogueScope.SELECTED
            and trigger.catalogue_id != context.catalogue_id
        ):
            raise ValueError("Event catalogue does not match the trigger")
        filtered = (
            context.source if context.event is d.EventType.SNAPSHOT_DUPLICATED else context.snapshot
        )
        filtered_id = (
            context.associated_snapshot_id
            if filtered is None and context.event is d.EventType.BACKUP_DELETED
            else filtered.id
            if filtered is not None
            else ""
        )
        if trigger.snapshot_ids and filtered_id not in trigger.snapshot_ids:
            raise ValueError("Event snapshot does not match the trigger")
        if trigger.snapshot_tags and (
            context.snapshot is None
            or not set(trigger.snapshot_tags).intersection(context.snapshot.tags)
        ):
            raise ValueError("Event tags do not match the trigger")
    else:
        raise ValueError("Trigger is missing")
    command_ids = dict.fromkeys(
        node.command_id for node in script.nodes if isinstance(node, d.RunCommand)
    )
    commands = []
    for identifier in command_ids:
        item = snapshot.definitions.get(DefinitionKey(DefinitionKind.COMMAND, identifier))
        if item is None or not isinstance(item.definition, d.Command):
            raise ValueError("Command is missing or unavailable")
        commands.append(item.definition)
    variable_keys = dict.fromkeys(key for command in commands for key in command.variables)
    variables = []
    for key in variable_keys:
        item = snapshot.definitions.get(DefinitionKey(DefinitionKind.VARIABLE, key))
        if (
            item is None
            or not isinstance(item.definition, d.Variable)
            or item.definition.value is None
        ):
            raise ValueError("Variable is missing or unavailable")
        variables.append(item.definition)
    script, context, commands, variables = deepcopy((script, context, commands, variables))
    results = tuple(
        d.ActionResult(node.id, node.name, d.ActionStatus.WAITING)
        for node in script.nodes
        if isinstance(node, (d.Action, d.InputNode))
    )
    execution = d.Execution(
        uuid4().hex,
        script,
        trigger_id,
        datetime.now(timezone.utc),
        context=context,
        results=results,
    )
    return PreparedExecution(execution, tuple(commands), tuple(variables))
