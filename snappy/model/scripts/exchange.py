"""Draft state and selections for script import and export dialogs."""

from snappy.core.scripts import domain as d
from snappy.core.scripts.dependencies import analyze_dependencies, copy_command_for_script, usages
from snappy.core.scripts.exchange.preparation import prepare_exchange


class DependencyReviewModel:
    def __init__(self, resource, draft, commands, variables):
        self.resource = resource
        self.draft = draft
        self._initial_changes = dict(draft.changes)
        self._initial_removals = dict(draft.removals)
        self.incoming_commands = {item.id: item for item in commands}
        self.incoming_variables = {item.key: item for item in variables}

    def restore(self):
        """Discard choices made inside a cancelled dependency review."""
        self.draft.changes = dict(self._initial_changes)
        self.draft.removals = dict(self._initial_removals)

    def local(self):
        resources = self.draft.resources()
        return (
            tuple(item for item in resources.values() if isinstance(item, d.Command)),
            tuple(item for item in resources.values() if isinstance(item, d.Variable)),
            tuple(item for item in resources.values() if isinstance(item, d.Script)),
        )

    def decisions(self):
        commands, variables, _ = self.local()
        return analyze_dependencies(
            self.resource,
            tuple(self.incoming_commands.values()),
            tuple(self.incoming_variables.values()),
            commands,
            variables,
        )

    def affected_by_variable(self, identity):
        commands, _, scripts = self.local()
        return usages(identity, commands=commands, scripts=scripts, kind="variable")

    def copy_command(self, command):
        self.resource, copied = copy_command_for_script(self.resource, command)
        self.draft.put(copied)
        self.incoming_commands[copied.id] = copied


class ExchangeOptionsModel:
    def __init__(self, resource, commands, variables):
        self.resource = resource
        self.commands = tuple(commands)
        self.variables = tuple(variables)

    def prepare(self, include_dependencies: bool, sharing=None):
        return prepare_exchange(
            self.resource,
            self.commands,
            self.variables,
            include_dependencies=include_dependencies,
            sharing=sharing,
        )

    def shared_variables(self, include_dependencies: bool):
        exchange = self.prepare(include_dependencies)
        variables = {item.key: item for item in self.variables}
        return [variables[key] for key in sorted({item.key for item in exchange.variables})]
