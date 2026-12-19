"""Prepare a reviewed exchange for transactional repository publication."""

from snappy.domain import script_definitions as d
from snappy.model.script_management.definition_store import definition_key
from snappy.model.script_management.repository_edits import RepositoryEdit, repository_resource_path


def plan_repository_exchange(exchange: d.Exchange, snapshot) -> tuple[RepositoryEdit, ...]:
    """List new files, reusing identical definitions and refusing different ones.

    This is only a preview. The caller must pass the same snapshot to the
    transactional writer so another instance cannot silently change its basis.
    No Git operations are performed.
    """
    resources = (exchange.resource, *exchange.commands, *exchange.variables)
    existing = {
        definition_key(item.definition): item
        for item in snapshot.files
        if isinstance(item.definition, (d.Variable, d.Command, d.Script))
    }
    paths = {item.path for item in snapshot.files}
    seen = set()
    result = []
    for resource in resources:
        key = definition_key(resource)
        if key in seen:
            raise ValueError("Duplicate definition identity in exchange")
        seen.add(key)
        previous = existing.get(key)
        if previous is not None:
            if previous.definition != resource:
                raise ValueError(f"A different definition already exists: {key.identity}")
            continue
        path = repository_resource_path(key.kind.value, key.identity)
        if path in paths:
            raise ValueError("Repository destination file is already in use")
        paths.add(path)
        result.append(RepositoryEdit(path, None, resource))
    return tuple(result)


def verify_repository_snapshot(edits, reviewed) -> None:
    """Reject a checkout changed after definitions were reviewed for import."""
    expected = {item.path: item.revision for item in reviewed.files}
    actual = {item.path: item.revision for item in edits.inspect().files}
    if expected != actual:
        raise ValueError("Repository changed after the preview")


def missing_exchange_references(exchange: d.Exchange, snapshot) -> tuple[tuple[str, str], ...]:
    """List references still absent after adding the selected definitions."""
    resources = (exchange.resource, *exchange.commands, *exchange.variables)
    commands = {item.id for item in snapshot.content.commands}
    variables = {item.key for item in snapshot.content.variables}
    commands.update(item.id for item in resources if isinstance(item, d.Command))
    variables.update(item.key for item in resources if isinstance(item, d.Variable))
    missing = []
    for resource in resources:
        if isinstance(resource, d.Script):
            missing.extend(
                ("command", node.command_id)
                for node in resource.nodes
                if isinstance(node, d.RunCommand) and node.command_id not in commands
            )
        elif isinstance(resource, d.Command):
            missing.extend(("variable", key) for key in resource.variables if key not in variables)
    return tuple(dict.fromkeys(missing))
