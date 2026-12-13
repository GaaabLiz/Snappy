"""Examine imported script dependencies without modifying the local store.

The caller displays the returned decisions and keeps newly created definitions
in its draft until all conflicts and missing values have been resolved.
"""

from dataclasses import dataclass, replace
from enum import StrEnum
from uuid import uuid4

from snappy.domain import script_definitions as d


class DependencyStatus(StrEnum):
    """Whether an imported definition can be reused, added, or needs a decision."""

    REUSE = "reuse"
    MISSING = "missing"
    CONFLICT = "conflict"
    NEEDS_VALUE = "needs_value"


@dataclass(frozen=True)
class DependencyDecision:
    """One dependency, its local match, and the reason it needs attention."""

    identity: str
    kind: str
    status: DependencyStatus
    incoming: d.Variable | d.Command | None
    local: d.Variable | d.Command | None
    differences: tuple[str, ...] = ()


def command_differences(first: d.Command, second: d.Command) -> tuple[str, ...]:
    """Compare only behavior: names and descriptive metadata do not affect reuse."""
    fields = (
        "text",
        "shell",
        "executable",
        "variables",
        "timeout_seconds",
        "output_encoding",
        "load_profile",
        "interactive",
    )
    return tuple(field for field in fields if getattr(first, field) != getattr(second, field))


def analyze_dependencies(
    resource: d.Script | d.Command,
    incoming_commands: tuple[d.Command, ...],
    incoming_variables: tuple[d.Variable, ...],
    local_commands: tuple[d.Command, ...],
    local_variables: tuple[d.Variable, ...],
) -> tuple[DependencyDecision, ...]:
    """List reusable, absent, and conflicting dependencies for a draft.

    A missing definition and a shared variable without a current value are
    distinguished. Local compatible variables are proposed for reuse with their
    existing values. Nothing is written and no command text is executed.
    """
    command_map = {item.id: item for item in incoming_commands}
    local_command_map = {item.id: item for item in local_commands}
    variable_map = {item.key: item for item in incoming_variables}
    local_variable_map = {item.key: item for item in local_variables}
    for items, mapping in (
        (incoming_commands, command_map),
        (local_commands, local_command_map),
        (incoming_variables, variable_map),
        (local_variables, local_variable_map),
    ):
        if len(items) != len(mapping):
            raise ValueError("Duplicate dependency identity")
    decisions = []
    needed_commands = []
    if isinstance(resource, d.Command):
        needed_commands.append(resource)
    else:
        for command_id in dict.fromkeys(
            node.command_id for node in resource.nodes if isinstance(node, d.RunCommand)
        ):
            incoming, local = command_map.get(command_id), local_command_map.get(command_id)
            if incoming is None:
                status = DependencyStatus.REUSE if local else DependencyStatus.MISSING
                differences = ()
            elif local is None:
                status, differences = DependencyStatus.MISSING, ()
            else:
                differences = command_differences(incoming, local)
                status = DependencyStatus.CONFLICT if differences else DependencyStatus.REUSE
            decisions.append(
                DependencyDecision(command_id, "command", status, incoming, local, differences)
            )
            selected = incoming or local
            if selected is not None:
                needed_commands.append(selected)
    for key in dict.fromkeys(key for command in needed_commands for key in command.variables):
        incoming, local = variable_map.get(key), local_variable_map.get(key)
        if local is not None and (incoming is None or local.type == incoming.type):
            status = DependencyStatus.REUSE
            differences = (
                ("value",)
                if incoming is not None
                and incoming.value is not None
                and incoming.value != local.value
                else ()
            )
        elif local is not None:
            status, differences = DependencyStatus.CONFLICT, ("type",)
        elif incoming is None:
            status, differences = DependencyStatus.MISSING, ()
        elif incoming.value is None:
            status, differences = DependencyStatus.NEEDS_VALUE, ()
        else:
            status, differences = DependencyStatus.MISSING, ()
        decisions.append(DependencyDecision(key, "variable", status, incoming, local, differences))
    return tuple(decisions)


def copy_command_for_script(
    script: d.Script, command: d.Command, *, new_id: str | None = None
) -> tuple[d.Script, d.Command]:
    """Copy a command under a new ID and update matching nodes in the draft."""
    identifier = new_id or uuid4().hex
    if identifier == command.id or not identifier.strip():
        raise ValueError("A copy needs a different nonempty ID")
    copy = replace(command, id=identifier)
    nodes = tuple(
        replace(node, command_id=identifier)
        if isinstance(node, d.RunCommand) and node.command_id == command.id
        else node
        for node in script.nodes
    )
    return replace(script, nodes=nodes), copy


def usages(
    identity: str, *, commands: tuple[d.Command, ...], scripts: tuple[d.Script, ...], kind: str
) -> tuple[str, ...]:
    """Identify commands using a variable or scripts using a command before removal."""
    if kind == "variable":
        return tuple(command.id for command in commands if identity in command.variables)
    if kind == "command":
        return tuple(
            script.id
            for script in scripts
            if any(
                isinstance(node, d.RunCommand) and node.command_id == identity
                for node in script.nodes
            )
        )
    raise ValueError("Unsupported dependency kind")
