"""Prepare definitions for sharing without accessing files or executing commands.

A sharing choice belongs to each variable independently. Current values and
history entries are omitted unless explicitly selected, including when a
variable is reached indirectly through a script's commands.
"""

from dataclasses import dataclass, replace

from snappy.domain import script_definitions as d


@dataclass(frozen=True)
class VariableSharing:
    """Explicit consent to share the current value and history at these indexes."""

    current: bool = False
    history_indexes: tuple[int, ...] = ()


def prepare_exchange(
    resource, commands=(), variables=(), *, include_dependencies=False, sharing=None
):
    """Build an inert exchange; fail if requested dependency definitions are absent.

    Solo exports retain references but do not require the referenced definitions.
    Indexes refer to the displayed history order, so duplicate values remain
    independently selectable. Unknown choices are rejected rather than ignored.
    """
    if not isinstance(resource, (d.Variable, d.Command, d.Script)):
        raise TypeError("Unsupported shared resource")
    command_map = {item.id: item for item in commands}
    variable_map = {item.key: item for item in variables}
    if len(command_map) != len(commands) or len(variable_map) != len(variables):
        raise ValueError("Duplicate dependency identity")
    selected_commands = ()
    selected_variables = ()
    if include_dependencies:
        if isinstance(resource, d.Script):
            ids = tuple(
                dict.fromkeys(
                    node.command_id for node in resource.nodes if isinstance(node, d.RunCommand)
                )
            )
            if any(identity not in command_map for identity in ids):
                raise ValueError("A required command definition is missing")
            selected_commands = tuple(command_map[identity] for identity in ids)
        dependencies = selected_commands if isinstance(resource, d.Script) else (resource,)
        keys = tuple(
            dict.fromkeys(
                key
                for command in dependencies
                if isinstance(command, d.Command)
                for key in command.variables
            )
        )
        if any(key not in variable_map for key in keys):
            raise ValueError("A required variable definition is missing")
        selected_variables = tuple(variable_map[key] for key in keys)
    included = selected_variables + ((resource,) if isinstance(resource, d.Variable) else ())
    choices = sharing or {}
    if set(choices) - {item.key for item in included}:
        raise ValueError("Sharing choices contain an unrelated variable")

    def shared(variable):
        choice = choices.get(variable.key, VariableSharing())
        if not isinstance(choice, VariableSharing) or type(choice.current) is not bool:
            raise TypeError("Invalid variable sharing choice")
        indexes = choice.history_indexes
        if len(set(indexes)) != len(indexes) or any(
            type(index) is not int or index < 0 or index >= len(variable.history)
            for index in indexes
        ):
            raise ValueError("Invalid variable history selection")
        selected = set(indexes)
        return replace(
            variable,
            value=variable.value if choice.current else None,
            history=tuple(item for index, item in enumerate(variable.history) if index in selected),
        )

    if isinstance(resource, d.Variable):
        resource = shared(resource)
    return d.Exchange(resource, selected_commands, tuple(map(shared, selected_variables)))
