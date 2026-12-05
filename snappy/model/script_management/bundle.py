"""Read and write versioned Snappy script bundles without executing their contents."""

import json
import os
import zlib
from dataclasses import fields, is_dataclass, replace
from pathlib import Path
from types import UnionType
from typing import get_args, get_origin, get_type_hints
from uuid import uuid4

from loguru import logger
from pylizlib.core.os.filesystem.atomic import AtomicFile
from pylizlib.core.os.snap import SnapshotCatalogue

from snappy.application.i18n import tr
from snappy.model.script_management.domain import (
    CreateBackup,
    ReplaceLocation,
    ReplaceText,
    RunCommands,
    Script,
    ScriptConfiguration,
)
from snappy.model.script_management.shells import shell_path_key, shell_profiles
from snappy.model.script_management.storage import (
    decode_configuration,
    encode_configuration,
    validate_configuration,
)

SUFFIX = ".snappyscript"
_MAGIC = b"SNAPPY\x00SCRIPT\x01"
_LIMIT = 8 * 1024 * 1024


def _matches_type(value, annotation) -> bool:
    origin = get_origin(annotation)
    if origin is UnionType:
        return any(_matches_type(value, member) for member in get_args(annotation))
    if origin is tuple:
        return isinstance(value, tuple) and all(
            _matches_type(item, get_args(annotation)[0]) for item in value
        )
    if annotation in (int, bool):
        return type(value) is annotation
    if not isinstance(value, annotation):
        return False
    if is_dataclass(annotation):
        types = get_type_hints(annotation)
        return all(
            _matches_type(getattr(value, item.name), types[item.name])
            for item in fields(annotation)
        )
    return True


def _dependencies(config: ScriptConfiguration, script: Script) -> ScriptConfiguration:
    ids = set(script.action.command_ids) if isinstance(script.action, RunCommands) else set()
    commands = tuple(command for command in config.commands if command.id in ids)
    keys = {key for command in commands for key in command.variables}
    variables = tuple(variable for variable in config.variables if variable.key in keys)
    return ScriptConfiguration(variables, commands, (script,))


def export_script(path: Path, config: ScriptConfiguration, script: Script) -> None:
    logger.debug("Preparing script bundle for export script_id={}", script.id)
    bundle = _dependencies(config, script)
    validate_configuration(bundle)
    payload = json.dumps(encode_configuration(bundle), ensure_ascii=False).encode("utf-8")
    if len(payload) > _LIMIT:
        raise ValueError(tr("The script file is too large."))
    compressed = zlib.compress(payload)
    if len(compressed) > _LIMIT:
        raise ValueError(tr("The script file is too large."))
    AtomicFile.write_bytes(
        path,
        _MAGIC + compressed,
        opener=lambda file, flags, mode: AtomicFile.open_file(file, flags, mode & 0o600),
    )


def _read_bundle(path: Path) -> ScriptConfiguration:
    with path.open("rb") as source:
        data = source.read(_LIMIT + len(_MAGIC) + 1)
    if not data.startswith(_MAGIC):
        raise ValueError(tr("Unsupported Snappy script format."))
    try:
        if len(data) > _LIMIT + len(_MAGIC):
            raise ValueError
        inflater = zlib.decompressobj()
        payload = inflater.decompress(data[len(_MAGIC) :], _LIMIT + 1)
        if len(payload) > _LIMIT or not inflater.eof or inflater.unused_data:
            raise ValueError
        raw = json.loads(payload)
        decoded = decode_configuration(json.loads(payload))
        if (
            not _matches_type(decoded, ScriptConfiguration)
            or len(decoded.scripts) != 1
            or decoded != _dependencies(decoded, decoded.scripts[0])
        ):
            raise ValueError
        canonical = json.dumps(encode_configuration(decoded), sort_keys=True)
        if canonical != json.dumps(raw, sort_keys=True):
            raise ValueError
        return decoded
    except (zlib.error, ValueError, TypeError, KeyError, AttributeError, RecursionError) as error:
        logger.warning("Rejected invalid script bundle error_type={}", type(error).__name__)
        raise ValueError(tr("The Snappy script is invalid or incomplete.")) from error


def import_script(
    path: Path, config: ScriptConfiguration, catalogue: SnapshotCatalogue
) -> ScriptConfiguration:
    logger.debug("Checking script bundle format and local dependencies")
    bundle = _read_bundle(path)
    script = bundle.scripts[0]
    if not script.applies_to_catalogue(catalogue.path_catalogue):
        raise ValueError(tr("Open this script's catalogue before importing it."))
    ids = {*script.snapshot_ids, script.snapshot_id}
    action = script.action
    if isinstance(action, (ReplaceText, CreateBackup)):
        ids.add(action.snapshot_id)
    for snapshot_id in sorted(ids - {""}):
        snapshot = catalogue.get_by_id(snapshot_id)
        if snapshot is None:
            raise ValueError(tr("The script refers to a missing snapshot: {id}", id=snapshot_id))
        if (
            isinstance(action, ReplaceText)
            and action.location is ReplaceLocation.SNAPSHOT
            and action.snapshot_id == snapshot_id
            and action.folder_id
            and not any(folder.folder_id == action.folder_id for folder in snapshot.directories)
        ):
            raise ValueError(tr("The selected associated folder is unavailable."))
    profiles = {(shell_path_key(item.executable), item.family) for item in shell_profiles()}
    commands = {command.id: command for command in config.commands}
    variables = {variable.key: variable for variable in config.variables}
    for item in bundle.commands:
        executable = Path(item.executable)
        if (
            (shell_path_key(item.executable), item.shell) not in profiles
            or not executable.is_file()
            or not os.access(executable, os.X_OK)
        ):
            raise ValueError(
                tr("Configure the required shell before importing: {path}", path=item.executable)
            )
        if item.id in commands and commands[item.id] != item:
            raise ValueError(
                tr(
                    "A different command already uses the imported identifier: {name}",
                    name=item.name,
                )
            )
        commands[item.id] = item
    for variable in bundle.variables:
        if variable.key in variables and variables[variable.key] != variable:
            raise ValueError(
                tr("A different value already exists for variable {name}.", name=variable.key)
            )
        variables[variable.key] = variable
    script = replace(script, id=uuid4().hex, enabled=script.trigger is None)
    merged = ScriptConfiguration(
        tuple(variables.values()), tuple(commands.values()), (*config.scripts, script)
    )
    validate_configuration(merged)
    logger.debug(
        "Script bundle validated script_id={} commands={} variables={}",
        script.id,
        len(bundle.commands),
        len(bundle.variables),
    )
    return merged
