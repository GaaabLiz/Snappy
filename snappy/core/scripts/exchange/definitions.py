"""Analyse local references and allocate fresh identities for imported resources."""

from dataclasses import replace
from uuid import uuid4

from snappy.core.scripts import domain as d
from snappy.core.scripts.definitions.store import DefinitionKey, DefinitionKind


def definition_impact(resource, resources):
    """List saved commands and scripts that keep referring to a replaced key."""
    commands = tuple(item for item in resources.values() if isinstance(item, d.Command))
    scripts = tuple(item for item in resources.values() if isinstance(item, d.Script))
    if isinstance(resource, d.Variable):
        affected = tuple(item for item in commands if resource.key in item.variables)
    elif isinstance(resource, d.Command):
        affected = tuple(item for item in commands if item.id == resource.id)
    else:
        return (), ()
    identities = {item.id for item in affected}
    dependent = tuple(
        script
        for script in scripts
        if any(
            isinstance(node, d.RunCommand) and node.command_id in identities
            for node in script.nodes
        )
    )
    return affected, dependent


def copy_local_definition(resource, resources):
    """Give an imported variable or command a fresh, valid local identity."""
    keys = set(resources)
    if isinstance(resource, d.Variable):
        base = f"{resource.key}_COPY"
        identity, suffix = base, 2
        key = DefinitionKey(DefinitionKind.VARIABLE, identity)
        while key in keys:
            identity, suffix = f"{base}_{suffix}", suffix + 1
            key = DefinitionKey(DefinitionKind.VARIABLE, identity)
        return replace(resource, key=identity)
    identity = uuid4().hex
    key = DefinitionKey(DefinitionKind.COMMAND, identity)
    while key in keys:
        identity = uuid4().hex
        key = DefinitionKey(DefinitionKind.COMMAND, identity)
    return replace(resource, id=identity)
