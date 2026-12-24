"""Persist local run records and detect runs interrupted by process exit.

Each active run holds a native lock in addition to its SQLite record. Recovery
marks a run interrupted only after that lock is available, so another running
Snappy process is not mistaken for a crashed one.
"""

import json
import os
import re
import sqlite3
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Lock

from pylizlib.core.os.filesystem.atomic import AtomicFile
from pylizlib.core.os.filesystem.locking import FileLock, FileLockBusyError
from pylizlib.core.os.paths.safety import assert_no_link_components

from snappy.domain import script_definitions as d
from snappy.model.script_management.serialization import deserialize_resource, serialize_resource

LIVE_EXECUTION_PHASES = frozenset(
    {
        "preparing",
        "installing_snapshot",
        "stopping",
        "finishing",
        "waiting_input",
        "snapshot_input",
        "showing_alert",
    }
)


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


@dataclass(frozen=True)
class ExecutionSummary:
    """Small list row; action results and captured context load on selection."""

    id: str
    script_id: str
    script_name: str
    trigger_id: str
    trigger_name: str
    started_at: str
    finished_at: str | None
    status: str
    working_directory: str
    log_identifier: str | None
    script: d.Script | None


@dataclass(frozen=True)
class MaintenanceEntry:
    """Metadata needed by cleanup and log retention without loading run payloads."""

    id: str
    finished_at: str | None
    status: str
    working_directory: str
    managed_directory: int
    log_identifier: str | None
    dismissed: int


class ExecutionHistory:
    """Store run state in an explicitly selected local database.

    This class does not run scripts, and never replays an interrupted action.
    Call ``recover_interrupted`` on startup before displaying previous runs.
    """

    def __init__(self, path: Path):
        self.path = Path(path).absolute()
        self._summary_cache: OrderedDict[str, tuple[bytes, d.Script | None]] = OrderedDict()
        self._summary_cache_lock = Lock()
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
            connection.execute(
                "CREATE INDEX IF NOT EXISTS script_runs_history_order "
                "ON script_runs(dismissed, started_at DESC, id DESC)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS script_runs_history_status "
                "ON script_runs(dismissed, status, started_at DESC, id DESC)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS script_runs_log_identifier "
                "ON script_runs(log_identifier)"
            )

    @contextmanager
    def _connect(self):
        assert_no_link_components(self.path)
        connection = sqlite3.connect(self.path, timeout=5)
        connection.create_function(
            "snappy_casefold",
            1,
            lambda value: value.casefold() if isinstance(value, str) else "",
            deterministic=True,
        )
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

    def entries_page(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        search: str = "",
        status: str = "",
        include_recovery: bool = False,
        phase_ids: tuple[str, ...] | None = None,
        excluded_phase_ids: tuple[str, ...] | None = None,
    ) -> tuple[tuple[ExecutionSummary, ...], int]:
        """Read one page of run summaries, leaving results and context in SQLite."""
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("History page size must be from 1 to 100")
        if type(offset) is not int or offset < 0:
            raise ValueError("History page offset must be non-negative")
        if not isinstance(search, str) or not isinstance(status, str):
            raise ValueError("History filters must be text")

        where, parameters = self._history_filter(
            search, status, include_recovery, phase_ids, excluded_phase_ids
        )
        with self._connect() as connection:
            total = connection.execute(
                f"SELECT COUNT(*) FROM script_runs WHERE {where}", parameters
            ).fetchone()[0]
            rows = connection.execute(
                "SELECT id, script, trigger_id, started_at, finished_at, status, "
                "working_directory, log_identifier FROM script_runs "
                f"WHERE {where} ORDER BY started_at DESC, id DESC LIMIT ? OFFSET ?",
                (*parameters, limit, offset),
            ).fetchall()
        summaries = []
        for run_id, encoded, trigger_id, started, finished, state, directory, log_id in rows:
            with self._summary_cache_lock:
                cached = self._summary_cache.get(run_id)
                if cached is not None and cached[0] == encoded:
                    script = cached[1]
                    self._summary_cache.move_to_end(run_id)
                else:
                    try:
                        script = deserialize_resource(encoded)
                        if not isinstance(script, d.Script):
                            raise ValueError("History definition is not a script")
                    except (TypeError, ValueError):
                        script = None
                    self._summary_cache[run_id] = (encoded, script)
                    self._summary_cache.move_to_end(run_id)
                    if len(self._summary_cache) > 100:
                        self._summary_cache.popitem(last=False)
            if script is not None:
                trigger_name = next(
                    (node.name for node in script.nodes if node.id == trigger_id), trigger_id
                )
                script_id, script_name = script.id, script.name
            else:
                script = None
                script_id = script_name = run_id
                trigger_name = trigger_id
            summaries.append(
                ExecutionSummary(
                    run_id,
                    script_id,
                    script_name,
                    trigger_id,
                    trigger_name,
                    started,
                    finished,
                    state,
                    directory,
                    log_id,
                    script,
                )
            )
        return tuple(summaries), total

    @staticmethod
    def _history_filter(
        search: str,
        status: str,
        include_recovery: bool,
        phase_ids: tuple[str, ...] | None,
        excluded_phase_ids: tuple[str, ...] | None,
    ):
        search = search.strip()
        conditions = ["dismissed = 0"]
        parameters = []
        if include_recovery:
            conditions[0] = (
                "(dismissed = 0 OR EXISTS (SELECT 1 FROM script_publications "
                "WHERE run_id = script_runs.id AND state != 'resolved'))"
            )
        if status:
            conditions.append("status = ?")
            parameters.append("running" if status in LIVE_EXECUTION_PHASES else status)
            if status in LIVE_EXECUTION_PHASES:
                if phase_ids:
                    placeholders = ", ".join("?" for _ in phase_ids)
                    conditions.append(f"id IN ({placeholders})")
                    parameters.extend(phase_ids)
                else:
                    conditions.append("0")
            elif status == "running" and excluded_phase_ids:
                placeholders = ", ".join("?" for _ in excluded_phase_ids)
                conditions.append(f"id NOT IN ({placeholders})")
                parameters.extend(excluded_phase_ids)
        if search:
            conditions.append(
                "(instr(snappy_casefold(CAST(script AS TEXT)), snappy_casefold(?)) > 0 "
                "OR instr(snappy_casefold(id), snappy_casefold(?)) > 0 "
                "OR instr(snappy_casefold(trigger_id), snappy_casefold(?)) > 0)"
            )
            parameters.extend((search, search, search))
        return " AND ".join(conditions), tuple(parameters)

    def entry_offset(
        self,
        run_id: str,
        *,
        search: str = "",
        status: str = "",
        include_recovery: bool = False,
        phase_ids: tuple[str, ...] | None = None,
        excluded_phase_ids: tuple[str, ...] | None = None,
    ) -> int | None:
        """Return a visible run's zero-based position in the descending history order."""
        if not isinstance(search, str) or not isinstance(status, str):
            raise ValueError("History filters must be text")
        where, parameters = self._history_filter(
            search, status, include_recovery, phase_ids, excluded_phase_ids
        )
        with self._connect() as connection:
            row = connection.execute(
                f"SELECT started_at FROM script_runs WHERE id = ? AND {where}",
                (run_id, *parameters),
            ).fetchone()
            if row is None:
                return None
            return connection.execute(
                "SELECT COUNT(*) FROM script_runs WHERE "
                f"{where} AND (started_at > ? OR (started_at = ? AND id > ?))",
                (*parameters, row[0], row[0], run_id),
            ).fetchone()[0]

    def entry(self, run_id: str) -> HistoryEntry | None:
        """Load one complete record when the user selects its history row."""
        with self._connect() as connection:
            row = connection.execute(
                "SELECT id, script, trigger_id, started_at, finished_at, status, "
                "working_directory, context, results, managed_directory, log_identifier "
                "FROM script_runs WHERE id = ?",
                (run_id,),
            ).fetchone()
        return HistoryEntry(*row) if row is not None else None

    def maintenance_entries(
        self, *, include_dismissed: bool = True
    ) -> tuple[MaintenanceEntry, ...]:
        """Read only run metadata used for cleanup and log retention."""
        where = "" if include_dismissed else " WHERE dismissed = 0"
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT id, finished_at, status, working_directory, managed_directory, "
                f"log_identifier, dismissed FROM script_runs{where} ORDER BY started_at, id"
            ).fetchall()
        return tuple(MaintenanceEntry(*row) for row in rows)

    def prune_dismissed_finished(
        self,
        *,
        retention_days: int,
        logs_root: Path,
        recovery_safe,
        now: datetime | None = None,
    ) -> tuple[str, ...]:
        """Purge dismissed history after retention, once recovery and owned data are safe.

        Dismissed rows stay available to recovery and managed-directory cleanup
        through the configured execution retention period. This method removes
        each row and its attached run logs only after recovery is closed and any
        managed directory has already been cleaned.
        """
        if type(retention_days) is not int or retention_days < 1:
            raise ValueError("Retention must be a positive number of days")
        now = now or datetime.now(timezone.utc)
        if now.utcoffset() is None:
            raise ValueError("Current time must be timezone aware")
        from pylizlib.core.log.run_logs import RunLogStore

        from snappy.model.script_management.execution_publication import ExecutionPublications

        publications = ExecutionPublications(self)
        log_store = None
        removed = []
        cutoff = now - timedelta(days=retention_days)
        for entry in self.maintenance_entries(include_dismissed=True):
            if (
                not entry.dismissed
                or not entry.finished_at
                or entry.status == d.ExecutionStatus.RUNNING.value
            ):
                continue
            try:
                finished = datetime.fromisoformat(entry.finished_at)
                if finished.utcoffset() is None or finished > cutoff:
                    continue
                directory = Path(entry.working_directory)
                if entry.managed_directory and directory.exists():
                    continue
                if not recovery_safe(entry.id, directory) or publications.has_unresolved(entry.id):
                    continue
                intents = self.path.parent / "publication_intents" / entry.id
                assert_no_link_components(intents)
                if intents.exists() and any(intents.glob("*.json")):
                    continue
                lock = FileLock(self._lock_path(entry.id), create_mode=None)
                with lock:
                    assert_no_link_components(intents)
                    if intents.exists() and any(intents.glob("*.json")):
                        continue
                    with self._connect() as connection:
                        connection.execute("BEGIN IMMEDIATE")
                        row = connection.execute(
                            "SELECT finished_at, status, working_directory, managed_directory, "
                            "log_identifier, dismissed FROM script_runs WHERE id = ?",
                            (entry.id,),
                        ).fetchone()
                        unresolved_publication = connection.execute(
                            "SELECT 1 FROM script_publications "
                            "WHERE run_id = ? AND state != 'resolved' LIMIT 1",
                            (entry.id,),
                        ).fetchone()
                        if (
                            row is None
                            or row[5] != 1
                            or row[1] == d.ExecutionStatus.RUNNING.value
                            or not row[0]
                            or datetime.fromisoformat(row[0]) > cutoff
                            or (row[3] and Path(row[2]).exists())
                            or not recovery_safe(entry.id, Path(row[2]))
                            or unresolved_publication is not None
                        ):
                            continue
                        if row[4]:
                            owner_count = connection.execute(
                                "SELECT COUNT(*) FROM script_runs WHERE log_identifier = ?",
                                (row[4],),
                            ).fetchone()[0]
                            if owner_count != 1:
                                continue
                            if log_store is None:
                                log_store = RunLogStore(logs_root)
                            if not log_store.remove(row[4]):
                                continue
                        connection.execute(
                            "DELETE FROM script_publications "
                            "WHERE run_id = ? AND state = 'resolved'",
                            (entry.id,),
                        )
                        connection.execute("DELETE FROM script_runs WHERE id = ?", (entry.id,))
                removed.append(entry.id)
            except (FileLockBusyError, OSError, TypeError, ValueError):
                continue
        return tuple(removed)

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
