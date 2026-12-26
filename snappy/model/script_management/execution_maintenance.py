"""Run history recovery and managed-directory cleanup outside the GUI thread."""

from collections.abc import Callable
from pathlib import Path

from pylizlib.core.os.filesystem.locking import FileLockBusyError
from pylizlib.qt.handler.operation_core import GenericTask, Operation
from pylizlib.qt.handler.operation_domain import OperationInfo
from pylizlib.qt.handler.operation_runner import OperationRunner
from PySide6.QtCore import QObject, Signal

from snappy.model.script_management.execution_cleanup import clean_expired_directories
from snappy.model.script_management.execution_deferred_publication import (
    recover_deferred_publications,
)
from snappy.model.script_management.execution_history import ExecutionHistory
from snappy.model.script_management.execution_log_retention import expire_execution_logs
from snappy.model.script_management.execution_publication import ExecutionPublications
from snappy.model.script_management.execution_tree_publication import (
    pending_tree_publications,
    recover_tree_publications,
    tree_publication_affects_path,
)


class ExecutionMaintenance(QObject):
    """Recover interrupted runs and clean only explicitly safe expired folders.

    ``completed`` carries unresolved run IDs and the cleanup report. The caller
    supplies the configured retention and the recovery-safety check; unknown
    recovery state must be treated as unsafe by that check.
    """

    completed = Signal(object, object)
    logs_expired = Signal(object)
    failed = Signal(str)

    def __init__(self, history: ExecutionHistory, root: Path, *, parent: QObject | None = None):
        super().__init__(parent)
        self.history = history
        self.root = Path(root)
        self._runner: OperationRunner | None = None
        self._operation: Operation | None = None

    def start(
        self,
        *,
        recovery_safe: Callable,
        retention_days: int = 30,
        log_retention_days: int = 0,
        protected: tuple[Path, ...] = (),
    ) -> None:
        """Schedule maintenance on a PylizLib worker; reject overlapping runs."""
        if self._runner is not None:
            raise ValueError("Maintenance is already running")

        def work():
            tree_problems = recover_tree_publications(self.history.locks)
            try:
                tree_publications = pending_tree_publications(self.history.locks)
            except FileLockBusyError:
                tree_publications = ()
                tree_state_known = False
            else:
                tree_state_known = True
            tree_recovery_globally_unsafe = (
                not tree_state_known
                or str(self.history.locks / "tree-publication.lock") in tree_problems
            )
            unresolved = tuple(
                dict.fromkeys(
                    (
                        *tree_problems,
                        *self.history.recover_interrupted(),
                        *recover_deferred_publications(self.history),
                    )
                )
            )
            publications = ExecutionPublications(self.history)

            def safe_to_cleanup(run_id, path):
                return (
                    not tree_recovery_globally_unsafe
                    and not any(
                        tree_publication_affects_path(publication, path)
                        for publication in tree_publications
                    )
                    and run_id not in unresolved
                    and not publications.has_unresolved(run_id)
                    and recovery_safe(run_id, path)
                )

            report = clean_expired_directories(
                self.history,
                self.root,
                retention_days=retention_days,
                recovery_safe=safe_to_cleanup,
                protected=protected,
            )
            logs = expire_execution_logs(
                self.history, self.history.path.parent / "logs", retention_days=log_retention_days
            )
            self.history.prune_dismissed_finished(
                retention_days=retention_days,
                logs_root=self.history.path.parent / "logs",
                recovery_safe=safe_to_cleanup,
            )
            return unresolved, report, logs

        operation = Operation(
            [GenericTask("execution-maintenance", work)],
            OperationInfo("execution-maintenance", "Recover script runs"),
        )
        runner = OperationRunner(max_threads=1)
        runner.setParent(self)
        runner.runner_finish.connect(self._finish)
        self._operation = operation
        self._runner = runner
        runner.add(operation)
        runner.start()

    def _finish(self, statistics) -> None:
        operation, runner = self._operation, self._runner
        self._operation = self._runner = None
        if operation is None or runner is None:
            self.failed.emit("Execution maintenance completed without an active operation")
            return
        if operation.is_failed():
            self.failed.emit(operation.error or "Execution maintenance failed")
        else:
            unresolved, report, logs = operation.tasks[0].result
            self.logs_expired.emit(logs)
            self.completed.emit(unresolved, report)
        runner.deleteLater()
