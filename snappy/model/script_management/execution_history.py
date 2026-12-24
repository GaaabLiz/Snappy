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
from collections.abc import Iterator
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
    payload_pruned: int
    preview_expired: int


class ExecutionHistory:
    """Store run state in an explicitly selected local database.

    This class does not run scripts, and never replays an interrupted action.
    Call ``recover_interrupted`` on startup before displaying previous runs.
    """

    def __init__(self, path: Path):
        self.path = Path(path).absolute()
        self._summary_cache: OrderedDict[str, d.Script | None] = OrderedDict()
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
                "managed_directory INTEGER NOT NULL DEFAULT 0, log_identifier TEXT, "
                "dismissed INTEGER NOT NULL DEFAULT 0, summary_script_id TEXT, "
                "summary_script_name TEXT, summary_trigger_name TEXT, "
                "payload_pruned INTEGER NOT NULL DEFAULT 0, "
                "preview_expired INTEGER NOT NULL DEFAULT 0)"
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
            for name in ("summary_script_id", "summary_script_name", "summary_trigger_name"):
                if name not in columns:
                    connection.execute(f"ALTER TABLE script_runs ADD COLUMN {name} TEXT")
            if "payload_pruned" not in columns:
                connection.execute(
                    "ALTER TABLE script_runs ADD COLUMN payload_pruned INTEGER NOT NULL DEFAULT 0"
                )
            if "preview_expired" not in columns:
                connection.execute(
                    "ALTER TABLE script_runs ADD COLUMN preview_expired INTEGER NOT NULL DEFAULT 0"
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
            connection.execute(
                "CREATE INDEX IF NOT EXISTS script_runs_maintenance_dismissed "
                "ON script_runs(dismissed, finished_at, id)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS script_runs_maintenance_managed "
                "ON script_runs(managed_directory, finished_at, id)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS script_runs_maintenance_finished "
                "ON script_runs(finished_at, id)"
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

    def _remember_summary_script(self, run_id: str, script: d.Script | None) -> None:
        """Keep a small cache for list-row appearance without rereading each payload."""
        with self._summary_cache_lock:
            self._summary_cache[run_id] = script
            self._summary_cache.move_to_end(run_id)
            while len(self._summary_cache) > 100:
                self._summary_cache.popitem(last=False)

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
            trigger_name = next(
                (node.name for node in execution.script.nodes if node.id == execution.trigger_id),
                execution.trigger_id,
            )
            with self._connect() as connection:
                connection.execute(
                    "INSERT INTO script_runs (id, script, summary_script_id, summary_script_name, "
                    "summary_trigger_name, trigger_id, started_at, finished_at, status, "
                    "working_directory, context, results, managed_directory, log_identifier) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, ?, ?)",
                    (
                        execution.id,
                        serialize_resource(execution.script),
                        execution.script.id,
                        execution.script.name,
                        trigger_name,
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
        self._remember_summary_script(execution.id, execution.script)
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
                "SELECT id, trigger_id, started_at, finished_at, status, working_directory, "
                "log_identifier, summary_script_id, summary_script_name, summary_trigger_name "
                "FROM script_runs "
                f"WHERE {where} ORDER BY started_at DESC, id DESC LIMIT ? OFFSET ?",
                (*parameters, limit, offset),
            ).fetchall()
        with self._summary_cache_lock:
            scripts = {
                run_id: self._summary_cache[run_id]
                for run_id, *_ in rows
                if run_id in self._summary_cache
            }
            for run_id in scripts:
                self._summary_cache.move_to_end(run_id)
        uncached = [row[0] for row in rows if row[0] not in scripts]
        encoded_by_id = {}
        if uncached:
            placeholders = ", ".join("?" for _ in uncached)
            with self._connect() as connection:
                encoded_by_id = dict(
                    connection.execute(
                        f"SELECT id, script FROM script_runs WHERE id IN ({placeholders})", uncached
                    ).fetchall()
                )
        summaries = []
        backfills = []
        for (
            run_id,
            trigger_id,
            started,
            finished,
            state,
            directory,
            log_id,
            script_id,
            script_name,
            trigger_name,
        ) in rows:
            script = scripts.get(run_id)
            if run_id not in scripts:
                try:
                    script = deserialize_resource(encoded_by_id[run_id])
                    if not isinstance(script, d.Script):
                        raise ValueError("History definition is not a script")
                except (KeyError, TypeError, ValueError):
                    script = None
                scripts[run_id] = script
                self._remember_summary_script(run_id, script)
            if script_id is None or script_name is None or trigger_name is None:
                try:
                    if script is None:
                        raise ValueError("History definition is unavailable")
                    script_id, script_name = script.id, script.name
                    trigger_name = next(
                        (node.name for node in script.nodes if node.id == trigger_id), trigger_id
                    )
                except (KeyError, TypeError, ValueError):
                    script_id = script_name = run_id
                    trigger_name = trigger_id
                backfills.append((script_id, script_name, trigger_name, run_id))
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
        if backfills:
            with self._connect() as connection:
                connection.executemany(
                    "UPDATE script_runs SET summary_script_id = ?, summary_script_name = ?, "
                    "summary_trigger_name = ? WHERE id = ? AND (summary_script_id IS NULL "
                    "OR summary_script_name IS NULL OR summary_trigger_name IS NULL)",
                    backfills,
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
                "(instr(snappy_casefold(COALESCE(summary_script_name, CAST(script AS TEXT))), "
                "snappy_casefold(?)) > 0 "
                "OR instr(snappy_casefold(COALESCE(summary_script_id, id)), "
                "snappy_casefold(?)) > 0 "
                "OR instr(snappy_casefold(COALESCE(summary_trigger_name, trigger_id)), "
                "snappy_casefold(?)) > 0 "
                "OR instr(snappy_casefold(id), snappy_casefold(?)) > 0)"
            )
            parameters.extend((search, search, search, search))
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

    def iter_maintenance_entries(
        self,
        *,
        include_dismissed: bool = True,
        dismissed_only: bool = False,
        managed_only: bool = False,
        finished_only: bool = False,
        finished_before: datetime | None = None,
        status: str | None = None,
        payload_pruned: bool | None = None,
        log_or_preview_pending: bool = False,
        batch_size: int = 128,
    ) -> Iterator[MaintenanceEntry]:
        """Stream filtered cleanup metadata in small, mutation-safe batches."""
        if type(batch_size) is not int or not 1 <= batch_size <= 1000:
            raise ValueError("Maintenance batch size must be from 1 to 1000")
        if finished_before is not None:
            if finished_before.utcoffset() is None:
                raise ValueError("Maintenance cutoff must be timezone aware")
            cutoff = finished_before.astimezone(timezone.utc).isoformat()
        else:
            cutoff = None

        conditions = []
        parameters = []
        if not include_dismissed:
            conditions.append("dismissed = 0")
        if dismissed_only:
            conditions.append("dismissed = 1")
        if managed_only:
            conditions.append("managed_directory = 1")
        if status is not None:
            conditions.append("status = ?")
            parameters.append(status)
        if finished_only:
            conditions.extend(("finished_at IS NOT NULL", "status != ?"))
            parameters.append(d.ExecutionStatus.RUNNING.value)
        if cutoff is not None:
            conditions.extend(("finished_at <= ?", "status != ?"))
            parameters.extend((cutoff, d.ExecutionStatus.RUNNING.value))
        if payload_pruned is not None:
            conditions.append("payload_pruned = ?")
            parameters.append(int(payload_pruned))
        if log_or_preview_pending:
            conditions.append("(log_identifier IS NOT NULL OR preview_expired = 0)")

        order_by_finished = finished_only or cutoff is not None
        last_finished = None
        last_id = ""
        while True:
            where = " AND ".join(conditions)
            query_parameters = list(parameters)
            if order_by_finished and last_finished is not None:
                where = " AND ".join((where, "(finished_at > ? OR (finished_at = ? AND id > ?))"))
                query_parameters.extend((last_finished, last_finished, last_id))
            elif not order_by_finished:
                where = " AND ".join(("id > ?", where)) if where else "id > ?"
                query_parameters.insert(0, last_id)
            order = "finished_at, id" if order_by_finished else "id"
            with self._connect() as connection:
                rows = connection.execute(
                    "SELECT id, finished_at, status, working_directory, managed_directory, "
                    "log_identifier, dismissed, payload_pruned, preview_expired "
                    "FROM script_runs "
                    f"WHERE {where} ORDER BY {order} LIMIT ?",
                    (*query_parameters, batch_size),
                ).fetchall()
            if not rows:
                return
            for row in rows:
                yield MaintenanceEntry(*row)
            last_finished = rows[-1][1]
            last_id = rows[-1][0]

    def maintenance_entries(
        self, *, include_dismissed: bool = True
    ) -> tuple[MaintenanceEntry, ...]:
        """Read all run metadata for tests and small diagnostic callers."""
        return tuple(self.iter_maintenance_entries(include_dismissed=include_dismissed))

    def prune_dismissed_finished(
        self,
        *,
        retention_days: int,
        logs_root: Path,
        recovery_safe,
        now: datetime | None = None,
    ) -> tuple[str, ...]:
        """Compact dismissed payloads, then purge safe rows after retention.

        Once recovery is closed, serialized definitions, contexts and output
        previews are no longer needed for a dismissed row and are cleared. Its
        small maintenance record remains until the execution retention period
        expires and any managed directory is cleaned.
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

        def has_pending_intent(run_id):
            intents = self.path.parent / "publication_intents" / run_id
            assert_no_link_components(intents)
            return intents.exists() and any(intents.glob("*.json"))

        for entry in self.iter_maintenance_entries(
            dismissed_only=True, finished_only=True, payload_pruned=False
        ):
            try:
                if not entry.finished_at:
                    continue
                finished = datetime.fromisoformat(entry.finished_at)
                if finished.utcoffset() is None:
                    continue
                directory = Path(entry.working_directory)
                if not recovery_safe(entry.id, directory) or publications.has_unresolved(entry.id):
                    continue
                if has_pending_intent(entry.id):
                    continue
                lock = FileLock(self._lock_path(entry.id), create_mode=None)
                with lock:
                    if has_pending_intent(entry.id):
                        continue
                    with self._connect() as connection:
                        connection.execute("BEGIN IMMEDIATE")
                        row = connection.execute(
                            "SELECT finished_at, status, working_directory, managed_directory, "
                            "dismissed, payload_pruned FROM script_runs WHERE id = ?",
                            (entry.id,),
                        ).fetchone()
                        unresolved_publication = connection.execute(
                            "SELECT 1 FROM script_publications "
                            "WHERE run_id = ? AND state != 'resolved' LIMIT 1",
                            (entry.id,),
                        ).fetchone()
                        if (
                            row is None
                            or row[4] != 1
                            or row[1] == d.ExecutionStatus.RUNNING.value
                            or not row[0]
                            or row[5] == 1
                            or not recovery_safe(entry.id, Path(row[2]))
                            or unresolved_publication is not None
                        ):
                            continue
                        connection.execute(
                            "UPDATE script_runs SET script = ?, summary_script_id = '', "
                            "summary_script_name = '', summary_trigger_name = '', context = NULL, "
                            "results = '[]', payload_pruned = 1, preview_expired = 1 "
                            "WHERE id = ? AND dismissed = 1 "
                            "AND payload_pruned = 0",
                            (b"", entry.id),
                        )
            except (FileLockBusyError, OSError, TypeError, ValueError):
                continue

        for entry in self.iter_maintenance_entries(
            dismissed_only=True, finished_before=cutoff, payload_pruned=True
        ):
            try:
                directory = Path(entry.working_directory)
                if entry.managed_directory and directory.exists():
                    continue
                if not recovery_safe(entry.id, directory) or publications.has_unresolved(entry.id):
                    continue
                if has_pending_intent(entry.id):
                    continue
                lock = FileLock(self._lock_path(entry.id), create_mode=None)
                with lock:
                    if has_pending_intent(entry.id):
                        continue
                    with self._connect() as connection:
                        connection.execute("BEGIN IMMEDIATE")
                        row = connection.execute(
                            "SELECT finished_at, status, working_directory, managed_directory, "
                            "log_identifier, dismissed, payload_pruned "
                            "FROM script_runs WHERE id = ?",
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
                            or row[6] != 1
                            or row[1] == d.ExecutionStatus.RUNNING.value
                            or not row[0]
                            or datetime.fromisoformat(row[0]) > cutoff
                            or (row[3] and Path(row[2]).exists())
                            or not recovery_safe(entry.id, Path(row[2]))
                            or unresolved_publication is not None
                        ):
                            continue
                        if row[4]:
                            owners = connection.execute(
                                "SELECT COUNT(*), MIN(id) FROM script_runs "
                                "WHERE log_identifier = ?",
                                (row[4],),
                            ).fetchone()
                            if owners[0] != 1 or owners[1] != entry.id:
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
        return tuple(self.iter_running_working_directories())

    def iter_running_working_directories(self, *, batch_size: int = 128) -> Iterator[Path]:
        """Stream active working directories for cleanup overlap checks."""
        if type(batch_size) is not int or not 1 <= batch_size <= 1000:
            raise ValueError("Maintenance batch size must be from 1 to 1000")
        last_id = ""
        while True:
            with self._connect() as connection:
                rows = connection.execute(
                    "SELECT id, working_directory FROM script_runs "
                    "WHERE status = ? AND id > ? ORDER BY id LIMIT ?",
                    (d.ExecutionStatus.RUNNING.value, last_id, batch_size),
                ).fetchall()
            if not rows:
                return
            for _, directory in rows:
                if directory:
                    yield Path(directory)
            last_id = rows[-1][0]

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
        for entry in self.iter_maintenance_entries(status=d.ExecutionStatus.RUNNING.value):
            run_id = entry.id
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
