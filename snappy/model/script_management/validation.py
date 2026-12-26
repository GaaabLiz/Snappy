"""Validate script definitions, dependencies, and local configuration."""

import codecs
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import PurePosixPath, PureWindowsPath

from snappy.domain import script_definitions as d
from snappy.model.script_management.local_path_rules import (
    relative_entry_parts,
    validate_absolute_path,
)
from snappy.model.script_management.node_data import validate_graph


@dataclass(frozen=True)
class ValidationProblem:
    """A specific problem found while checking a definition.

    ``code`` is a stable machine-readable reason such as ``missing_command``;
    ``resource`` identifies the affected script, command or variable and
    ``detail`` describes the problem. ``node_id`` and ``trigger_id`` locate
    the incompatible pair when applicable. This is a validation result, not
    a GitHub issue or an exception; callers can display several at once.
    """

    code: str
    resource: str
    detail: str
    node_id: str = ""
    trigger_id: str = ""


def _text(value, label, *, required=False):
    if not isinstance(value, str) or "\x00" in value or (required and not value.strip()):
        raise ValueError(f"Invalid {label}")


def _metadata(resource):
    for key in ("created_at", "modified_at"):
        value = getattr(resource, key)
        if not isinstance(value, datetime) or value.utcoffset() != timedelta(0):
            raise ValueError("Timestamp must be UTC")
    for key in ("name", "author", "description", "notes"):
        if hasattr(resource, key):
            _text(getattr(resource, key), key, required=key == "name")


def _unique(values, label):
    if len(values) != len(set(values)):
        raise ValueError(f"Duplicate {label}")


def _key(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", value):
        raise ValueError("Invalid variable key")


def validate_file_target(target):
    if not isinstance(target, d.FileTarget):
        raise ValueError("File target is required")
    _text(target.path, "file path", required=True)
    for value in (target.catalogue_id, target.snapshot_id, target.folder_id):
        _text(value, "target reference")
    if target.location is d.FileLocation.SNAPSHOT_FOLDER:
        if not target.folder_id:
            raise ValueError("Folder reference is required")
        if target.association_source is d.AssociationSource.CONFIGURED_SNAPSHOT:
            if not target.catalogue_id or not target.snapshot_id:
                raise ValueError("Configured target needs catalogue and snapshot")
        elif target.catalogue_id or target.snapshot_id:
            raise ValueError("Event target cannot specify a configured snapshot")
    elif target.catalogue_id or target.snapshot_id or target.folder_id:
        raise ValueError("Unexpected snapshot references")
    if target.location is not d.FileLocation.LOCAL:
        path = PurePosixPath(target.path)
        if (
            path.is_absolute()
            or path.as_posix() != target.path
            or target.path == "."
            or ".." in path.parts
            or "\\" in target.path
            or ":" in target.path
        ):
            raise ValueError("Expected a relative file path")
    elif not (
        PurePosixPath(target.path).is_absolute() or PureWindowsPath(target.path).is_absolute()
    ):
        raise ValueError("Expected an absolute local path")


def validate_structure(resource, *, node_id=None):
    """Reject invalid definitions, independently of missing dependencies."""
    if type(resource) is d.Variable:
        d.validate_variable(resource)
        return
    if type(resource) is d.Repository:
        _metadata(resource)
        return
    if type(resource) is d.Command:
        _metadata(resource)
        for name in ("id", "text", "shell", "executable"):
            _text(getattr(resource, name), name, required=True)
        if type(resource.timeout_seconds) is not int or resource.timeout_seconds < 1:
            raise ValueError("Invalid timeout")
        if type(resource.load_profile) is not bool or type(resource.interactive) is not bool:
            raise ValueError("Invalid command options")
        if resource.output_encoding:
            try:
                codecs.getincrementaldecoder(resource.output_encoding)
            except (LookupError, TypeError) as error:
                raise ValueError("Invalid output encoding") from error
        for key in resource.variables:
            _key(key)
        _unique(resource.variables, "variable references")
        return
    if type(resource) is d.Exchange:
        if type(resource.resource) not in (d.Variable, d.Command, d.Script):
            raise ValueError("Invalid exchange resource")
        validate_structure(resource.resource)
        for item in (*resource.commands, *resource.variables):
            validate_structure(item)
        if any(type(x) is not d.Command for x in resource.commands) or any(
            type(x) is not d.Variable for x in resource.variables
        ):
            raise ValueError("Invalid exchange dependencies")
        command_ids = [item.id for item in resource.commands]
        variable_keys = [item.key for item in resource.variables]
        if isinstance(resource.resource, d.Command):
            command_ids.append(resource.resource.id)
        if isinstance(resource.resource, d.Variable):
            variable_keys.append(resource.resource.key)
        _unique(command_ids, "command IDs")
        _unique(variable_keys, "variable keys")
        return
    if type(resource) is not d.Script:
        raise ValueError("Unknown resource")
    if node_id is None:
        _metadata(resource)
        _text(resource.id, "script ID", required=True)
        _text(resource.working_directory, "working directory")
        if type(resource.stop_on_error) is not bool or type(resource.automatic_enabled) is not bool:
            raise ValueError("Invalid script options")
        if resource.provenance is not None:
            for value in (
                resource.provenance.repository,
                resource.provenance.template_id,
                resource.provenance.revision,
            ):
                _text(value, "provenance", required=True)
        valid_icon = isinstance(resource.icon, d.ScriptIcon) or (
            isinstance(resource.icon, str)
            and re.fullmatch(r"fluent:[A-Z][A-Z0-9_]{0,63}", resource.icon)
        )
        if not valid_icon or not isinstance(resource.color, d.ScriptColor):
            raise ValueError("Invalid script appearance")
    _unique([node.id for node in resource.nodes], "node IDs")
    if sum(type(node) is d.ManualTrigger for node in resource.nodes) > 1:
        raise ValueError("Only one manual trigger is allowed")
    validate_graph(resource)
    for node in resource.nodes:
        if node_id is not None and node.id != node_id:
            continue
        _validate_node(resource, node, _raise_validation)


def _raise_validation(message):
    raise ValueError(message)


def _validate_node(resource, node, report):
    def check(validator, *args, **kwargs):
        try:
            validator(*args, **kwargs)
        except ValueError as error:
            report(str(error))

    bound = {item.field for item in resource.field_bindings if item.node_id == node.id}
    if type(node) not in (
        d.ManualTrigger,
        d.AutomaticTrigger,
        d.ReplaceText,
        d.ReplaceRegex,
        d.SetIni,
        d.SetJson,
        d.CreateBackup,
        d.InstallSnapshot,
        d.ExtractZip,
        d.ReplaceLocalEntry,
        d.RunCommand,
        d.InputNode,
        d.ShowAlert,
    ):
        report("Unknown node")
        return
    check(_text, node.id, "node ID", required=True)
    check(_text, node.name, "node name", required=True)
    check(_text, node.description, "node description")
    if isinstance(node, d.InputNode):
        if not isinstance(node.value_type, d.NodeValueType):
            report("Invalid input type")
        check(_text, node.prompt, "input prompt")
    elif isinstance(node, d.ShowAlert):
        check(_text, node.message, "alert message", required="message" not in bound)
    elif isinstance(node, d.AutomaticTrigger):
        if node.catalogue_scope is d.CatalogueScope.SELECTED and not node.catalogue_id:
            report("Selected catalogue is required")
        if node.catalogue_scope is d.CatalogueScope.ALL and node.catalogue_id:
            report("All-catalogue filter cannot specify catalogue")
        for value in (*node.snapshot_ids, *node.snapshot_tags):
            check(_text, value, "snapshot filter", required=True)
        check(_unique, node.snapshot_ids, "snapshot filters")
        check(_unique, node.snapshot_tags, "tag filters")
        if node.snapshot_ids and node.catalogue_scope is d.CatalogueScope.ALL:
            report("Snapshot IDs require a selected catalogue")
    elif isinstance(node, (d.ReplaceText, d.ReplaceRegex, d.SetIni, d.SetJson)):
        if "path" not in bound:
            check(validate_file_target, node.target)
        if isinstance(node, d.ReplaceText):
            check(_text, node.find, "search text", required="find" not in bound)
            check(_text, node.replacement, "replacement")
        elif isinstance(node, d.ReplaceRegex):
            check(_text, node.pattern, "regex", required="pattern" not in bound)
            check(_text, node.replacement, "replacement")
            if type(node.first_only) is not bool:
                report("Invalid regex option")
            try:
                import regex

                if "pattern" not in bound:
                    regex.compile(node.pattern)
            except regex.error:
                report("Invalid regex")
        elif isinstance(node, d.SetIni):
            check(_text, node.section, "INI section", required="section" not in bound)
            check(_text, node.key, "INI key", required="key" not in bound)
            check(_text, node.value, "INI value")
        else:
            check(_text, node.key, "JSON key", required="key" not in bound)
    elif isinstance(node, d.ReplaceLocalEntry):
        if "source_directory" not in bound:
            check(validate_absolute_path, node.source_directory, "Source folder")
        check(relative_entry_parts, node.relative_path)
        check(validate_absolute_path, node.destination, "Destination path")
    elif isinstance(node, d.ExtractZip):
        check(_text, node.archive, "ZIP archive path", required="archive" not in bound)
        if (
            not isinstance(node.destination, d.ZipDestination)
            or type(node.replace_contents) is not bool
        ):
            report("Invalid ZIP extraction options")
        check(_text, node.custom_directory, "ZIP destination")
        if node.destination is d.ZipDestination.CUSTOM and not (
            PurePosixPath(node.custom_directory).is_absolute()
            or PureWindowsPath(node.custom_directory).is_absolute()
        ):
            report("The ZIP destination must be an absolute path")
    elif isinstance(node, d.InstallSnapshot):
        check(_text, node.catalogue_id, "catalogue", required=True)
        check(_text, node.snapshot_id, "snapshot", required=True)
    elif isinstance(node, d.CreateBackup):
        if (
            not isinstance(node.source, d.TargetSource)
            or not isinstance(node.backup_type, d.BackupType)
            or type(node.include_previous_versions) is not bool
        ):
            report("Invalid backup settings")
        elif node.include_previous_versions and node.source is not d.TargetSource.LOCAL_FOLDER:
            report("Previous versions can only be included in a local folder backup")
        if node.source is d.TargetSource.LOCAL_FOLDER:
            if node.catalogue_id or node.snapshot_id or "snapshot" in bound:
                report("A local folder backup cannot use a snapshot")
            check(validate_absolute_path, node.local_folder, "Local folder")
            check(validate_absolute_path, node.backup_directory, "Backup directory")
            return
        if node.local_folder or node.backup_directory:
            report("A snapshot backup cannot specify local backup paths")
        if "snapshot" in bound:
            return
        if node.source is d.TargetSource.CONFIGURED:
            check(_text, node.catalogue_id, "catalogue", required=True)
            check(_text, node.snapshot_id, "snapshot", required=True)
        elif node.catalogue_id or node.snapshot_id:
            report("Event backup cannot specify a configured snapshot")
    elif isinstance(node, d.RunCommand):
        check(_text, node.command_id, "command reference", required=True)


def find_reference_problems(resource, commands=(), variables=()):
    """Find missing commands and variables without rejecting a valid template.

    Returns structured ``ValidationProblem`` objects. An empty tuple means the
    provided dependencies resolve; it does not check the local environment.
    """
    if isinstance(resource, d.Exchange):
        commands = (*commands, *resource.commands)
        variables = (*variables, *resource.variables)
        resource = resource.resource
    commands = tuple(commands)
    variables = tuple(variables)
    _unique([item.id for item in commands], "command IDs")
    _unique([item.key for item in variables], "variable keys")
    command_map = {item.id: item for item in commands}
    variable_map = {item.key: item for item in variables}
    problems = []
    used = []
    if isinstance(resource, d.Command):
        used.append(resource)
    elif isinstance(resource, d.Script):
        for node in resource.nodes:
            if isinstance(node, d.RunCommand):
                if node.command_id not in command_map:
                    problems.append(
                        ValidationProblem("missing_command", resource.id, node.command_id, node.id)
                    )
                else:
                    used.append(command_map[node.command_id])
    for command in used:
        for key in command.variables:
            if key not in variable_map:
                problems.append(ValidationProblem("missing_variable", command.id, key))
    return tuple(problems)


def find_local_problems(
    resource, commands=(), variables=(), *, available_shells=None, available_catalogues=None
):
    """Return problems preventing a definition from being saved locally.

    Each returned ``ValidationProblem`` identifies what needs correction.
    ``available_shells``, if supplied, is a set of (shell, executable) pairs.
    ``available_catalogues``, if supplied, maps catalogue IDs to snapshot IDs.
    Runtime existence and identity checks remain the caller's responsibility.
    """
    validate_structure(resource)
    return _find_local_problems(
        resource,
        commands,
        variables,
        available_shells=available_shells,
        available_catalogues=available_catalogues,
    )


def find_editor_problems(
    script, commands=(), variables=(), *, available_shells=None, available_catalogues=None
):
    """Report independent draft issues, including structurally incomplete nodes."""
    from dataclasses import replace

    problems = []
    try:
        validate_structure(replace(script, nodes=(), data_links=(), field_bindings=()))
    except ValueError as error:
        problems.append(ValidationProblem("structure", script.id, str(error)))
    try:
        validate_graph(script)
    except ValueError as error:
        problems.append(ValidationProblem("structure", script.id, str(error)))
    for node in script.nodes:

        def report(message):
            problems.append(ValidationProblem("structure", script.id, message, node.id))

        _validate_node(script, node, report)
    local = _find_local_problems(
        script,
        commands,
        variables,
        available_shells=available_shells,
        available_catalogues=available_catalogues,
    )
    command_nodes = {}
    for node in script.nodes:
        if isinstance(node, d.RunCommand):
            command_nodes.setdefault(node.command_id, []).append(node.id)
    for problem in local:
        if problem.code == "missing_command" and not problem.detail:
            continue
        if problem.code in {"missing_variable", "shell_path", "shell_unavailable", "missing_value"}:
            identity = problem.resource
            destinations = command_nodes.get(identity, [])
            if problem.code == "missing_value":
                destinations = [
                    node_id
                    for command in commands
                    if identity in command.variables
                    for node_id in command_nodes.get(command.id, ())
                ]
            problems.extend(replace(problem, node_id=node_id) for node_id in destinations)
        else:
            problems.append(problem)
    return tuple(dict.fromkeys(problems))


def _find_local_problems(resource, commands, variables, *, available_shells, available_catalogues):
    problems = list(find_reference_problems(resource, commands, variables))
    if isinstance(resource, d.Variable):
        if resource.value is None:
            problems.append(
                ValidationProblem("missing_value", resource.key, "Variable value is required")
            )
        return tuple(problems)
    if isinstance(resource, d.Exchange):
        commands = (*commands, *resource.commands)
        variables = (*variables, *resource.variables)
        resource = resource.resource
    for dependency in (*commands, *variables):
        validate_structure(dependency)
    if isinstance(resource, d.Variable):
        if resource.value is None:
            problems.append(
                ValidationProblem("missing_value", resource.key, "Variable value is required")
            )
        return tuple(problems)
    used_commands = []
    if isinstance(resource, d.Command):
        used_commands = [resource]
    elif isinstance(resource, d.Script):
        triggers = [n for n in resource.nodes if isinstance(n, d.Trigger)]
        actions = [n for n in resource.nodes if isinstance(n, d.Action)]
        if not triggers:
            problems.append(
                ValidationProblem(
                    "missing_trigger", resource.id, "At least one trigger is required"
                )
            )
        if not actions:
            problems.append(
                ValidationProblem("missing_action", resource.id, "At least one action is required")
            )
        if resource.working_directory and not (
            PurePosixPath(resource.working_directory).is_absolute()
            or PureWindowsPath(resource.working_directory).is_absolute()
        ):
            problems.append(
                ValidationProblem(
                    "working_directory", resource.id, "Working directory must be absolute"
                )
            )
        command_map = {c.id: c for c in commands}
        used_commands = [
            command_map[n.command_id]
            for n in actions
            if isinstance(n, d.RunCommand) and n.command_id in command_map
        ]
        if available_catalogues is not None:
            for node in resource.nodes:
                catalogue_id = ""
                snapshot_ids = ()
                bound = {item.field for item in resource.field_bindings if item.node_id == node.id}
                if (
                    isinstance(node, d.AutomaticTrigger)
                    and node.catalogue_scope is d.CatalogueScope.SELECTED
                ):
                    catalogue_id, snapshot_ids = node.catalogue_id, node.snapshot_ids
                elif isinstance(node, d.InstallSnapshot):
                    catalogue_id, snapshot_ids = node.catalogue_id, (node.snapshot_id,)
                elif (
                    isinstance(node, d.CreateBackup)
                    and node.source is d.TargetSource.CONFIGURED
                    and "snapshot" not in bound
                ):
                    catalogue_id, snapshot_ids = node.catalogue_id, (node.snapshot_id,)
                elif (
                    isinstance(node, (d.ReplaceText, d.ReplaceRegex, d.SetIni, d.SetJson))
                    and "path" not in bound
                    and node.target is not None
                    and node.target.location is d.FileLocation.SNAPSHOT_FOLDER
                    and node.target.association_source is d.AssociationSource.CONFIGURED_SNAPSHOT
                ):
                    catalogue_id, snapshot_ids = (
                        node.target.catalogue_id,
                        (node.target.snapshot_id,),
                    )
                if catalogue_id and catalogue_id not in available_catalogues:
                    problems.append(
                        ValidationProblem("missing_catalogue", resource.id, catalogue_id, node.id)
                    )
                elif catalogue_id:
                    for snapshot_id in snapshot_ids:
                        if snapshot_id not in available_catalogues[catalogue_id]:
                            problems.append(
                                ValidationProblem(
                                    "missing_snapshot", resource.id, snapshot_id, node.id
                                )
                            )
        for trigger in triggers:
            for action in actions:
                bound = {
                    item.field for item in resource.field_bindings if item.node_id == action.id
                }
                reason = (
                    ""
                    if bound.intersection({"path", "snapshot"})
                    else _incompatibility(trigger, action)
                )
                if reason:
                    problems.append(
                        ValidationProblem(
                            "incompatible_trigger", resource.id, reason, action.id, trigger.id
                        )
                    )
    for command in used_commands:
        if not (
            PurePosixPath(command.executable).is_absolute()
            or PureWindowsPath(command.executable).is_absolute()
        ):
            problems.append(
                ValidationProblem("shell_path", command.id, "Shell path must be absolute")
            )
        if (
            available_shells is not None
            and (command.shell, command.executable) not in available_shells
        ):
            problems.append(
                ValidationProblem("shell_unavailable", command.id, "Shell profile is unavailable")
            )
        for key in command.variables:
            variable = next((v for v in variables if v.key == key), None)
            if variable is not None and variable.value is None:
                problems.append(
                    ValidationProblem("missing_value", key, "Variable value is required")
                )
    return tuple(problems)


def _incompatibility(trigger, action):
    target = (
        action.target
        if isinstance(action, (d.ReplaceText, d.ReplaceRegex, d.SetIni, d.SetJson))
        else None
    )
    event_source = (
        isinstance(action, d.CreateBackup) and action.source is d.TargetSource.EVENT
    ) or (
        target is not None
        and target.location is d.FileLocation.SNAPSHOT_FOLDER
        and target.association_source is not d.AssociationSource.CONFIGURED_SNAPSHOT
    )
    installation = (
        target is not None
        and target.location is d.FileLocation.SNAPSHOT_FOLDER
        and target.association_source is d.AssociationSource.INSTALLATION
    )
    if installation and (
        not isinstance(trigger, d.AutomaticTrigger)
        or trigger.event is not d.EventType.SNAPSHOT_INSTALLED
    ):
        return "Installation associations require an installation trigger"
    if event_source and not isinstance(trigger, d.AutomaticTrigger):
        return "Event snapshot requires an automatic trigger"
    if event_source and not d.EVENT_CAPABILITIES[trigger.event].live_snapshot:
        return "Event does not guarantee a live snapshot"
    catalogue_id = ""
    if isinstance(action, d.CreateBackup) and action.source is d.TargetSource.CONFIGURED:
        catalogue_id = action.catalogue_id
    if (
        target is not None
        and target.location is d.FileLocation.SNAPSHOT_FOLDER
        and target.association_source is d.AssociationSource.CONFIGURED_SNAPSHOT
    ):
        catalogue_id = target.catalogue_id
    if (
        catalogue_id
        and isinstance(trigger, d.AutomaticTrigger)
        and (
            trigger.catalogue_scope is d.CatalogueScope.ALL or trigger.catalogue_id != catalogue_id
        )
    ):
        return "Configured snapshot requires the matching catalogue filter"
    return ""


def validate_filenames(names):
    """Reject unsafe names and collisions across supported filesystems."""
    seen = set()
    reserved = {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
    for name in names:
        if (
            not isinstance(name, str)
            or not name
            or name in (".", "..")
            or name[-1] in " ."
            or any(ord(c) < 32 or c in '<>:"/\\|?*' for c in name)
            or name.split(".")[0].upper() in reserved
        ):
            raise ValueError("Unsafe filename")
        key = unicodedata.normalize("NFC", unicodedata.normalize("NFC", name).casefold())
        if key in seen:
            raise ValueError("Filename collision")
        seen.add(key)


class ScriptTemplateValidationError(ValueError):
    """A shared template has one or more invalid script settings."""

    def __init__(self, problems):
        self.problems = tuple(problems)
        super().__init__("; ".join(issue.detail for issue in self.problems))


def validate_template(resource):
    """Reject incompatible script templates while allowing missing dependencies.

    Repository templates do not need this computer's shells, catalogues or
    variable values. Their triggers and actions must nevertheless be mutually
    compatible, and a template must have at least one of each.
    """
    validate_structure(resource)
    if not isinstance(resource, d.Script):
        return
    required = {"missing_trigger", "missing_action", "working_directory", "incompatible_trigger"}
    problems = tuple(issue for issue in find_local_problems(resource) if issue.code in required)
    if problems:
        raise ScriptTemplateValidationError(problems)


def validate_event_context(context: d.EventContext) -> None:
    """Validate producer data for the event-to-action boundary."""
    if not isinstance(context.event, d.EventType):
        raise ValueError("Invalid event")
    _text(context.catalogue_id, "catalogue", required=True)
    if context.event not in (d.EventType.BACKUP_DELETED,) and context.snapshot is None:
        raise ValueError("Event requires snapshot data")
    if context.event is d.EventType.SNAPSHOT_DUPLICATED:
        if context.source is None:
            raise ValueError("Duplication requires source and result")
    elif context.source is not None:
        raise ValueError("Unexpected source snapshot")
    if context.event is not d.EventType.SNAPSHOT_INSTALLED and context.associations:
        raise ValueError("Associations belong to installation events")
    for snapshot in (context.snapshot, context.source):
        if snapshot is not None:
            _text(snapshot.id, "snapshot ID", required=True)
            _text(snapshot.name, "snapshot name", required=True)
            _text(snapshot.incarnation_id, "snapshot incarnation")
            for tag in snapshot.tags:
                _text(tag, "tag", required=True)
    for association in context.associations:
        _text(association.folder_id, "folder ID", required=True)
        _text(association.path, "association path", required=True)
        _text(association.installation_id, "installation identity")
    _unique([item.folder_id for item in context.associations], "association IDs")
    if context.event is d.EventType.BACKUP_DELETED:
        _text(context.backup_id, "backup ID", required=True)
        _text(context.associated_snapshot_id, "associated snapshot ID", required=True)
    elif context.backup_id or context.associated_snapshot_id:
        raise ValueError("Unexpected backup ID")
    if context.archive_path and context.event is not d.EventType.BACKUP_CREATED:
        raise ValueError("Unexpected archive path")
