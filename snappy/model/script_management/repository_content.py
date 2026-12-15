"""Read and validate the shareable contents of a Snappy Git checkout.

This reader never executes a definition. A template may refer to a command or
variable that is not present; those references are returned for the interface
to explain when the template is used. The caller must serialize this read with
writes and Git operations before publishing the result to the interface.
"""

import os
import stat
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from pylizlib.core.os.filesystem.atomic import AtomicFile
from pylizlib.core.os.paths.safety import assert_no_link_components

from snappy.domain import script_definitions as d
from snappy.model.script_management.serialization import deserialize_resource
from snappy.model.script_management.validation import validate_template

_MAX_JSON_BYTES = 8 * 1024 * 1024
_KINDS = {"variables": d.Variable, "commands": d.Command, "scripts": d.Script}
_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {
    f"{prefix}{number}" for prefix in ("COM", "LPT") for number in range(1, 10)
}


@dataclass(frozen=True)
class MissingReference:
    """An absent command or variable referenced by a shareable definition."""

    owner: str
    kind: str
    identity: str


@dataclass(frozen=True)
class RepositoryContent:
    """Validated metadata, definitions and unresolved template references."""

    metadata: d.Repository
    variables: tuple[d.Variable, ...]
    commands: tuple[d.Command, ...]
    scripts: tuple[d.Script, ...]
    missing: tuple[MissingReference, ...]


def _portable_name(name: str) -> str:
    if (
        not name
        or name[-1] in " ."
        or any(ord(char) < 32 or char in '<>:"/\\|?*' for char in name)
        or name.split(".", 1)[0].upper() in _RESERVED
    ):
        raise ValueError(f"Unsupported repository filename: {name}")
    return unicodedata.normalize("NFC", name).casefold()


def _children(directory: Path):
    children = sorted(directory.iterdir(), key=lambda item: item.name)
    names = set()
    for child in children:
        name = _portable_name(child.name)
        if name in names:
            raise ValueError(f"Colliding repository filenames in {directory.name}")
        names.add(name)
        if child.is_symlink():
            raise ValueError(f"Links are not allowed in repositories: {child.name}")
        assert_no_link_components(child)
    return children


def _read(path: Path):
    assert_no_link_components(path)
    # Avoid blocking on pipes if an untrusted checkout contains a special file.
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError(f"Invalid repository file: {path.name}")
    descriptor = AtomicFile.open_file(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(descriptor, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > _MAX_JSON_BYTES:
            raise ValueError(f"Invalid or oversized repository file: {path.name}")
        data = stream.read(_MAX_JSON_BYTES + 1)
    if len(data) > _MAX_JSON_BYTES:
        raise ValueError(f"Oversized repository file: {path.name}")
    try:
        return deserialize_resource(data)
    except (TypeError, ValueError) as error:
        raise ValueError(f"Invalid repository file: {path.name}") from error


def read_repository(path: Path) -> RepositoryContent:
    """Validate one checkout and return its resources without changing it.

    Only ``repo.json``, the three resource directories and Git's own metadata
    directory are permitted. JSON types and identities must be unambiguous.
    Missing dependencies are reported separately and do not invalidate a
    structurally sound template.
    """
    path = Path(path).absolute()
    assert_no_link_components(path)
    if not path.is_dir():
        raise ValueError("Repository must be a directory")
    entries = {item.name: item for item in _children(path)}
    if set(entries) - {".git", "repo.json", *_KINDS} or "repo.json" not in entries:
        raise ValueError("Repository contains unsupported files or lacks repo.json")
    if ".git" in entries and not entries[".git"].is_dir():
        raise ValueError("Git metadata must be a directory")
    metadata = _read(entries["repo.json"])
    if type(metadata) is not d.Repository:
        raise ValueError("repo.json must contain repository metadata")
    resources = {}
    for kind, expected_type in _KINDS.items():
        items = []
        identities = set()
        if kind in entries:
            directory = entries[kind]
            if not directory.is_dir():
                raise ValueError(f"{kind} must be a directory")
            for file in _children(directory):
                if not file.name.endswith(".json") or not file.is_file():
                    raise ValueError(f"Unsupported repository file: {file.name}")
                value = _read(file)
                if type(value) is not expected_type:
                    raise ValueError(f"Incorrect resource type in {file.name}")
                try:
                    validate_template(value)
                except ValueError as error:
                    raise ValueError(f"Invalid template in {file.name}: {error}") from error
                identity = value.key if kind == "variables" else value.id
                if identity in identities:
                    raise ValueError(f"Duplicate {kind} identity: {identity}")
                identities.add(identity)
                items.append(value)
        resources[kind] = tuple(items)
    commands = {item.id: item for item in resources["commands"]}
    variables = {item.key for item in resources["variables"]}
    missing = []
    for command in commands.values():
        missing.extend(
            MissingReference(command.id, "variable", key)
            for key in command.variables
            if key not in variables
        )
    for script in resources["scripts"]:
        missing.extend(
            MissingReference(script.id, "command", node.command_id)
            for node in script.nodes
            if isinstance(node, d.RunCommand) and node.command_id not in commands
        )
    return RepositoryContent(
        metadata,
        resources["variables"],
        resources["commands"],
        resources["scripts"],
        tuple(missing),
    )
