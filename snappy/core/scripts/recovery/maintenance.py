"""Coordinate recovery before expiring managed directories and history."""

from collections.abc import Callable
from pathlib import Path
from sqlite3 import Error as SQLiteError

from pylizlib.core.os.filesystem.locking import FileLockBusyError

from snappy.core.scripts.history.retention import expire_execution_logs
from snappy.core.scripts.history.store import ExecutionHistory
from snappy.core.scripts.recovery.cleanup import clean_expired_directories
from snappy.core.scripts.recovery.deferred import (
    recover_deferred_publications,
)
from snappy.core.scripts.recovery.publication import ExecutionPublications
from snappy.core.scripts.recovery.tree_publication import (
    pending_tree_publications,
    recover_tree_publications,
    tree_publication_affects_path,
)
from snappy.core.scripts.recovery.tree_versions import retained_tree_versions


def run_maintenance(
    history: ExecutionHistory,
    root: Path,
    *,
    recovery_safe: Callable[[str, Path], bool],
    retention_days: int = 30,
    log_retention_days: int = 0,
    protected: tuple[Path, ...] = (),
):
    """Return unresolved recoveries, directory cleanup report and expired logs."""
    tree_problems = recover_tree_publications(history.locks)
    try:
        tree_publications = pending_tree_publications(history.locks)
    except FileLockBusyError:
        tree_publications = ()
        tree_state_known = False
    else:
        tree_state_known = True
    tree_recovery_globally_unsafe = (
        not tree_state_known or str(history.locks / "tree-publication.lock") in tree_problems
    )
    unresolved = tuple(
        dict.fromkeys(
            (
                *tree_problems,
                *history.recover_interrupted(),
                *recover_deferred_publications(history),
            )
        )
    )
    publications = ExecutionPublications(history)
    if not tree_recovery_globally_unsafe:
        try:
            for version in retained_tree_versions(history.locks):
                if version.status == "valid" and version.recovery_path is not None:
                    publications.retained_source_entries(version.recovery_path, reconcile=True)
        except (OSError, ValueError, FileLockBusyError, SQLiteError):
            tree_recovery_globally_unsafe = True

    def safe_to_cleanup(run_id, path):
        return (
            not tree_recovery_globally_unsafe
            and not any(
                tree_publication_affects_path(publication, path)
                for publication in tree_publications
            )
            and run_id not in unresolved
            and not publications.has_unresolved(run_id)
            and not publications.has_retained_sources(path)
            and recovery_safe(run_id, path)
        )

    report = clean_expired_directories(
        history,
        root,
        retention_days=retention_days,
        recovery_safe=safe_to_cleanup,
        protected=protected,
    )
    logs = expire_execution_logs(
        history, history.path.parent / "logs", retention_days=log_retention_days
    )
    history.prune_dismissed_finished(
        retention_days=retention_days,
        logs_root=history.path.parent / "logs",
        recovery_safe=safe_to_cleanup,
    )
    return unresolved, report, logs
