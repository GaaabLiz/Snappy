"""Move successful catalogue events to the script execution service safely."""

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, Signal

from snappy.model.script_management.event_dispatch import select_event_runs
from snappy.model.script_management.validation import validate_event_context


class _SelectionSignals(QObject):
    completed = Signal(object, object)


class _Selection(QRunnable):
    def __init__(self, store, context):
        super().__init__()
        self.store = store
        self.context = context
        self.signals = _SelectionSignals()

    def run(self):
        try:
            batch = select_event_runs(self.store, self.context)
        except Exception as error:
            self.signals.completed.emit(None, error)
        else:
            self.signals.completed.emit(batch, None)


class EventDelivery(QObject):
    """Prepare matching runs in a worker and start them on the owning Qt thread.

    ``publish`` may be called by the worker that completed the source operation,
    after it released catalogue access. The dispatcher is not connected to the
    existing application event bridge: activating it is an explicit phase 7
    integration step. ``failed`` reports selection or individual start errors
    independently of the already successful source operation.
    """

    accepted = Signal(str, str, str)
    failed = Signal(str, str, str)
    _requested = Signal(object)

    def __init__(self, store, execution_service, *, parent=None):
        super().__init__(parent)
        self.store = store
        self.execution_service = execution_service
        self.pool = QThreadPool(self)
        self._jobs = set()
        self._requested.connect(self._select, Qt.ConnectionType.QueuedConnection)

    def publish(self, context):
        """Queue one validated event without accessing the catalogue or UI."""
        validate_event_context(context)
        self._requested.emit(context)

    def _select(self, context):
        job = _Selection(self.store, context)
        self._jobs.add(job)
        job.signals.completed.connect(
            lambda batch, error: self._selected(job, batch, error),
            Qt.ConnectionType.QueuedConnection,
        )
        self.pool.start(job)

    def _selected(self, job, batch, error):
        self._jobs.discard(job)
        if error is not None:
            self.failed.emit("", "", str(error))
            return
        for failure in batch.failures:
            self.failed.emit(failure.script_id, failure.trigger_id, failure.reason)
        for prepared in batch.runs:
            run = prepared.execution
            try:
                self.execution_service.start(prepared)
            except Exception as failure:
                self.failed.emit(run.script.id, run.trigger_id, str(failure))
            else:
                self.accepted.emit(run.id, run.script.id, run.trigger_id)
