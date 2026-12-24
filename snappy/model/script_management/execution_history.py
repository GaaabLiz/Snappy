"""Persist local run records and detect runs interrupted by process exit.

Each active run holds a native lock in addition to its SQLite record. Recovery
marks a run interrupted only after that lock is available, so another running
Snappy process is not mistaken for a crashed one.
"""

import json
import os
import re
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from pylizlib.core.os.filesystem.atomic import AtomicFile
from pylizlib.core.os.filesystem.locking import FileLock, FileLockBusyError
from pylizlib.core.os.paths.safety import assert_no_link_components

from snappy.domain import script_definitions as d
from snappy.model.script_management.serialization import serialize_resource


@dataclass(frozen=True)
class HistoryEntry:
    """The saved state of one execution, including the captured definition."""

    id: str
    script: bytes
    trigger_id: str
    started_at: str
    finished_at: str | None
    status: str
    working_directory: str
    context: str | None
    results: str
    managed_directory: int
    log_identifier: str | None


class ExecutionHistory:
    """Store run state in an explicitly selected local database.

    This class does not run scripts, and never replays an interrupted action.
    Call ``recover_interrupted`` on startup before displaying previous runs.
    """

    def __init__(self, path: Path):
        self.path = Path(path).absolute()
        assert_no_link_components(self.path)
        if not self.path.parent.is_dir():
            raise ValueError("History directory must exist")
        try:
            descriptor = AtomicFile.open_file(
                self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600
            )
        except FileExistsError:
            pass
        else:
            os.close(descriptor)
        self.locks = self.path.parent / "execution_locks"
        assert_no_link_components(self.locks)
        self.locks.mkdir(mode=0o700, exist_ok=True)
        assert_no_link_components(self.locks)
        with self._connect() as connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS script_runs (id TEXT PRIMARY KEY, "
                "script BLOB NOT NULL, trigger_id TEXT NOT NULL, started_at TEXT NOT NULL, "
                "finished_at TEXT, status TEXT NOT NULL, working_directory TEXT NOT NULL, "
                "context TEXT, results TEXT NOT NULL, "
                "managed_directory INTEGER NOT NULL DEFAULT 0, log_identifier TEXT)"
            )
            columns = {row[1] for row in connection.execute("PRAGMA table_info(script_runs)")}
            if "managed_directory" not in columns:
                connection.execute(
                    "ALTER TABLE script_runs ADD COLUMN managed_directory "
                    "INTEGER NOT NULL DEFAULT 0"
                )
            if "log_identifier" not in columns:
                connection.execute("ALTER TABLE script_runs ADD COLUMN log_identifier TEXT")
            if "dismissed" not in columns:
                connection.execute(
                    "ALTER TABLE script_runs ADD COLUMN dismissed INTEGER NOT NULL DEFAULT 0"
                )

    @contextmanager
    def _connect(self):
        assert_no_link_components(self.path)
        connection = sqlite3.connect(self.path, timeout=5)
        try:
            connection.execute("PRAGMA synchronous=FULL")
            with connection:
                yield connection
        finally:
            connection.close()

    def _lock_path(self, run_id: str) -> Path:
        if not re.fullmatch(r"[0-9a-f]{32}", run_id):
            raise ValueError("Invalid execution ID")
        path = self.locks / f"{run_id}.lock"
        assert_no_link_components(path)
        return path

    def begin(
        self,
        execution: d.Execution,
        *,
        managed_directory: bool = False,
        log_identifier: str | None = None,
    ):
        """Record a run and hold its lock until the returned lease is finished."""
        if execution.status is not d.ExecutionStatus.RUNNING:
            raise ValueError("Only running executions can be started")
        lock = FileLock(self._lock_path(execution.id))
        lock.__enter__()
        try:
            context = (
                json.dumps(asdict(execution.context), ensure_ascii=False)
                if execution.context
                else None
            )
            results = json.dumps([asdict(item) for item in execution.results], ensure_ascii=False)
            with self._connect() as connection:
                connection.execute(
                    "INSERT INTO script_runs (id, script, trigger_id, started_at, finished_at, "
                    "status, working_directory, context, results, managed_directory, "
                    "log_identifier) "
                    "VALUES (?, ?, ?, ?, NULL, ?, ?, ?, ?, ?, ?)",
                    (
                        execution.id,
                        serialize_resource(execution.script),
                        execution.trigger_id,
                        execution.started_at.isoformat(),
                        execution.status.value,
                        execution.working_directory,
                        context,
                        results,
                        int(managed_directory),
                        log_identifier,
                    ),
                )
        except BaseException:
            lock.__exit__(None, None, None)
            raise
        return HistoryLease(self, execution.id, lock)

    def entries(
        self, *, include_dismissed: bool = False, include_recovery: bool = False
    ) -> tuple[HistoryEntry, ...]:
        """Read visible runs; an initialized publication store can include open recoveries."""
        recovery = (
            " OR EXISTS (SELECT 1 FROM script_publications"
            " WHERE run_id = script_runs.id AND state != 'resolved')"
            if include_recovery
            else ""
        )
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT id, script, trigger_id, started_at, finished_at, status, "
                "working_directory, context, results, managed_directory, log_identifier "
                f"FROM script_runs WHERE (? OR dismissed = 0{recovery}) ORDER BY started_at, id",
                (include_dismissed,),
            ).fetchall()
        return tuple(HistoryEntry(*row) for row in rows)

    def running_working_directories(self) -> tuple[Path, ...]:
        """Read working directories of active records across profile instances."""
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT working_directory FROM script_runs WHERE status = ?",
                (d.ExecutionStatus.RUNNING.value,),
            ).fetchall()
        return tuple(Path(path) for (path,) in rows if path)

    def dismiss_finished(self, run_id: str) -> bool:
        """Remove a finished run from the UI after checking its lock and status.

        The internal record remains available to retention and recovery so that
        dismissing history cannot orphan managed files or recovery copies.
        """
        lock = FileLock(self._lock_path(run_id), create_mode=None)
        try:
            with lock:
                with self._connect() as connection:
                    cursor = connection.execute(
                        "UPDATE script_runs SET dismissed = 1 "
                        "WHERE id = ? AND status != ? AND finished_at IS NOT NULL "
                        "AND dismissed = 0",
                        (run_id, d.ExecutionStatus.RUNNING.value),
                    )
                    return cursor.rowcount == 1
        except (FileLockBusyError, FileNotFoundError):
            return False

    def recover_interrupted(self) -> tuple[str, ...]:
        """Mark unlocked running records interrupted; leave active runs intact.

        Missing or unsafe lock files are reported as IDs and left unchanged.
        """
        problems = []
        with self._connect() as connection:
            pending = [
                row[0]
                for row in connection.execute(
                    "SELECT id FROM script_runs WHERE status = ?",
                    (d.ExecutionStatus.RUNNING.value,),
                )
            ]
        for run_id in pending:
            try:
                lock = FileLock(self._lock_path(run_id), create_mode=None)
                with lock:
                    with self._connect() as connection:
                        connection.execute(
                            "UPDATE script_runs SET status = ?, finished_at = ? "
                            "WHERE id = ? AND status = ?",
                            (
                                d.ExecutionStatus.INTERRUPTED.value,
                                datetime.now(timezone.utc).isoformat(),
                                run_id,
                                d.ExecutionStatus.RUNNING.value,
                            ),
                        )
            except FileLockBusyError:
                continue
            except (OSError, ValueError):
                problems.append(run_id)
        return tuple(problems)


class HistoryLease:
    """Own the active-run lock while publishing confirmed action results."""

    def __init__(self, history: ExecutionHistory, run_id: str, lock: FileLock):
        self.history = history
        self.run_id = run_id
        self._lock = lock
        self._closed = False

    def update_action(self, result: d.ActionResult) -> None:
        """Persist one node's observed state and output while the run is active."""
        if self._closed:
            raise ValueError("History lease is closed")
        with self.history._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT results, status FROM script_runs WHERE id = ?", (self.run_id,)
            ).fetchone()
            if row is None or row[1] != d.ExecutionStatus.RUNNING.value:
                raise ValueError("Run is not active")
            results = json.loads(row[0])
            matches = [
                index for index, item in enumerate(results) if item["node_id"] == result.node_id
            ]
            if len(matches) != 1:
                raise ValueError("Unknown action ID")
            results[matches[0]] = asdict(result)
            connection.execute(
                "UPDATE script_runs SET results = ? WHERE id = ?",
                (json.dumps(results, ensure_ascii=False), self.run_id),
            )

    def finish(self, execution: d.Execution) -> None:
        """Persist a final outcome before releasing the run's lock."""
        if (
            self._closed
            or execution.id != self.run_id
            or execution.status is d.ExecutionStatus.RUNNING
        ):
            raise ValueError("Invalid final execution")
        with self.history._connect() as connection:
            cursor = connection.execute(
                "UPDATE script_runs SET status = ?, finished_at = ?, results = ? "
                "WHERE id = ? AND status = ?",
                (
                    execution.status.value,
                    (execution.finished_at or datetime.now(timezone.utc)).isoformat(),
                    json.dumps([asdict(item) for item in execution.results], ensure_ascii=False),
                    self.run_id,
                    d.ExecutionStatus.RUNNING.value,
                ),
            )
            if cursor.rowcount != 1:
                raise ValueError("Run is not active")
        self.close()

    def close(self) -> None:
        """Release the lock; an unfinished record will be recovered later."""
        if not self._closed:
            self._lock.__exit__(None, None, None)
            self._closed = True
