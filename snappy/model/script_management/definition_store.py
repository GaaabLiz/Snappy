"""Coordinated storage of individual script definitions.

The caller chooses an existing data root. No application profile or catalogue is
opened by this module. Each resource has a stable, opaque filename and a
revision derived from the exact published bytes. All cooperating readers and
writers use the same native lock and never access values through the log.
"""

from __future__ import annotations

import hashlib
import json
import stat
import time
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType

from pylizlib.core.os.filesystem.atomic import AtomicFile
from pylizlib.core.os.filesystem.durability import sync_directory
from pylizlib.core.os.filesystem.locking import FileLock, FileLockBusyError
from pylizlib.core.os.paths.safety import assert_no_link_components

from snappy.domain import script_definitions as definitions
from snappy.model.script_management.definition_journal import (
    DefinitionJournal,
    JournalEntry,
    JournalProblem,
)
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
class ActionSnapshotOption:
    id: str
    name: str
    folders: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class ActionCatalogueOption:
    id: str
    name: str
    snapshots: tuple[ActionSnapshotOption, ...] = ()


@dataclass(frozen=True)
class LocalEnvironment:
    """Locally available shell profiles and snapshots at the time of saving.

    ``shell_profiles`` contains (shell family, executable path) pairs.
    ``catalogues`` maps catalogue IDs to their known snapshot IDs. The caller
    supplies a fresh view; this class does not open a shell or a catalogue.
    """

    shell_profiles: frozenset[tuple[str, str]]
    catalogues: Mapping[str, frozenset[str]]
    action_catalogues: tuple[ActionCatalogueOption, ...] = ()

    def __post_init__(self) -> None:
        # Do not let a caller mutate the environment while it is being checked.
        object.__setattr__(self, "shell_profiles", frozenset(self.shell_profiles))
        object.__setattr__(
            self,
            "catalogues",
            MappingProxyType({key: frozenset(ids) for key, ids in self.catalogues.items()}),
        )


@dataclass(frozen=True)
class DefinitionChange:
    """A proposed definition and the revision on which editing started.

    ``expected_revision=None`` creates only if no resource with the same
    identity exists. Existing definitions require their last-read revision.
    """

    definition: Definition
    expected_revision: str | None


@dataclass(frozen=True)
class DefinitionRemoval:
    """A saved resource and the revision reviewed before removing it."""

    key: DefinitionKey
    expected_revision: str


@dataclass(frozen=True)
class DefinitionSnapshot:
    """Consistent view of available resources and isolated unavailable entries."""

    definitions: dict[DefinitionKey, StoredDefinition]
    unavailable: tuple[UnavailableDefinition, ...] = ()
    recovery: tuple[JournalProblem, ...] = ()
    revision: str = ""


class SnapshotConflict(Exception):
    """The set of definitions changed after a cross-resource preview."""

    def __init__(self, expected: str, actual: str):
        super().__init__("Definitions changed after the preview")
        self.expected = expected
        self.actual = actual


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


class DefinitionRemovalBlocked(DefinitionUnavailableError):
    """Unavailable definitions prevent verification of removal dependencies."""

    def __init__(self, unavailable: tuple[UnavailableDefinition, ...]):
        super().__init__("Cannot verify dependencies while definitions are unavailable")
        self.unavailable = unavailable


class LocalEnvironmentRequired(ValueError):
    """Local shell or catalogue information is needed to validate a save."""


class DependencyRevisionRequired(ValueError):
    """An unchanged dependency was not included in the caller's preview.

    ``key`` identifies the dependency whose observed revision must be supplied.
    This prevents saving a script against a command that changed since review.
    """

    def __init__(self, key: DefinitionKey):
        super().__init__(f"Preview revision required for {key.kind.value}/{key.identity}")
        self.key = key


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
        environment: Optional snapshot of local shells and catalogue identities.
            Supply it when saving a command or a script needing those resources.
    """

    def __init__(
        self,
        data_root: Path,
        *,
        lock_timeout: float = 5.0,
        environment: LocalEnvironment | None = None,
    ):
        self.root = Path(data_root).absolute()
        if lock_timeout < 0:
            raise ValueError("Lock timeout must not be negative")
        self.lock_timeout = lock_timeout
        self.environment = environment
        assert_no_link_components(self.root)
        info = self.root.lstat()
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError("Data root must be a real existing directory")
        self._root_identity = (info.st_dev, info.st_ino)
        self.scripts_dir = self.root / "scripts"
        self.definitions_dir = self.scripts_dir / "definitions"
        self.execution_dir = self.scripts_dir / "execution"
        self.transaction_dir = self.scripts_dir / "transactions"
        self.repositories_dir = self.root / "repositories"
        self.history_path = self.scripts_dir / "history.db"
        self._ensure_directory(self.scripts_dir)
        self._lock_path = self.scripts_dir / ".definitions.lock"
        with self._lock():
            for path in (
                self.definitions_dir,
                self.execution_dir,
                self.repositories_dir,
                self.transaction_dir,
            ):
                self._ensure_directory(path)
            for kind in DefinitionKind:
                self._ensure_directory(self.definitions_dir / kind.value)
        self._journal = DefinitionJournal(
            self.transaction_dir, self._journal_path, self._check_path
        )

    def _journal_path(self, kind: str, identity: str) -> Path:
        return self._path(DefinitionKey(DefinitionKind(kind), identity))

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
        existed = path.exists()
        path.mkdir(mode=0o700, exist_ok=True)
        if not existed:
            sync_directory(path.parent)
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

    def _snapshot_unlocked(self, recovery: tuple[JournalProblem, ...] = ()) -> DefinitionSnapshot:
        entries: dict[DefinitionKey, StoredDefinition] = {}
        unavailable: list[UnavailableDefinition] = []
        fingerprints = []
        recovery_keys = {
            DefinitionKey(DefinitionKind(entry.kind), entry.identity)
            for problem in recovery
            for entry in problem.entries
        }
        for key in recovery_keys:
            unavailable.append(
                UnavailableDefinition(
                    str(self._path(key).relative_to(self.root)), "recovery_required", key
                )
            )
        for kind in DefinitionKind:
            directory = self.definitions_dir / kind.value
            self._check_path(directory)
            for path in sorted(directory.glob("*.json")):
                read_succeeded = False
                try:
                    data = self._read_bytes(path)
                    read_succeeded = True
                    fingerprints.append((kind.value, path.name, _digest(data)))
                    definition = deserialize_resource(data)
                    key = definition_key(definition)
                    if key.kind is not kind or self._path(key).name != path.name or key in entries:
                        raise ValueError("Definition identity does not match its file")
                    if key not in recovery_keys:
                        entries[key] = StoredDefinition(key, definition, _digest(data))
                except (ValueError, OSError, TypeError) as error:
                    if not read_succeeded:
                        fingerprints.append((kind.value, path.name, "unreadable"))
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
            {key: value for key, value in entries.items() if key not in blocked},
            tuple(unavailable),
            recovery,
            _digest(
                json.dumps(
                    [fingerprints, sorted(problem.transaction_id for problem in recovery)]
                ).encode("utf-8")
            ),
        )

    def snapshot(self) -> DefinitionSnapshot:
        """Read one consistent view; corrupt entries do not hide independent ones."""
        with self._lock():
            return self._snapshot_unlocked(self._journal.recover())

    def get(self, key: DefinitionKey) -> StoredDefinition | None:
        """Return a usable definition or None when its file does not exist.

        Raise ``DefinitionUnavailableError`` when the file or a dependency is
        damaged; callers must not mistake that situation for an absent resource.
        """
        with self._lock():
            snapshot = self._snapshot_unlocked(self._journal.recover())
            if key in snapshot.definitions:
                return snapshot.definitions[key]
            path = self._path(key)
            self._check_path(path)
            if path.exists() or any(item.key == key for item in snapshot.unavailable):
                raise DefinitionUnavailableError(
                    f"Definition {key.kind.value}/{key.identity} is unavailable"
                )
            return None

    def save(
        self,
        resource: Definition,
        *,
        expected_revision: str | None,
        expected_dependencies: Mapping[DefinitionKey, str] | None = None,
    ) -> StoredDefinition:
        """Save one definition using the same recovery protocol as a group.

        ``expected_dependencies`` contains the revisions actually reviewed by
        the caller for each referenced definition that is not itself changed.
        """
        return self.save_many(
            (DefinitionChange(resource, expected_revision),),
            expected_dependencies=expected_dependencies,
        )[0]

    def _automation_record(self, script_id: str) -> StoredDefinition | None:
        """Read a single script under the already held definitions lock."""
        key = DefinitionKey(DefinitionKind.SCRIPT, script_id)
        if any(
            entry.kind == key.kind.value and entry.identity == key.identity
            for problem in self._journal.recover()
            for entry in problem.entries
        ):
            raise DefinitionUnavailableError(f"Definition {script_id} requires recovery")
        try:
            data = self._read_bytes(self._path(key))
        except FileNotFoundError:
            return None
        script = deserialize_resource(data)
        if not isinstance(script, definitions.Script) or script.id != script_id:
            raise DefinitionUnavailableError(f"Definition {script_id} has an invalid identity")
        return StoredDefinition(key, script, _digest(data))

    def disable_automation(self, script_id: str) -> None:
        """Switch off an existing script without consulting its local references."""
        with self._lock():
            record = self._automation_record(script_id)
            if record is None:
                raise DefinitionUnavailableError("The script is no longer available.")
            script = record.definition
            assert isinstance(script, definitions.Script)
            if not script.automatic_enabled:
                return
            disabled = replace(
                script, automatic_enabled=False, modified_at=datetime.now(timezone.utc)
            )
            data = serialize_resource(disabled)
            entry = JournalEntry(record.key.kind.value, script_id, record.revision, _digest(data))
            self._journal.publish((entry,), (data,))

    @contextmanager
    def automatic_start_allowed(self, captured: definitions.Script):
        """Keep publication and admission ordered across profile instances."""
        with self._lock():
            record = self._automation_record(captured.id)
            yield bool(captured.automatic_enabled and record and record.definition == captured)

    def save_many(
        self,
        changes: tuple[DefinitionChange, ...],
        *,
        expected_dependencies: Mapping[DefinitionKey, str] | None = None,
        expected_snapshot_revision: str | None = None,
        removals: tuple[DefinitionRemoval, ...] = (),
    ) -> tuple[StoredDefinition, ...]:
        """Publish a set of definitions together, or keep it pending for recovery.

        Each change carries its own observed revision. Every revision and the
        complete proposed configuration are checked under the native lock before
        any definition is published. A conflict names the resource and versions
        while leaving the caller's draft untouched. Readers acquire the same lock.
        ``expected_dependencies`` must include the observed revision of every
        referenced command and variable not being written in this transaction.
        Additional entries are also checked and protected until recovery.
        """
        if not changes and not removals:
            raise ValueError("At least one definition is required")
        if removals and expected_snapshot_revision is None:
            raise ValueError("A deletion requires a reviewed snapshot revision")
        keys = tuple(definition_key(change.definition) for change in changes)
        removal_keys = tuple(item.key for item in removals)
        if len(set((*keys, *removal_keys))) != len(keys) + len(removal_keys):
            raise ValueError("A definition appears more than once in a transaction")
        payloads = tuple(serialize_resource(change.definition) for change in changes)
        with self._lock():
            recovery = self._journal.recover()
            blocked = {
                DefinitionKey(DefinitionKind(entry.kind), entry.identity)
                for problem in recovery
                for entry in problem.entries
            }
            reviewed = dict(expected_dependencies or {})
            for dependency, expected in reviewed.items():
                if dependency in blocked:
                    raise DefinitionUnavailableError(
                        f"Dependency {dependency.kind.value}/{dependency.identity} "
                        "requires recovery"
                    )
                try:
                    current_dependency = self._read_bytes(self._path(dependency))
                except FileNotFoundError:
                    current_dependency = None
                actual_dependency = (
                    _digest(current_dependency) if current_dependency is not None else None
                )
                if actual_dependency != expected:
                    raise RevisionConflict(dependency, expected, actual_dependency)
            snapshot = self._snapshot_unlocked(recovery)
            if (
                expected_snapshot_revision is not None
                and snapshot.revision != expected_snapshot_revision
            ):
                raise SnapshotConflict(expected_snapshot_revision, snapshot.revision)
            entries = []
            for key, change, data in zip(keys, changes, payloads, strict=True):
                if key in blocked:
                    raise DefinitionUnavailableError(
                        f"Definition {key.kind.value}/{key.identity} requires recovery"
                    )
                path = self._path(key)
                try:
                    current = self._read_bytes(path)
                except FileNotFoundError:
                    current = None
                actual = _digest(current) if current is not None else None
                if actual != change.expected_revision:
                    raise RevisionConflict(key, change.expected_revision, actual)
                if current is not None:
                    try:
                        existing = deserialize_resource(current)
                        if definition_key(existing) != key:
                            raise ValueError("Definition identity mismatch")
                    except (ValueError, TypeError) as error:
                        raise DefinitionUnavailableError(
                            f"Definition {key.kind.value}/{key.identity} is unavailable"
                        ) from error
                entries.append(JournalEntry(key.kind.value, key.identity, actual, _digest(data)))
            deletion_payloads = []
            if removals and snapshot.unavailable:
                raise DefinitionRemovalBlocked(snapshot.unavailable)
            for removal in removals:
                key = removal.key
                if key in blocked:
                    raise DefinitionUnavailableError(f"Definition {key.identity} requires recovery")
                try:
                    current = self._read_bytes(self._path(key))
                except FileNotFoundError:
                    raise RevisionConflict(key, removal.expected_revision, None) from None
                actual = _digest(current)
                if actual != removal.expected_revision:
                    raise RevisionConflict(key, removal.expected_revision, actual)
                if key not in snapshot.definitions:
                    raise DefinitionUnavailableError(f"Definition {key.identity} is unavailable")
                entries.append(JournalEntry(key.kind.value, key.identity, actual, None))
                deletion_payloads.append(current)
            proposed = {key: item.definition for key, item in snapshot.definitions.items()}
            for key in removal_keys:
                proposed.pop(key, None)
            proposed.update(
                {key: change.definition for key, change in zip(keys, changes, strict=True)}
            )
            commands = tuple(
                value for value in proposed.values() if isinstance(value, definitions.Command)
            )
            variables = tuple(
                value for value in proposed.values() if isinstance(value, definitions.Variable)
            )
            for key, resource in proposed.items():
                problems = find_local_problems(resource, commands=commands, variables=variables)
                if problems:
                    raise DefinitionValidationError(key, problems)
            # The structural pass above works without opening a catalogue.
            # Saving a command or a configured target also needs a caller-supplied
            # snapshot of the local environment, checked before staging anything.
            environment = self.environment
            for key, change in zip(keys, changes, strict=True):
                resource = change.definition
                needs_shell = isinstance(resource, definitions.Command) or (
                    isinstance(resource, definitions.Script)
                    and any(isinstance(node, definitions.RunCommand) for node in resource.nodes)
                )
                needs_catalogue = isinstance(resource, definitions.Script) and any(
                    (
                        isinstance(node, definitions.AutomaticTrigger)
                        and node.catalogue_scope is definitions.CatalogueScope.SELECTED
                    )
                    or (
                        isinstance(node, definitions.CreateBackup)
                        and node.source is definitions.TargetSource.CONFIGURED
                    )
                    or (
                        isinstance(
                            node,
                            (
                                definitions.ReplaceText,
                                definitions.ReplaceRegex,
                                definitions.SetIni,
                                definitions.SetJson,
                            ),
                        )
                        and node.target is not None
                        and node.target.location is definitions.FileLocation.SNAPSHOT_FOLDER
                        and node.target.association_source
                        is definitions.AssociationSource.CONFIGURED_SNAPSHOT
                    )
                    for node in resource.nodes
                )
                if (needs_shell or needs_catalogue) and environment is None:
                    raise LocalEnvironmentRequired(
                        f"Local environment required for {key.kind.value}/{key.identity}"
                    )
                if environment is not None:
                    problems = find_local_problems(
                        resource,
                        commands=commands,
                        variables=variables,
                        available_shells=environment.shell_profiles,
                        available_catalogues=environment.catalogues,
                    )
                    if problems:
                        raise DefinitionValidationError(key, problems)
            # A script depends on its commands, which in turn depend on their
            # variables. Protect unchanged dependencies until a pending decision
            # has been recovered, so a later edit cannot invalidate that decision.
            guarded = set()
            for change in changes:
                resource = change.definition
                if isinstance(resource, definitions.Script):
                    for node in resource.nodes:
                        if isinstance(node, definitions.RunCommand):
                            guarded.add(DefinitionKey(DefinitionKind.COMMAND, node.command_id))
                elif isinstance(resource, definitions.Command):
                    guarded.update(
                        DefinitionKey(DefinitionKind.VARIABLE, key) for key in resource.variables
                    )
            for guard in tuple(guarded):
                command = proposed.get(guard)
                if isinstance(command, definitions.Command):
                    guarded.update(
                        DefinitionKey(DefinitionKind.VARIABLE, key) for key in command.variables
                    )
            guarded.update(reviewed)
            guard_payloads = []
            for guard in sorted(
                guarded - set(keys) - set(removal_keys),
                key=lambda value: (value.kind.value, value.identity),
            ):
                previous = snapshot.definitions.get(guard)
                if previous is None:
                    raise DefinitionUnavailableError(
                        f"Dependency {guard.kind.value}/{guard.identity} is unavailable"
                    )
                expected = reviewed.get(guard)
                if expected is None:
                    raise DependencyRevisionRequired(guard)
                data = self._read_bytes(self._path(guard))
                actual = _digest(data)
                if actual != expected:
                    raise RevisionConflict(guard, expected, actual)
                entries.append(
                    JournalEntry(
                        guard.kind.value, guard.identity, previous.revision, previous.revision
                    )
                )
                guard_payloads.append(data)
            self._journal.publish(tuple(entries), (*payloads, *deletion_payloads, *guard_payloads))
            return tuple(
                StoredDefinition(key, change.definition, _digest(data))
                for key, change, data in zip(keys, changes, payloads, strict=True)
            )
