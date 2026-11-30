"""Manage the active catalogue worker and dashboard refresh scheduling."""

from pylizlib.qt.handler.operation_core import Operation
from pylizlib.qt.handler.operation_domain import OperationInfo
from pylizlib.qt.handler.operation_runner import OperationRunner

from snappy.model.operation import CatalogueTask


class CatalogueOperationCoordinator:
    """Track the shared busy flag and the task that can cancel a catalogue wait."""

    def __init__(self) -> None:
        self.active = False
        self._active_task: CatalogueTask | None = None

    def start_refresh(
        self, runner: OperationRunner, task: CatalogueTask, info: OperationInfo
    ) -> None:
        """Prepare the catalogue task and schedule it on the reusable refresh runner."""
        self.active = True
        try:
            task.prepare()
            self.set_task(task)
            runner.clear()
            runner.add(Operation([task], info))
            runner.start()
        except Exception:
            self.release()
            raise

    def set_task(self, task: CatalogueTask | None) -> None:
        """Set the target for cancellation requests while the operation is active."""
        self._active_task = task

    def cancel_wait(self) -> None:
        """Ask the active task to cancel its wait at the next safe point."""
        if self._active_task is not None:
            self._active_task.request_cancellation()

    def release(self) -> None:
        """Clear the worker and allow the dashboard to start another operation."""
        self.set_task(None)
        self.active = False
