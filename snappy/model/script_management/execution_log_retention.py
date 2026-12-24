"""Expire local command logs without removing execution summaries."""

import json
from collections import Counter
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
    """Run IDs whose logs were removed and IDs needing attention."""

    removed: tuple[str, ...]
    skipped: tuple[str, ...]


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
    entries = history.maintenance_entries(include_dismissed=True)
    identifier_counts = Counter(entry.log_identifier for entry in entries if entry.log_identifier)
    removed, skipped = [], []
    for entry in entries:
        if (
            not entry.log_identifier
            or not entry.finished_at
            or entry.status == ExecutionStatus.RUNNING.value
        ):
            continue
        try:
            finished = datetime.fromisoformat(entry.finished_at)
            if finished.utcoffset() is None:
                raise ValueError("Invalid completion timestamp")
            if finished > now - timedelta(days=retention_days):
                continue
            # A duplicated identifier could refer to another run's data.
            if identifier_counts[entry.log_identifier] != 1:
                skipped.append(entry.id)
                continue
            lock = FileLock(history._lock_path(entry.id), create_mode=None)
            with lock:
                assert_no_link_components(root)
                with history._connect() as connection:
                    connection.execute("BEGIN IMMEDIATE")
                    owners = connection.execute(
                        "SELECT id, status, results FROM script_runs WHERE log_identifier = ?",
                        (entry.log_identifier,),
                    ).fetchall()
                    if (
                        len(owners) != 1
                        or owners[0][0] != entry.id
                        or owners[0][1] == ExecutionStatus.RUNNING.value
                    ):
                        raise ValueError("Log ownership changed")
                    results = json.loads(owners[0][2])
                    if not isinstance(results, list):
                        raise ValueError("Invalid execution results")
                    for result in results:
                        if isinstance(result, dict):
                            result.pop("output", None)
                    if not logs.remove(entry.log_identifier):
                        raise ValueError("Invalid log identifier")
                    connection.execute(
                        "UPDATE script_runs SET log_identifier = NULL, results = ? "
                        "WHERE id = ? AND log_identifier = ? AND status != ?",
                        (
                            json.dumps(results, ensure_ascii=False),
                            entry.id,
                            entry.log_identifier,
                            ExecutionStatus.RUNNING.value,
                        ),
                    )
            removed.append(entry.id)
        except (FileLockBusyError, OSError, ValueError):
            skipped.append(entry.id)
    return LogRetentionReport(tuple(removed), tuple(skipped))
