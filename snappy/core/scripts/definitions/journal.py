"""Persist and recover multi-definition publication decisions.

A journal first records intent, then holds complete staged bytes, then records
an irreversible decision to publish. Recovery under the store's native lock
rolls back before the decision or completes it afterwards. It never guesses
when files or journal contents differ from the recorded revisions.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from pylizlib.core.os.filesystem.atomic import AtomicFile
from pylizlib.core.os.filesystem.durability import sync_directory


@dataclass(frozen=True)
class JournalEntry:
    """One resource's identity and revisions before and after a transaction."""

    kind: str
    identity: str
    before: str | None
    after: str | None


@dataclass(frozen=True)
class JournalProblem:
    """A transaction that requires attention and the resources it affects.

    The manifest and staged files are kept at ``material`` for recovery. The
    reason does not contain resource values.
    """

    transaction_id: str
    entries: tuple[JournalEntry, ...]
    material: tuple[Path, ...]
    reason: str


class UnidentifiedJournalError(RuntimeError):
    """A corrupt journal has no readable identity list; the store cannot guess its scope."""


class PendingTransactionError(OSError):
    """A write did not finish; reopen the store to recover or inspect its journal.

    The operation may have reached the decision to publish. The caller should
    preserve its draft and re-read the store instead of assuming rollback.
    """

    def __init__(self, transaction_id: str):
        super().__init__(f"Transaction {transaction_id} requires recovery")
        self.transaction_id = transaction_id


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _private_open(path: Path, flags: int, mode: int = 0o600) -> int:
    return AtomicFile.open_file(path, flags, mode & 0o600)


class DefinitionJournal:
    """Manage transaction manifests and staging files inside one data profile.

    All public calls require the caller to hold the store lock. ``path_for``
    maps a recorded kind and identity to a managed resource path; ``check_path``
    checks root and link safety immediately before each filesystem operation.
    """

    def __init__(
        self,
        directory: Path,
        path_for: Callable[[str, str], Path],
        check_path: Callable[[Path], None],
        *,
        retain_previous: bool = True,
    ):
        self.directory = directory
        self._path_for = path_for
        self._check_path = check_path
        self._retain_previous = retain_previous

    def _manifest_path(self, transaction_id: str) -> Path:
        return self.directory / f"{transaction_id}.json"

    def _stage_path(self, transaction_id: str, index: int) -> Path:
        return self.directory / f"{transaction_id}.{index}.data"

    def _write(self, path: Path, data: bytes) -> None:
        self._check_path(path)
        AtomicFile.write_bytes(path, data, opener=_private_open)

    def _read(self, path: Path) -> bytes:
        self._check_path(path)
        return AtomicFile.read_bytes(path)

    def _current(self, path: Path) -> str | None:
        try:
            return _hash(self._read(path))
        except FileNotFoundError:
            return None

    def _write_manifest(
        self, transaction_id: str, state: str, entries: tuple[JournalEntry, ...]
    ) -> None:
        body = {
            "format": 1,
            "id": transaction_id,
            "state": state,
            "entries": [
                {
                    "kind": entry.kind,
                    "identity": entry.identity,
                    "before": entry.before,
                    "after": entry.after,
                }
                for entry in entries
            ],
        }
        data = (json.dumps(body, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode(
            "utf-8"
        )
        self._write(self._manifest_path(transaction_id), data)

    def _read_manifest(
        self, path: Path, transaction_id: str
    ) -> tuple[str, tuple[JournalEntry, ...]]:
        def unique_pairs(pairs):
            value = {}
            for key, item in pairs:
                if key in value:
                    raise ValueError("Duplicate journal key")
                value[key] = item
            return value

        raw = json.loads(self._read(path), object_pairs_hook=unique_pairs)
        if (
            type(raw) is not dict
            or set(raw) != {"format", "id", "state", "entries"}
            or type(raw["format"]) is not int
            or raw["format"] != 1
            or raw["id"] != transaction_id
            or raw["state"] not in ("preparing", "commit", "done")
            or type(raw["entries"]) is not list
            or not raw["entries"]
        ):
            raise ValueError("Invalid transaction manifest")
        entries = []
        for item in raw["entries"]:
            if type(item) is not dict or set(item) != {"kind", "identity", "before", "after"}:
                raise ValueError("Invalid transaction entry")
            kind, identity, before, after = (
                item[name] for name in ("kind", "identity", "before", "after")
            )
            if (
                type(kind) is not str
                or type(identity) is not str
                or not identity
                or "\x00" in identity
                or (
                    after is not None
                    and (type(after) is not str or not re.fullmatch(r"[0-9a-f]{64}", after))
                )
                or (after is None and before is None)
                or (
                    before is not None
                    and (type(before) is not str or not re.fullmatch(r"[0-9a-f]{64}", before))
                )
            ):
                raise ValueError("Invalid transaction entry fields")
            self._path_for(kind, identity)  # Reject unknown kinds and unsafe identities.
            entries.append(JournalEntry(kind, identity, before, after))
        if len({(entry.kind, entry.identity) for entry in entries}) != len(entries):
            raise ValueError("Duplicate transaction entry")
        return raw["state"], tuple(entries)

    def _cleanup(
        self, transaction_id: str, entries: tuple[JournalEntry, ...], *, committed: bool = False
    ) -> None:
        # The decision marker is removed last. A crash during cleanup leaves a
        # retryable manifest; committed destination files are never deleted.
        paths = [self._stage_path(transaction_id, index) for index in range(len(entries))]
        # A completed deletion must also remove the private previous-version
        # sidecar; otherwise a deleted variable's old value remains on disk.
        for entry in entries:
            if committed and (entry.after is None or not self._retain_previous):
                paths.append(AtomicFile.previous_path(self._path_for(entry.kind, entry.identity)))
        manifest = self._manifest_path(transaction_id)
        paths.extend([AtomicFile.previous_path(manifest), manifest])
        for path in paths:
            self._check_path(path)
            path.unlink(missing_ok=True)
        sync_directory(self.directory)

    def _finish(self, transaction_id: str, entries: tuple[JournalEntry, ...]) -> None:
        staged: dict[int, bytes] = {}
        targets = []
        # Inspect the complete transaction before publishing anything. A changed
        # destination or a missing/corrupt staging file leaves every copy intact.
        for index, entry in enumerate(entries):
            path = self._path_for(entry.kind, entry.identity)
            current = self._current(path)
            if current not in (entry.before, entry.after):
                raise ValueError("A destination differs from both recorded revisions")
            if current != entry.after:
                data = self._read(self._stage_path(transaction_id, index))
                expected = entry.before if entry.after is None else entry.after
                if _hash(data) != expected:
                    raise ValueError("Staged data differs from its recorded revision")
                staged[index] = data
            targets.append(path)
        for index, path in enumerate(targets):
            if index in staged:
                if entries[index].after is None:
                    self._check_path(path)
                    path.unlink()
                else:
                    self._write(path, staged[index])
            # Retry a previously unconfirmed directory flush even if the new
            # bytes were already present when recovery began.
            self._check_path(path.parent)
            sync_directory(path.parent)
        self._write_manifest(transaction_id, "done", entries)
        self._cleanup(transaction_id, entries, committed=True)

    def publish(self, entries: tuple[JournalEntry, ...], data: tuple[bytes, ...]) -> None:
        """Stage and publish a validated set; raise if its outcome needs recovery."""
        if not entries or len(entries) != len(data):
            raise ValueError("Transaction must contain matching entries and data")
        transaction_id = uuid4().hex
        try:
            self._write_manifest(transaction_id, "preparing", entries)
            for index, contents in enumerate(data):
                entry = entries[index]
                expected = entry.before if entry.after is None else entry.after
                if _hash(contents) != expected:
                    raise ValueError("Transaction payload does not match its revision")
                self._write(self._stage_path(transaction_id, index), contents)
            self._write_manifest(transaction_id, "commit", entries)
            self._finish(transaction_id, entries)
        except (OSError, ValueError) as error:
            raise PendingTransactionError(transaction_id) from error

    def recover(self) -> tuple[JournalProblem, ...]:
        """Recover all known decisions and return those that remain ambiguous.

        An unreadable manifest with no trustworthy previous identity list raises
        ``UnidentifiedJournalError``: no resource can safely be declared
        independent of an unidentified transaction.
        """
        self._check_path(self.directory)
        problems = []
        for path in sorted(self.directory.glob("*.json")):
            transaction_id = path.stem
            if not re.fullmatch(r"[0-9a-f]{32}", transaction_id):
                raise UnidentifiedJournalError(f"Unknown journal file: {path.name}")
            try:
                state, entries = self._read_manifest(path, transaction_id)
            except (ValueError, OSError, UnicodeError):
                previous = AtomicFile.previous_path(path)
                try:
                    _, entries = self._read_manifest(previous, transaction_id)
                except (ValueError, OSError, UnicodeError) as previous_error:
                    raise UnidentifiedJournalError(
                        f"Cannot identify transaction {transaction_id}"
                    ) from previous_error
                problems.append(self._problem(transaction_id, entries, "unreadable_manifest"))
                continue
            try:
                if state == "preparing":
                    for entry in entries:
                        if (
                            self._current(self._path_for(entry.kind, entry.identity))
                            != entry.before
                        ):
                            raise ValueError("Destination changed before the decision")
                    self._cleanup(transaction_id, entries)
                else:
                    self._finish(transaction_id, entries)
            except (OSError, ValueError) as error:
                problems.append(self._problem(transaction_id, entries, type(error).__name__))
        return tuple(problems)

    def _problem(
        self, transaction_id: str, entries: tuple[JournalEntry, ...], reason: str
    ) -> JournalProblem:
        manifest = self._manifest_path(transaction_id)
        targets = tuple(self._path_for(entry.kind, entry.identity) for entry in entries)
        material = (
            manifest,
            AtomicFile.previous_path(manifest),
            *(self._stage_path(transaction_id, index) for index in range(len(entries))),
            *targets,
            *(AtomicFile.previous_path(path) for path in targets),
        )
        return JournalProblem(transaction_id, entries, material, reason)
