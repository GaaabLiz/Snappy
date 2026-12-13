"""Coordinated storage of individual script definitions.

The caller chooses an existing data root. No application profile or catalogue is
opened by this module. Each resource has a stable, opaque filename and a
revision derived from the exact published bytes. All cooperating readers and
writers use the same native lock and never access values through the log.
"""

from __future__ import annotations

import hashlib
import stat
import time
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from pylizlib.core.os.filesystem.atomic import AtomicFile
from pylizlib.core.os.filesystem.locking import FileLock, FileLockBusyError
from pylizlib.core.os.paths.safety import assert_no_link_components

from snappy.domain import script_definitions as definitions
from snappy.model.script_management.serialization import deserialize_resource, serialize_resource
from snappy.model.script_management.validation import find_local_problems


class DefinitionKind(StrEnum):
    """The three independently stored and identified kinds of definition."""

    VARIABLE = "variables"
    COMMAND = "commands"
    SCRIPT = "scripts"


Definition = definitions.Variable | definitions.Command | definitions.Script


@dataclass(frozen=True)
class DefinitionKey:
    """Resource kind and stable identity: variable key, command ID, or script ID."""

    kind: DefinitionKind
    identity: str


@dataclass(frozen=True)
class StoredDefinition:
    """A definition together with the revision to supply when editing it.

    ``revision`` is a digest of its complete serialized bytes. It is an opaque
    concurrency token, not a timestamp or a copy of the value.
    """

    key: DefinitionKey
    definition: Definition
    revision: str


@dataclass(frozen=True)
class UnavailableDefinition:
    """A file or dependent definition that cannot be used safely.

    ``filename`` identifies a corrupt file without interpreting its contents;
    ``key`` is available for a well-formed definition with missing dependencies.
    ``reason`` describes the problem without exposing local variable values.
    """

    filename: str
    reason: str
    key: DefinitionKey | None = None


@dataclass(frozen=True)
class DefinitionSnapshot:
    """Consistent view of available resources and isolated unavailable entries."""

    definitions: dict[DefinitionKey, StoredDefinition]
    unavailable: tuple[UnavailableDefinition, ...] = ()


class RevisionConflict(Exception):
    """The file changed after it was read; the caller can keep its draft.

    ``expected`` and ``actual`` are opaque digests, or None when absent.
    """

    def __init__(self, key: DefinitionKey, expected: str | None, actual: str | None):
        super().__init__(f"Definition {key.kind.value}/{key.identity} changed")
        self.key = key
        self.expected = expected
        self.actual = actual


class DefinitionValidationError(ValueError):
    """A definition cannot be saved because its configuration is incomplete."""

    def __init__(self, key: DefinitionKey, problems):
        super().__init__(f"Definition {key.kind.value}/{key.identity} is not valid locally")
        self.key = key
        self.problems = tuple(problems)


class DefinitionUnavailableError(RuntimeError):
    """A requested resource exists but cannot be safely read or validated."""


def definition_key(resource: Definition) -> DefinitionKey:
    """Return the immutable identity used for storage and references."""
    if type(resource) is definitions.Variable:
        return DefinitionKey(DefinitionKind.VARIABLE, resource.key)
    if type(resource) is definitions.Command:
        return DefinitionKey(DefinitionKind.COMMAND, resource.id)
    if type(resource) is definitions.Script:
        return DefinitionKey(DefinitionKind.SCRIPT, resource.id)
    raise ValueError("Only script, command, and variable definitions can be stored")


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _private_open(path: Path, flags: int, mode: int = 0o600) -> int:
    return AtomicFile.open_file(path, flags, mode & 0o600)


class DefinitionStore:
    """Read and publish definitions below an explicitly selected data root.

    Layout: ``scripts/definitions/<kind>/``, ``scripts/execution/``, and a
    separate ``repositories/`` directory. No old aggregate format is read.
    A persistent lock sidecar coordinates threads, windows, and processes.
    A caller must supply the revision it observed; None means the file must not
    already exist. Public operations acquire the native lock before reading.

    Args:
        data_root: Existing directory belonging to the caller's data profile.
        lock_timeout: Maximum seconds to wait for another cooperating process.
    """

    def __init__(self, data_root: Path, *, lock_timeout: float = 5.0):
        self.root = Path(data_root).absolute()
        if lock_timeout < 0:
            raise ValueError("Lock timeout must not be negative")
        self.lock_timeout = lock_timeout
        assert_no_link_components(self.root)
        info = self.root.lstat()
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError("Data root must be a real existing directory")
        self._root_identity = (info.st_dev, info.st_ino)
        self.scripts_dir = self.root / "scripts"
        self.definitions_dir = self.scripts_dir / "definitions"
        self.execution_dir = self.scripts_dir / "execution"
        self.repositories_dir = self.root / "repositories"
        self.history_path = self.scripts_dir / "history.db"
        self._ensure_directory(self.scripts_dir)
        self._lock_path = self.scripts_dir / ".definitions.lock"
        with self._lock():
            for path in (self.definitions_dir, self.execution_dir, self.repositories_dir):
                self._ensure_directory(path)
            for kind in DefinitionKind:
                self._ensure_directory(self.definitions_dir / kind.value)

    def _check_root(self) -> None:
        assert_no_link_components(self.root)
        current = self.root.lstat()
        if (
            not stat.S_ISDIR(current.st_mode)
            or (current.st_dev, current.st_ino) != self._root_identity
        ):
            raise ValueError("Data root changed or is no longer a directory")

    def _ensure_directory(self, path: Path) -> None:
        self._check_root()
        if not path.is_relative_to(self.root):
            raise ValueError("Directory is outside the data root")
        assert_no_link_components(path)
        path.mkdir(mode=0o700, exist_ok=True)
        current = path.lstat()
        if not stat.S_ISDIR(current.st_mode):
            raise ValueError("Managed path is not a real directory")
        assert_no_link_components(path)
        self._check_root()

    def _check_path(self, path: Path) -> None:
        self._check_root()
        if not path.is_relative_to(self.root):
            raise ValueError("Path is outside the data root")
        assert_no_link_components(path)

    def _lock(self):
        from contextlib import contextmanager

        @contextmanager
        def acquire():
            started = time.monotonic()
            while True:
                self._check_path(self._lock_path)
                lock = FileLock(self._lock_path)
                try:
                    lock.__enter__()
                    break
                except FileLockBusyError:
                    if time.monotonic() - started >= self.lock_timeout:
                        raise
                    time.sleep(min(0.02, max(0, self.lock_timeout - (time.monotonic() - started))))
            try:
                self._check_path(self._lock_path)
                yield
            finally:
                lock.__exit__(None, None, None)

        return acquire()

    def _path(self, key: DefinitionKey) -> Path:
        if (
            not isinstance(key.kind, DefinitionKind)
            or not isinstance(key.identity, str)
            or not key.identity
        ):
            raise ValueError("Invalid definition identity")
        # Hashing gives a stable filename independent of spelling, separators,
        # reserved Windows names, case folding, and Unicode normalization.
        name = _digest(key.identity.encode("utf-8")) + ".json"
        return self.definitions_dir / key.kind.value / name

    def _read_bytes(self, path: Path) -> bytes:
        self._check_path(path)
        return AtomicFile.read_bytes(path)

    def _snapshot_unlocked(self) -> DefinitionSnapshot:
        entries: dict[DefinitionKey, StoredDefinition] = {}
        unavailable: list[UnavailableDefinition] = []
        for kind in DefinitionKind:
            directory = self.definitions_dir / kind.value
            self._check_path(directory)
            for path in sorted(directory.glob("*.json")):
                try:
                    data = self._read_bytes(path)
                    definition = deserialize_resource(data)
                    key = definition_key(definition)
                    if key.kind is not kind or self._path(key).name != path.name or key in entries:
                        raise ValueError("Definition identity does not match its file")
                    entries[key] = StoredDefinition(key, definition, _digest(data))
                except (ValueError, OSError, TypeError) as error:
                    unavailable.append(
                        UnavailableDefinition(
                            str(path.relative_to(self.root)), type(error).__name__
                        )
                    )
        commands = tuple(
            item.definition for item in entries.values() if item.key.kind is DefinitionKind.COMMAND
        )
        variables = tuple(
            item.definition for item in entries.values() if item.key.kind is DefinitionKind.VARIABLE
        )
        for key, item in list(entries.items()):
            problems = find_local_problems(item.definition, commands=commands, variables=variables)
            if problems:
                unavailable.append(
                    UnavailableDefinition(
                        str(self._path(key).relative_to(self.root)),
                        ", ".join(p.code for p in problems),
                        key,
                    )
                )
        # A script depending on an unavailable command must also be unavailable,
        # even if that command's JSON is structurally valid.
        blocked = {item.key for item in unavailable if item.key is not None}
        for key, item in entries.items():
            if isinstance(item.definition, definitions.Script) and key not in blocked:
                for node in item.definition.nodes:
                    if (
                        isinstance(node, definitions.RunCommand)
                        and DefinitionKey(DefinitionKind.COMMAND, node.command_id) in blocked
                    ):
                        unavailable.append(
                            UnavailableDefinition(
                                str(self._path(key).relative_to(self.root)),
                                "unavailable_command",
                                key,
                            )
                        )
                        blocked.add(key)
                        break
        return DefinitionSnapshot(
            {key: value for key, value in entries.items() if key not in blocked}, tuple(unavailable)
        )

    def snapshot(self) -> DefinitionSnapshot:
        """Read one consistent view; corrupt entries do not hide independent ones."""
        with self._lock():
            return self._snapshot_unlocked()

    def get(self, key: DefinitionKey) -> StoredDefinition | None:
        """Return a usable definition or None when its file does not exist.

        Raise ``DefinitionUnavailableError`` when the file or a dependency is
        damaged; callers must not mistake that situation for an absent resource.
        """
        with self._lock():
            snapshot = self._snapshot_unlocked()
            if key in snapshot.definitions:
                return snapshot.definitions[key]
            path = self._path(key)
            self._check_path(path)
            if path.exists():
                raise DefinitionUnavailableError(
                    f"Definition {key.kind.value}/{key.identity} is unavailable"
                )
            return None

    def save(self, resource: Definition, *, expected_revision: str | None) -> StoredDefinition:
        """Validate and atomically save one resource under optimistic concurrency.

        ``expected_revision=None`` creates only if absent. Updates require the
        revision returned by a previous read. No values are included in errors.
        """
        key = definition_key(resource)
        data = serialize_resource(resource)
        with self._lock():
            path = self._path(key)
            self._check_path(path)
            try:
                current = self._read_bytes(path)
            except FileNotFoundError:
                current = None
            actual = _digest(current) if current is not None else None
            if actual != expected_revision:
                raise RevisionConflict(key, expected_revision, actual)
            snapshot = self._snapshot_unlocked()
            if current is not None and key not in snapshot.definitions:
                raise DefinitionUnavailableError(
                    f"Definition {key.kind.value}/{key.identity} is unavailable"
                )
            commands = [
                item.definition
                for item in snapshot.definitions.values()
                if item.key.kind is DefinitionKind.COMMAND and item.key != key
            ]
            variables = [
                item.definition
                for item in snapshot.definitions.values()
                if item.key.kind is DefinitionKind.VARIABLE and item.key != key
            ]
            if isinstance(resource, definitions.Command):
                commands.append(resource)
            if isinstance(resource, definitions.Variable):
                variables.append(resource)
            problems = find_local_problems(resource, commands=commands, variables=variables)
            if problems:
                raise DefinitionValidationError(key, problems)
            self._check_path(path)
            AtomicFile.write_bytes(path, data, opener=_private_open)
            return StoredDefinition(key, resource, _digest(data))
