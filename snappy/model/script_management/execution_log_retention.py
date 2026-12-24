"""Expire local command logs without removing execution summaries."""

import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pylizlib.core.log.run_logs import RunLogStore
from pylizlib.core.os.filesystem.locking import FileLock, FileLockBusyError
from pylizlib.core.os.paths.safety import assert_no_link_components

from snappy.domain.script_definitions import ExecutionStatus
from snappy.model.script_management.execution_history import ExecutionHistory


@dataclass(frozen=True)
class LogRetentionReport:
    """Run IDs whose log files or stored previews expired and IDs needing attention."""

    removed: tuple[str, ...]
    skipped: tuple[str, ...]
    previews_cleared: tuple[str, ...] = ()


def expire_execution_logs(
    history: ExecutionHistory, root: Path, *, retention_days: int, now: datetime | None = None
) -> LogRetentionReport:
    """Remove expired logs only after acquiring the run's native lock.

    Zero retains logs indefinitely. An unavailable lock or shared identifier
    leaves the logs untouched. Expired output previews are removed with logs.
    """
    if type(retention_days) is not int or retention_days < 0:
        raise ValueError("Retention must be a non-negative number of days")
    if retention_days == 0:
        return LogRetentionReport((), ())
    now = now or datetime.now(timezone.utc)
    if now.utcoffset() is None:
        raise ValueError("Current time must be timezone aware")
    root = Path(root).absolute()
    assert_no_link_components(root)
    logs = RunLogStore(root)
    removed, skipped = [], []
    previews_cleared = []
    cutoff = now - timedelta(days=retention_days)
    for entry in history.iter_maintenance_entries(
        finished_before=cutoff, log_or_preview_pending=True
    ):
        try:
            if not entry.finished_at:
                continue
            finished = datetime.fromisoformat(entry.finished_at)
            if finished.utcoffset() is None:
                raise ValueError("Invalid completion timestamp")
            if finished > cutoff:
                continue
            lock = FileLock(history._lock_path(entry.id), create_mode=None)
            with lock:
                assert_no_link_components(root)
                with history._connect() as connection:
                    connection.execute("BEGIN IMMEDIATE")
                    row = connection.execute(
                        "SELECT status, finished_at, results, log_identifier, preview_expired "
                        "FROM script_runs WHERE id = ?",
                        (entry.id,),
                    ).fetchone()
                    if (
                        row is None
                        or row[0] == ExecutionStatus.RUNNING.value
                        or not row[1]
                        or datetime.fromisoformat(row[1]) > cutoff
                    ):
                        continue
                    results = json.loads(row[2])
                    if not isinstance(results, list):
                        raise ValueError("Invalid execution results")
                    preview_changed = False
                    for result in results:
                        if isinstance(result, dict):
                            if "output" in result:
                                result.pop("output")
                                preview_changed = True
                    identifier = row[3]
                    log_removed = False
                    if identifier:
                        owners = connection.execute(
                            "SELECT COUNT(*), MIN(id) FROM script_runs WHERE log_identifier = ?",
                            (identifier,),
                        ).fetchone()
                        if owners[0] == 1 and owners[1] == entry.id:
                            if not logs.remove(identifier):
                                raise ValueError("Invalid log identifier")
                            identifier = None
                            log_removed = True
                        else:
                            skipped.append(entry.id)
                    if preview_changed or identifier != row[3] or not row[4]:
                        connection.execute(
                            "UPDATE script_runs SET log_identifier = ?, results = ?, "
                            "preview_expired = 1 "
                            "WHERE id = ? AND status != ?",
                            (
                                identifier,
                                json.dumps(results, ensure_ascii=False),
                                entry.id,
                                ExecutionStatus.RUNNING.value,
                            ),
                        )
                    if log_removed:
                        removed.append(entry.id)
                    if preview_changed:
                        previews_cleared.append(entry.id)
        except (FileLockBusyError, OSError, TypeError, ValueError):
            skipped.append(entry.id)
    return LogRetentionReport(tuple(removed), tuple(skipped), tuple(previews_cleared))
