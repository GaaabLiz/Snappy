"""Transactional edits to shareable repository definitions and metadata.

A draft supplies the exact revision it read for every edited file. The whole
proposed repository is checked before a journal decision publishes any file.
The journal is outside the Git checkout and is recovered by normal reads.
Missing template dependencies remain allowed and are reported by validation.
"""

import hashlib
import os
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path

from pylizlib.core.os.filesystem.atomic import AtomicFile
from pylizlib.core.os.filesystem.durability import sync_directory
from pylizlib.core.os.paths.safety import assert_no_link_components

from snappy.domain import script_definitions as d
from snappy.model.script_management.definition_journal import JournalEntry
from snappy.model.script_management.repository_content import (
    RepositoryContent,
    _portable_name,
    read_repository,
)
from snappy.model.script_management.repository_journal import repository_journal
from snappy.model.script_management.repository_operations import RepositoryOperations
from snappy.model.script_management.serialization import deserialize_resource, serialize_resource

_TYPES = {
    "metadata": d.Repository,
    "variables": d.Variable,
    "commands": d.Command,
    "scripts": d.Script,
}
_MAX_FILE = 8 * 1024 * 1024
_MAX_TOTAL = 64 * 1024 * 1024


def repository_resource_path(kind: str, identity: str) -> str:
    """Use a stable opaque filename for a new shareable resource."""
    if kind not in {"variables", "commands", "scripts"} or not identity:
        raise ValueError("Invalid repository resource identity")
    return f"{kind}/{hashlib.sha256(identity.encode('utf-8')).hexdigest()}.json"


class RepositoryEditConflict(RuntimeError):
    """The checkout changed after the caller opened its editing draft."""


@dataclass(frozen=True)
class RepositoryFile:
    """A definition and the revision needed to edit or delete its file."""

    path: str
    definition: d.Repository | d.Variable | d.Command | d.Script
    revision: str


@dataclass(frozen=True)
class RepositorySnapshot:
    """One validated repository view and its editable file revisions."""

    content: RepositoryContent
    files: tuple[RepositoryFile, ...]


@dataclass(frozen=True)
class RepositoryEdit:
    """Propose one creation, replacement or deletion by expected revision."""

    path: str
    expected_revision: str | None
    definition: d.Repository | d.Variable | d.Command | d.Script | None


class RepositoryEdits:
    """Validate and publish a group of edits under one checkout lock."""

    def __init__(self, operations: RepositoryOperations):
        self.operations = operations

    @staticmethod
    def _parts(path: str):
        if path == "repo.json":
            return "metadata", path
        parts = path.split("/")
        if (
            len(parts) != 2
            or parts[0] not in {"variables", "commands", "scripts"}
            or not parts[1].endswith(".json")
            or "\\" in parts[1]
        ):
            raise ValueError("Invalid repository definition path")
        _portable_name(parts[1])
        return parts[0], parts[1]

    def _read_files(self):
        root = self.operations.path
        read_repository(root)
        paths = [root / "repo.json"]
        for kind in ("variables", "commands", "scripts"):
            directory = root / kind
            if directory.exists():
                paths.extend(sorted(directory.iterdir()))
        files = {}
        total = 0
        for path in paths:
            assert_no_link_components(path)
            fd = AtomicFile.open_file(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
            with os.fdopen(fd, "rb") as stream:
                before = os.fstat(stream.fileno())
                if not stat.S_ISREG(before.st_mode) or before.st_size > _MAX_FILE:
                    raise ValueError("Invalid repository definition")
                data = stream.read(_MAX_FILE + 1)
                after = os.fstat(stream.fileno())
                assert_no_link_components(path)
                current = path.lstat()
                if (before.st_dev, before.st_ino) != (current.st_dev, current.st_ino) or (
                    before.st_size,
                    before.st_mtime_ns,
                ) != (after.st_size, after.st_mtime_ns):
                    raise RepositoryEditConflict("Repository changed during inspection")
            total += len(data)
            if len(data) > _MAX_FILE or total > _MAX_TOTAL:
                raise ValueError("Repository definitions are too large")
            relative = path.relative_to(root).as_posix()
            files[relative] = data
        return files

    @staticmethod
    def _records(files):
        return tuple(
            RepositoryFile(path, deserialize_resource(data), hashlib.sha256(data).hexdigest())
            for path, data in sorted(files.items())
        )

    def snapshot(self):
        """Return definitions with revision tokens, recovering earlier edits first."""
        with self.operations._locked():
            return self._records(self._read_files())

    def inspect(self) -> RepositorySnapshot:
        """Capture display contents and edit revisions under the same lock."""
        with self.operations._locked():
            files = self._read_files()
            content = read_repository(self.operations.path)
            if self._read_files() != files:
                raise RepositoryEditConflict("Repository changed during inspection")
            return RepositorySnapshot(content, self._records(files))

    def save(self, edits: tuple[RepositoryEdit, ...], *, expected_snapshot=None):
        """Publish related changes, optionally guarding the whole reviewed snapshot."""
        if not edits or len({edit.path for edit in edits}) != len(edits):
            raise ValueError("Select distinct repository files")
        with self.operations._locked():
            original = self._read_files()
            if expected_snapshot is not None:
                expected = {item.path: item.revision for item in expected_snapshot.files}
                actual = {name: hashlib.sha256(data).hexdigest() for name, data in original.items()}
                if actual != expected:
                    raise RepositoryEditConflict("Repository changed while editing")
            proposed = dict(original)
            entries = []
            payloads = []
            for edit in edits:
                kind, filename = self._parts(edit.path)
                before = original.get(edit.path)
                actual = hashlib.sha256(before).hexdigest() if before is not None else None
                if actual != edit.expected_revision:
                    raise RepositoryEditConflict("A repository file changed while editing")
                if edit.definition is None:
                    if before is None or kind == "metadata":
                        raise ValueError("Cannot remove this repository file")
                    del proposed[edit.path]
                    after, data = None, before
                else:
                    if type(edit.definition) is not _TYPES[kind]:
                        raise ValueError("Definition does not match its repository directory")
                    data = serialize_resource(edit.definition)
                    after = hashlib.sha256(data).hexdigest()
                    proposed[edit.path] = data
                entries.append(JournalEntry(kind, filename, actual, after))
                payloads.append(data)
            if sum(map(len, proposed.values())) > _MAX_TOTAL:
                raise ValueError("Repository definitions are too large")
            # Validate an isolated copy before any journal decision is recorded.
            with tempfile.TemporaryDirectory(
                prefix=".validate-", dir=self.operations.root
            ) as temporary:
                preview = Path(temporary)
                for name, data in proposed.items():
                    kind, filename = self._parts(name)
                    destination = (
                        preview / filename if kind == "metadata" else preview / kind / filename
                    )
                    destination.parent.mkdir(exist_ok=True)
                    with destination.open("xb") as stream:
                        stream.write(data)
                read_repository(preview)
            if self._read_files() != original:
                raise RepositoryEditConflict("Repository changed while preparing the edit")
            for entry in entries:
                if entry.kind == "metadata":
                    continue
                directory = self.operations.path / entry.kind
                assert_no_link_components(directory)
                if not directory.exists():
                    directory.mkdir(mode=0o700)
                    sync_directory(self.operations.path)
            identity = self.operations._check()

            def check_identity():
                if self.operations._check() != identity:
                    raise RepositoryEditConflict("Checkout changed while publishing")

            journal = repository_journal(
                self.operations.root, self.operations.identity, check_identity, create=True
            )
            journal.publish(tuple(entries), tuple(payloads))
            return self._records(self._read_files())
