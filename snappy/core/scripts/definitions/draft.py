"""Collect related definition edits until the user chooses to save them."""

from dataclasses import replace

from snappy.core.scripts import domain as d
from snappy.core.scripts.definitions.store import (
    DefinitionChange,
    DefinitionKey,
    DefinitionKind,
    DefinitionRemoval,
    DefinitionStore,
    definition_key,
)
from snappy.core.scripts.dependencies import command_differences, usages


class AutomationChoiceRequired(ValueError):
    """The caller must choose whether affected automatic starts stay active."""

    def __init__(self, script_ids: tuple[str, ...]):
        super().__init__("Choose whether affected automatic scripts remain active")
        self.script_ids = script_ids


class DefinitionInUse(ValueError):
    """An unsaved resource is still referenced by other definitions."""

    def __init__(self, key: DefinitionKey, dependents: tuple[str, ...]):
        super().__init__(f"Definition {key.identity} is in use")
        self.key = key
        self.dependents = dependents


class DefinitionDraft:
    """A private group of edits based on one consistent store snapshot.

    Creating, changing, or discarding this object does not write definitions.
    Save checks the original revisions and publishes all edits together.
    """

    def __init__(self, store: DefinitionStore):
        self.store = store
        self.base = store.snapshot()
        self.changes: dict[DefinitionKey, d.Variable | d.Command | d.Script] = {}
        self.removals: dict[DefinitionKey, DefinitionRemoval] = {}

    @property
    def environment(self):
        return self.store.environment

    def resources(self):
        """Overlay unsaved edits and removals on the base snapshot."""
        result = {key: item.definition for key, item in self.base.definitions.items()}
        result.update(self.changes)
        for key in self.removals:
            result.pop(key, None)
        return result

    def put(self, resource: d.Variable | d.Command | d.Script) -> None:
        """Add or replace a definition in the draft only."""
        key = definition_key(resource)
        self.removals.pop(key, None)
        self.changes[key] = resource

    def remove_new(self, key: DefinitionKey) -> None:
        """Discard an unsaved new definition after checking draft dependencies.

        Published definitions require transactional deletion and are not
        removed by this operation. The caller can display the dependent IDs
        from the exception before changing the draft.
        """
        if key in self.base.definitions:
            raise ValueError("Published definitions require transactional deletion")
        if key not in self.changes:
            raise KeyError(key)
        resources = {item: record.definition for item, record in self.base.definitions.items()}
        resources.update(self.changes)
        for removed in self.removals:
            resources.pop(removed, None)
        commands = tuple(item for item in resources.values() if isinstance(item, d.Command))
        scripts = tuple(item for item in resources.values() if isinstance(item, d.Script))
        kind = {DefinitionKind.VARIABLE: "variable", DefinitionKind.COMMAND: "command"}.get(
            key.kind
        )
        dependent = (
            usages(key.identity, commands=commands, scripts=scripts, kind=kind) if kind else ()
        )
        if dependent:
            raise DefinitionInUse(key, dependent)
        del self.changes[key]

    def remove(self, key: DefinitionKey) -> None:
        """Stage deletion; it takes effect only when the whole draft is saved."""
        if key not in self.base.definitions:
            self.remove_new(key)
            return
        resources = {item: record.definition for item, record in self.base.definitions.items()}
        resources.update(self.changes)
        for removed in self.removals:
            resources.pop(removed, None)
        commands = tuple(item for item in resources.values() if isinstance(item, d.Command))
        scripts = tuple(item for item in resources.values() if isinstance(item, d.Script))
        kind = {DefinitionKind.VARIABLE: "variable", DefinitionKind.COMMAND: "command"}.get(
            key.kind
        )
        dependent = (
            usages(key.identity, commands=commands, scripts=scripts, kind=kind) if kind else ()
        )
        if dependent:
            raise DefinitionInUse(key, dependent)
        self.changes.pop(key, None)
        self.removals[key] = DefinitionRemoval(key, self.base.definitions[key].revision)

    def affected_automations(self) -> tuple[str, ...]:
        """Return enabled automatic scripts affected by a command behavior change."""
        changed = set()
        for key, resource in self.changes.items():
            previous = self.base.definitions.get(key)
            if (
                isinstance(resource, d.Command)
                and previous is not None
                and isinstance(previous.definition, d.Command)
                and command_differences(resource, previous.definition)
            ):
                changed.add(resource.id)
        affected = []
        for key, record in self.base.definitions.items():
            if key in self.removals:
                continue
            script = self.changes.get(key, record.definition)
            if (
                isinstance(script, d.Script)
                and script.automatic_enabled
                and any(isinstance(node, d.AutomaticTrigger) for node in script.nodes)
                and any(
                    isinstance(node, d.RunCommand) and node.command_id in changed
                    for node in script.nodes
                )
            ):
                affected.append(script.id)
        return tuple(sorted(affected))

    def save(self, *, disable_automations: bool | None = None):
        """Save all draft resources, with an explicit choice for affected scripts."""
        affected = self.affected_automations()
        if affected and disable_automations is None:
            raise AutomationChoiceRequired(affected)
        proposed = dict(self.changes)
        if disable_automations:
            for script_id in affected:
                key = DefinitionKey(DefinitionKind.SCRIPT, script_id)
                script = proposed.get(key, self.base.definitions[key].definition)
                assert isinstance(script, d.Script)
                proposed[key] = replace(script, automatic_enabled=False)
        if not proposed and not self.removals:
            raise ValueError("The draft has no changes")
        resources = {key: record.definition for key, record in self.base.definitions.items()}
        resources.update(proposed)
        required = set()
        for resource in proposed.values():
            if isinstance(resource, d.Script):
                required.update(
                    DefinitionKey(DefinitionKind.COMMAND, node.command_id)
                    for node in resource.nodes
                    if isinstance(node, d.RunCommand)
                )
            elif isinstance(resource, d.Command):
                required.update(
                    DefinitionKey(DefinitionKind.VARIABLE, key) for key in resource.variables
                )
        for key in tuple(required):
            command = resources.get(key)
            if isinstance(command, d.Command):
                required.update(
                    DefinitionKey(DefinitionKind.VARIABLE, name) for name in command.variables
                )
        revisions = {
            key: self.base.definitions[key].revision
            for key in required - proposed.keys()
            if key in self.base.definitions
        }
        changes = tuple(
            DefinitionChange(
                resource,
                self.base.definitions[key].revision if key in self.base.definitions else None,
            )
            for key, resource in proposed.items()
        )
        command_changed = False
        for key, resource in proposed.items():
            previous = self.base.definitions.get(key)
            if isinstance(resource, d.Command) and previous is not None:
                original = previous.definition
                if isinstance(original, d.Command) and command_differences(resource, original):
                    command_changed = True
                    break
        saved = self.store.save_many(
            changes,
            expected_dependencies=revisions,
            expected_snapshot_revision=self.base.revision
            if command_changed or self.removals
            else None,
            removals=tuple(self.removals.values()),
        )
        self.base = self.store.snapshot()
        self.changes.clear()
        self.removals.clear()
        return saved
