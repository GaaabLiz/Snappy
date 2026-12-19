"""Prepare reviewed exchanges for transactional repository publication."""

from dataclasses import dataclass, fields, replace
from uuid import uuid4

from snappy.domain import script_definitions as d
from snappy.model.script_management.definition_store import DefinitionKey, definition_key
from snappy.model.script_management.repository_edits import RepositoryEdit, repository_resource_path


@dataclass(frozen=True)
class RepositoryCollision:
    """Different incoming and saved definitions with the same resource identity.

    ``impact`` names existing resources that keep referring to this identity if
    it is replaced. A copy receives a fresh identity and updates references in
    the same exchange; it does not modify any existing definition.
    """

    key: DefinitionKey
    path: str
    current: d.Variable | d.Command | d.Script
    incoming: d.Variable | d.Command | d.Script
    impact: tuple[str, ...]


def _resources(exchange):
    return (exchange.resource, *exchange.commands, *exchange.variables)


def _replacement_impact(resource, snapshot):
    commands = []
    if isinstance(resource, d.Command):
        commands = [resource.id]
    elif isinstance(resource, d.Variable):
        commands = [item.id for item in snapshot.content.commands if resource.key in item.variables]
    if not commands:
        return ()
    impact = []
    for command in snapshot.content.commands:
        if command.id in commands:
            impact.append(f"Command: {command.name} ({command.id})")
    for script in snapshot.content.scripts:
        if any(
            isinstance(node, d.RunCommand) and node.command_id in commands for node in script.nodes
        ):
            impact.append(f"Script: {script.name} ({script.id})")
    return tuple(impact)


def repository_exchange_collisions(
    exchange: d.Exchange, snapshot
) -> tuple[RepositoryCollision, ...]:
    """Describe changed identities in an export so the user can choose safely."""
    existing = {
        definition_key(item.definition): item
        for item in snapshot.files
        if isinstance(item.definition, (d.Variable, d.Command, d.Script))
    }
    seen = set()
    result = []
    for resource in _resources(exchange):
        key = definition_key(resource)
        if key in seen:
            raise ValueError("Duplicate definition identity in exchange")
        seen.add(key)
        previous = existing.get(key)
        if previous is not None and previous.definition != resource:
            result.append(
                RepositoryCollision(
                    key,
                    previous.path,
                    previous.definition,
                    resource,
                    _replacement_impact(previous.definition, snapshot),
                )
            )
    return tuple(result)


def _fresh_identity(resource, reserved):
    if isinstance(resource, d.Variable):
        base = f"{resource.key}_COPY"
        candidate, suffix = base, 2
        while definition_key(replace(resource, key=candidate)) in reserved:
            candidate, suffix = f"{base}_{suffix}", suffix + 1
        return candidate
    candidate = uuid4().hex
    while definition_key(replace(resource, id=candidate)) in reserved:
        candidate = uuid4().hex
    return candidate


def resolve_repository_exchange(exchange: d.Exchange, snapshot, resolutions):
    """Apply explicit ``copy`` or ``replace`` choices and prepare the edits.

    Identical definitions are reused automatically. Every differing identity
    must have an explicit choice. Copies remap included command and variable
    references; replacements retain the identity and expected file revision.
    """
    collisions = repository_exchange_collisions(exchange, snapshot)
    required = {item.key for item in collisions}
    if set(resolutions) != required:
        raise ValueError("Every different definition needs an explicit resolution")

    reserved = {
        definition_key(item.definition)
        for item in snapshot.files
        if isinstance(item.definition, (d.Variable, d.Command, d.Script))
    }
    reserved.update(definition_key(item) for item in _resources(exchange))
    copies = {}
    replacements = set()
    for collision in collisions:
        choice = resolutions[collision.key]
        if choice == "copy":
            original = collision.incoming
            if isinstance(original, d.Variable):
                copied = replace(original, key=_fresh_identity(original, reserved))
            else:
                copied = replace(original, id=_fresh_identity(original, reserved))
            copies[collision.key] = copied
            reserved.add(definition_key(copied))
        elif choice == "replace":
            replacements.add(collision.key)
        else:
            raise ValueError("Repository exchange was cancelled")

    command_ids = {
        key.identity: value.id for key, value in copies.items() if key.kind.value == "commands"
    }
    variable_keys = {
        key.identity: value.key for key, value in copies.items() if key.kind.value == "variables"
    }

    def remap(resource):
        resource = copies.get(definition_key(resource), resource)
        if isinstance(resource, d.Command):
            return replace(
                resource, variables=tuple(variable_keys.get(key, key) for key in resource.variables)
            )
        if isinstance(resource, d.Script):
            nodes = tuple(
                replace(node, command_id=command_ids.get(node.command_id, node.command_id))
                if isinstance(node, d.RunCommand)
                else node
                for node in resource.nodes
            )
            return replace(resource, nodes=nodes)
        return resource

    reviewed = d.Exchange(
        remap(exchange.resource),
        tuple(map(remap, exchange.commands)),
        tuple(map(remap, exchange.variables)),
    )
    if variable_keys:
        existing = {
            definition_key(item.definition): item
            for item in snapshot.files
            if isinstance(item.definition, (d.Variable, d.Command, d.Script))
        }

        def copy_command_if_rewired(command):
            key = definition_key(command)
            previous = existing.get(key)
            if (
                previous is not None
                and previous.definition != command
                and key not in required
                and any(value in variable_keys.values() for value in command.variables)
            ):
                identifier = _fresh_identity(command, reserved)
                command_ids[command.id] = identifier
                copied = replace(command, id=identifier)
                reserved.add(definition_key(copied))
                return copied
            return command

        resource = reviewed.resource
        if isinstance(resource, d.Command):
            resource = copy_command_if_rewired(resource)
        commands = tuple(copy_command_if_rewired(item) for item in reviewed.commands)
        if isinstance(resource, d.Script):
            nodes = tuple(
                replace(node, command_id=command_ids.get(node.command_id, node.command_id))
                if isinstance(node, d.RunCommand)
                else node
                for node in resource.nodes
            )
            resource = replace(resource, nodes=nodes)
        reviewed = replace(reviewed, resource=resource, commands=commands)
    # A copied command changes any included script that points to it. If that
    # script otherwise still has its saved identity, keep the saved script
    # untouched and publish the updated template as a second copy.
    if isinstance(reviewed.resource, d.Script) and command_ids:
        script_key = definition_key(reviewed.resource)
        previous = next(
            (
                item
                for item in snapshot.files
                if isinstance(item.definition, (d.Variable, d.Command, d.Script))
                and definition_key(item.definition) == script_key
            ),
            None,
        )
        if (
            previous is not None
            and previous.definition != reviewed.resource
            and script_key not in required
            and any(
                isinstance(node, d.RunCommand) and node.command_id in command_ids.values()
                for node in reviewed.resource.nodes
            )
        ):
            copied_script = replace(
                reviewed.resource, id=_fresh_identity(reviewed.resource, reserved)
            )
            reserved.add(definition_key(copied_script))
            reviewed = replace(reviewed, resource=copied_script)
    return reviewed, plan_repository_exchange(reviewed, snapshot, replacements=replacements)


def plan_repository_exchange(
    exchange: d.Exchange, snapshot, *, replacements=frozenset()
) -> tuple[RepositoryEdit, ...]:
    """List files to add or explicitly replace, reusing identical definitions.

    This is only a preview. Replacement paths carry their inspected revision,
    and the transactional writer checks it again before publishing any file.
    No Git operations are performed.
    """
    existing = {
        definition_key(item.definition): item
        for item in snapshot.files
        if isinstance(item.definition, (d.Variable, d.Command, d.Script))
    }
    paths = {item.path for item in snapshot.files}
    seen = set()
    used_replacements = set()
    result = []
    for resource in _resources(exchange):
        key = definition_key(resource)
        if key in seen:
            raise ValueError("Duplicate definition identity in exchange")
        seen.add(key)
        previous = existing.get(key)
        if previous is not None:
            if previous.definition == resource:
                continue
            if key not in replacements:
                raise ValueError(f"A different definition already exists: {key.identity}")
            used_replacements.add(key)
            result.append(RepositoryEdit(previous.path, previous.revision, resource))
            continue
        path = repository_resource_path(key.kind.value, key.identity)
        if path in paths:
            raise ValueError("Repository destination file is already in use")
        paths.add(path)
        result.append(RepositoryEdit(path, None, resource))
    if used_replacements != set(replacements):
        raise ValueError("Replacement choice does not match a changed definition")
    return tuple(result)


def repository_collision_differences(
    collision: RepositoryCollision,
) -> tuple[tuple[str, str, str], ...]:
    """Return field names and before/after values for a readable review dialog."""
    return tuple(
        (
            field.name,
            repr(getattr(collision.current, field.name)),
            repr(getattr(collision.incoming, field.name)),
        )
        for field in fields(collision.current)
        if getattr(collision.current, field.name) != getattr(collision.incoming, field.name)
    )


def verify_repository_snapshot(edits, reviewed) -> None:
    """Reject a checkout changed after definitions were reviewed for import."""
    expected = {item.path: item.revision for item in reviewed.files}
    actual = {item.path: item.revision for item in edits.inspect().files}
    if expected != actual:
        raise ValueError("Repository changed after the preview")


def missing_exchange_references(exchange: d.Exchange, snapshot) -> tuple[tuple[str, str], ...]:
    """List references still absent after adding the selected definitions."""
    resources = _resources(exchange)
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
