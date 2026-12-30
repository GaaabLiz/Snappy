"""Remember file replacement identities so interrupted writes can be inspected.

This is script execution history, not a second filesystem implementation. The
actual exchange and retained original are managed by PylizLib. A pending entry
is never replayed: inspection reports only what the recorded identities prove.
"""

import json
import stat
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from sqlite3 import Connection
from sqlite3 import Error as SQLiteError
from typing import Protocol

from pylizlib.core.os.filesystem.birthtime import birthtime_ns
from pylizlib.core.os.filesystem.locking import FileLock, FileLockBusyError
from pylizlib.core.os.filesystem.text_replacement import PublicationIntent
from pylizlib.core.os.filesystem.tree import iter_tree_entry_stats_strict
from pylizlib.core.os.paths.safety import assert_no_link_components


class PublicationStorage(Protocol):
    """Database and run lock shared with the execution journal."""

    path: Path

    def _connect(self) -> AbstractContextManager[Connection]: ...

    def _lock_path(self, run_id: str) -> Path: ...


class PublicationRecorder(Protocol):
    """Record the outcome around one atomic file replacement.

    Normal writes store this record in execution history. Writes performed
    under a shared catalogue lock use a durable sidecar and transfer it to
    history only after releasing that lock.
    """

    def begin(self, run_id: str, node_id: str, intent: PublicationIntent) -> None: ...

    def finish(self, run_id: str, node_id: str, state: str) -> None: ...


@dataclass(frozen=True)
class PublicationRecord:
    """One action's replacement and the known or inspected publication state."""

    run_id: str
    node_id: str
    path: Path
    recovery_path: Path
    state: str


class ExecutionPublications:
    """Store pre-exchange identities alongside local execution history."""

    def __init__(self, history: PublicationStorage):
        self.history = history
        with history._connect() as connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS script_publications ("
                "run_id TEXT NOT NULL, node_id TEXT NOT NULL, intent TEXT NOT NULL, "
                "state TEXT NOT NULL, PRIMARY KEY (run_id, node_id))"
            )

    def begin(self, run_id: str, node_id: str, intent: PublicationIntent) -> None:
        """Durably record identities before PylizLib exchanges the entries."""
        data = {
            "path": str(intent.path),
            "recovery": str(intent.recovery_path),
            "staged_path": str(intent.staged_path),
            "birthtime_ns": birthtime_ns(intent.path, intent.original),
            "original": [intent.original.st_dev, intent.original.st_ino],
            "staged": [intent.staged.st_dev, intent.staged.st_ino],
            "parent": [intent.parent.st_dev, intent.parent.st_ino],
        }
        with self.history._connect() as connection:
            active = connection.execute(
                "SELECT status FROM script_runs WHERE id = ?", (run_id,)
            ).fetchone()
            if active is None or active[0] != "running":
                raise ValueError("Publication does not belong to an active execution")
            connection.execute(
                "INSERT INTO script_publications VALUES (?, ?, ?, 'pending')",
                (run_id, node_id, json.dumps(data)),
            )

    def finish(self, run_id: str, node_id: str, state: str) -> None:
        """Save a confirmed result after the filesystem operation returns."""
        if state not in ("published", "not_published", "uncertain"):
            raise ValueError("Invalid publication state")
        with self.history._connect() as connection:
            connection.execute(
                "UPDATE script_publications SET state = ? WHERE run_id = ? AND node_id = ?",
                (state, run_id, node_id),
            )

    def retained_source_entries(
        self, root: Path, *, reconcile: bool = False
    ) -> tuple[tuple[Path, int, int], ...]:
        """Return text originals with their recorded filesystem identities."""
        with self.history._connect() as connection:
            rows = connection.execute(
                "SELECT intent, state FROM script_publications WHERE state != 'not_published'"
            ).fetchall()
        identities = {}
        for encoded, state in rows:
            intent = json.loads(encoded)
            if "recovery" in intent and "original" in intent:
                recovery = Path(intent["recovery"])
                key = (*intent["original"], recovery.parent.name, recovery.name)
                identities.setdefault(key, []).append((encoded, state, intent))
        if not identities or not root.is_dir():
            return ()
        entries = []
        recovery_names = {key[2:] for key in identities}
        physical_identities = {}
        for key, records in identities.items():
            physical_identities.setdefault(key[:2], set()).update(
                intent.get("birthtime_ns") for _, _, intent in records
            )
        observed = {}
        for path, info in iter_tree_entry_stats_strict(root):
            if not stat.S_ISREG(info.st_mode):
                continue
            key = (info.st_dev, info.st_ino, path.parent.name, path.name)
            if key in identities:
                birthtime = birthtime_ns(path, info)
                if any(
                    intent.get("birthtime_ns") in (None, birthtime)
                    for _, _, intent in identities[key]
                ):
                    entries.append((path, info.st_dev, info.st_ino))
                    observed.setdefault(key, []).append((path, birthtime))
                    continue
            known_birthtimes = physical_identities.get(key[:2], ())
            if key[2:] in recovery_names or (
                known_birthtimes
                and (None in known_birthtimes or birthtime_ns(path, info) in known_birthtimes)
            ):
                raise ValueError(
                    f"Cannot verify the identity of a registered text original: {path}"
                )
        if not reconcile:
            return tuple(entries)
        updates = []
        for key, paths in observed.items():
            if len(paths) != 1:
                continue
            path, birthtime = paths[0]
            for encoded, state, intent in identities[key]:
                if (
                    state in {"published", "resolved"}
                    and intent.get("birthtime_ns") in (None, birthtime)
                    and intent["recovery"] != str(path)
                    and not Path(intent["recovery"]).exists()
                ):
                    updates.append((json.dumps({**intent, "recovery": str(path)}), encoded, state))
        if updates:
            with self.history._connect() as connection:
                connection.executemany(
                    "UPDATE script_publications SET intent = ? WHERE intent = ? AND state = ?",
                    updates,
                )
        return tuple(entries)

    def has_retained_sources(self, root: Path) -> bool:
        """Check registered text recovery copies, including those moved with a parent."""
        try:
            return bool(self.retained_source_entries(root))
        except (OSError, ValueError):
            # An ambiguous original must survive until it can be inspected.
            return True

    def prune_resolved_records(self, connection: Connection, run_id: str) -> None:
        """Keep identities of live retained originals after their run is pruned."""
        rows = connection.execute(
            "SELECT node_id, intent FROM script_publications "
            "WHERE run_id = ? AND state = 'resolved'",
            (run_id,),
        ).fetchall()
        for node_id, encoded in rows:
            intent = json.loads(encoded)
            if "recovery" in intent and "original" in intent:
                # The original may have moved outside the run directory.
                continue
            connection.execute(
                "DELETE FROM script_publications WHERE run_id = ? AND node_id = ?",
                (run_id, node_id),
            )

    def has_unresolved(self, run_id: str) -> bool:
        """Keep managed directories until the user resolves retained file copies."""
        directory = self.history.path.parent / "publication_intents" / run_id
        try:
            assert_no_link_components(directory)
            if directory.exists() and any(directory.glob("*.json")):
                return True
        except (OSError, ValueError):
            return True
        with self.history._connect() as connection:
            return (
                connection.execute(
                    "SELECT 1 FROM script_publications "
                    "WHERE run_id = ? AND state != 'resolved' LIMIT 1",
                    (run_id,),
                ).fetchone()
                is not None
            )

    def acknowledge(self, run_id: str, node_id: str) -> None:
        """Mark an inspected result as reviewed; never remove its recovery copy."""
        try:
            with FileLock(self.history._lock_path(run_id), create_mode=None):
                with self.history._connect() as connection:
                    cursor = connection.execute(
                        "UPDATE script_publications SET state = 'resolved' "
                        "WHERE run_id = ? AND node_id = ? "
                        "AND state IN ('published', 'not_published', 'uncertain') "
                        "AND EXISTS (SELECT 1 FROM script_runs "
                        "WHERE id = ? AND status != 'running')",
                        (run_id, node_id, run_id),
                    )
                    if cursor.rowcount != 1:
                        raise ValueError(
                            "Publication needs inspection before it can be acknowledged"
                        )
        except (FileLockBusyError, FileNotFoundError) as error:
            raise ValueError(
                "The execution must finish before reviewing recovery copies"
            ) from error

    def records(self, run_id: str) -> tuple[PublicationRecord, ...]:
        """Classify interrupted publications and persist their inspected state."""
        try:
            with FileLock(self.history._lock_path(run_id), create_mode=None):
                return self._records(run_id, persist=True)
        except (FileLockBusyError, FileNotFoundError):
            return self._records(run_id, persist=False)

    def _records(self, run_id, *, persist):
        records = []
        with self.history._connect() as connection:
            rows = connection.execute(
                "SELECT node_id, intent, state FROM script_publications "
                "WHERE run_id = ? ORDER BY node_id",
                (run_id,),
            ).fetchall()
            for node, encoded, state in rows:
                data = json.loads(encoded)
                if state == "pending":
                    state = _inspect(data)
                    if persist:
                        connection.execute(
                            "UPDATE script_publications SET state = ? "
                            "WHERE run_id = ? AND node_id = ? AND state = 'pending' "
                            "AND EXISTS (SELECT 1 FROM script_runs "
                            "WHERE id = ? AND status != 'running')",
                            (state, run_id, node, run_id),
                        )
                records.append(
                    PublicationRecord(
                        run_id, node, Path(data["path"]), Path(data["recovery"]), state
                    )
                )
        return tuple(records)


def reconcile_published_recovery(publications, path: Path | None) -> str | None:
    """Report a separate recovery warning after the destination has committed."""
    if publications is None or path is None:
        return None
    try:
        publications.retained_source_entries(path, reconcile=True)
    except (OSError, ValueError, SQLiteError) as error:
        return (
            f"Publication completed. Recovery history could not be reconciled for {path}. "
            f"Recovery maintenance can retry. {error}"
        )
    return None


def _identity(path: Path) -> list[int]:
    assert_no_link_components(path)
    stat = path.lstat()
    return [stat.st_dev, stat.st_ino]


def _inspect(data: dict) -> str:
    """Classify only identities still matching the pre-exchange observation."""
    try:
        path = Path(data["path"])
        if _identity(path.parent) != data["parent"]:
            return "uncertain"
        destination = _identity(path)
        if destination == data["staged"] and _identity(Path(data["recovery"])) == data["original"]:
            return "published"
        if (
            destination == data["original"]
            and _identity(Path(data["staged_path"])) == data["staged"]
        ):
            return "not_published"
    except (OSError, ValueError):
        pass
    return "uncertain"
