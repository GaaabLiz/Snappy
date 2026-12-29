"""Run history recovery and managed-directory cleanup outside the GUI thread."""

from collections.abc import Callable
from pathlib import Path

from pylizlib.qt.handler.operation_core import GenericTask, Operation
from pylizlib.qt.handler.operation_domain import OperationInfo
from pylizlib.qt.handler.operation_runner import OperationRunner
from PySide6.QtCore import QObject, Signal

from snappy.core.scripts.history.store import ExecutionHistory
from snappy.core.scripts.recovery.maintenance import run_maintenance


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

    @property
    def running(self) -> bool:
        return self._runner is not None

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
            return run_maintenance(
                self.history,
                self.root,
                recovery_safe=recovery_safe,
                retention_days=retention_days,
                log_retention_days=log_retention_days,
                protected=protected,
            )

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
