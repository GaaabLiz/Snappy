"""Schedule independent script operations with a shared worker pool."""

from collections.abc import Callable

from pylizlib.qt.handler.operation_runner import OperationRunner
from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal

from snappy.core.scripts.execution.preparation import PreparedExecution
from snappy.model.script_management.execution_operation import build_operation, summarize_operation


class _WorkerSignals(QObject):
    completed = Signal(str, str, object, object)


class _Worker(QRunnable):
    def __init__(self, run_id, phase, callback):
        super().__init__()
        self.run_id = run_id
        self.phase = phase
        self.callback = callback
        self.signals = _WorkerSignals()

    def run(self):
        try:
            result = self.callback()
        except Exception as error:
            self.signals.completed.emit(self.run_id, self.phase, None, error)
        else:
            self.signals.completed.emit(self.run_id, self.phase, result, None)


class ExecutionPool(QObject):
    """Run multiple captured scripts concurrently and stop one by run ID.

    Each run has its own PylizLib runner and operation; runners share a bounded
    Qt thread pool. An error or stop in one run does not stop another. Signals
    identify both the run and its node; displayed names are never used as keys.
    """

    worker_finished = Signal(str, str, object, object)
    node_status = Signal(str, str, object)
    finished = Signal(str, object)

    def __init__(self, *, max_threads: int = 4, parent: QObject | None = None):
        super().__init__(parent)
        if max_threads < 1:
            raise ValueError("The pool needs at least one worker")
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(max_threads)
        self._active = {}
        self._workers = {}

    def submit(self, run_id, phase, callback):
        worker = _Worker(run_id, phase, callback)
        worker.signals.completed.connect(self._worker_finished, Qt.ConnectionType.QueuedConnection)
        self._workers[(run_id, phase)] = worker
        self.pool.start(worker)

    def _worker_finished(self, run_id, phase, result, error):
        self._workers.pop((run_id, phase), None)
        self.worker_finished.emit(run_id, phase, result, error)

    def start(
        self, prepared: PreparedExecution, handler: Callable, *, initially_cancelled: bool = False
    ) -> str:
        """Queue one operation; return its stable execution ID."""
        run_id = prepared.execution.id
        if run_id in self._active:
            raise ValueError("Execution is already active")
        operation = build_operation(prepared, handler)
        if initially_cancelled:
            operation.stop()
        runner = OperationRunner(max_threads=self.pool.maxThreadCount(), abort_all_on_error=False)
        runner.setParent(self)
        runner.thread_pool = self.pool
        operation.signals.task_update_status.connect(
            lambda node_id, status: self.node_status.emit(run_id, node_id, status)
        )
        runner.runner_finish.connect(lambda statistics: self._complete(run_id))
        self._active[run_id] = (prepared, operation, runner)
        try:
            runner.add(operation)
            runner.start()
        except Exception:
            self._active.pop(run_id, None)
            runner.setParent(None)
            raise
        return run_id

    def stop(self, run_id: str) -> bool:
        """Request cancellation only for the selected run, including if queued."""
        item = self._active.get(run_id)
        if item is None:
            return False
        item[1].stop()
        return True

    def _complete(self, run_id: str) -> None:
        prepared, operation, runner = self._active.pop(run_id)
        result = summarize_operation(prepared, operation)
        self.finished.emit(run_id, result)
        runner.deleteLater()

    def active_ids(self) -> tuple[str, ...]:
        """Return the IDs of queued and running executions."""
        return tuple(self._active)
