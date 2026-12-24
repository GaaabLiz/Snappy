"""Move successful catalogue events to the script execution service safely."""

from threading import Lock

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal

from snappy.model.script_management.event_dispatch import select_event_runs
from snappy.model.script_management.validation import validate_event_context


class _SelectionSignals(QObject):
    completed = Signal(object, object)


class _AdmissionSignals(QObject):
    start_requested = Signal(object)
    completed = Signal(object)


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


class _Admission(QRunnable):
    def __init__(self, store, runs):
        super().__init__()
        self.store = store
        self.runs = runs
        self.signals = _AdmissionSignals()

    def run(self):
        failures = []
        for prepared in self.runs:
            run = prepared.execution
            try:
                # Keep the definition lock until the owning Qt thread registers
                # the run. A concurrent disable therefore linearizes before or
                # after admission, while lock waiting stays off the UI thread.
                with self.store.automatic_start_allowed(run.script) as allowed:
                    if allowed:
                        self.signals.start_requested.emit(prepared)
            except Exception as error:
                failures.append((run.script.id, run.trigger_id, error))
        self.signals.completed.emit(failures)


class EventDelivery(QObject):
    """Prepare and admit matching runs without blocking the owning Qt thread.

    ``publish`` may be called by the worker that completed the source operation,
    after it released catalogue access. The dispatcher is not connected to the
    existing application event bridge: activating it is an explicit phase 7
    integration step. Selection and definition-lock waits happen in workers;
    the Qt thread only registers an admitted run while the worker holds the
    definition lock. ``failed`` reports selection or individual start errors
    independently of the already successful source operation.
    """

    accepted = Signal(str, str, str)
    pending_changed = Signal(int)
    failed = Signal(str, str, str)
    _requested = Signal(object)

    def __init__(self, store, execution_service, *, parent=None):
        super().__init__(parent)
        self.store = store
        self.execution_service = execution_service
        self.pool = QThreadPool(self)
        self._jobs = set()
        self._pending_lock = Lock()
        self._pending = 0
        self._paused = False
        self._queued = []
        self._disabled_reason = None
        self._requested.connect(self._select, Qt.ConnectionType.QueuedConnection)

    def publish(self, context):
        """Queue one validated event without accessing the catalogue or UI."""
        validate_event_context(context)
        if self._disabled_reason is not None:
            raise ValueError(self._disabled_reason)
        with self._pending_lock:
            self._pending += 1
            count = self._pending
        self.pending_changed.emit(count)
        try:
            self._requested.emit(context)
        except Exception:
            self._finish_request()
            raise

    def pause(self):
        """Keep received events queued until startup recovery is complete."""
        self._paused = True

    def resume(self):
        """Re-enable delivery and schedule events still waiting for startup."""
        self._disabled_reason = None
        self._paused = False
        queued, self._queued = self._queued, []
        for context in queued:
            self._select(context)

    def disable(self, reason):
        """Reject queued and future events after an unrecoverable startup error."""
        self._disabled_reason = reason
        queued, self._queued = self._queued, []
        for _ in queued:
            self.failed.emit("", "", reason)
            self._finish_request()

    def _select(self, context):
        if self._disabled_reason is not None:
            self.failed.emit("", "", self._disabled_reason)
            self._finish_request()
            return
        if self._paused:
            self._queued.append(context)
            return
        job = _Selection(self.store, context)
        self._jobs.add(job)
        job.signals.completed.connect(
            lambda batch, error: self._selected(job, batch, error),
            Qt.ConnectionType.QueuedConnection,
        )
        try:
            self.pool.start(job)
        except Exception as error:
            self._jobs.discard(job)
            self.failed.emit("", "", str(error))
            self._finish_request()

    def pending_count(self):
        """Count events queued for selection or waiting to start their runs."""
        with self._pending_lock:
            return self._pending

    def _finish_request(self):
        with self._pending_lock:
            self._pending -= 1
            count = self._pending
        self.pending_changed.emit(count)

    def _selected(self, job, batch, error):
        self._jobs.discard(job)
        if error is not None:
            self.failed.emit("", "", str(error))
            self._finish_request()
            return
        try:
            self._publish_selected(batch)
        except Exception as failure:
            self.failed.emit("", "", str(failure))
            self._finish_request()

    def _publish_selected(self, batch):
        for failure in batch.failures:
            self.failed.emit(failure.script_id, failure.trigger_id, failure.reason)
        if not batch.runs:
            self._finish_request()
            return

        job = _Admission(self.store, batch.runs)
        self._jobs.add(job)
        job.signals.start_requested.connect(
            self._start_admitted, Qt.ConnectionType.BlockingQueuedConnection
        )
        job.signals.completed.connect(
            lambda failures: self._admission_finished(job, failures),
            Qt.ConnectionType.QueuedConnection,
        )
        try:
            self.pool.start(job)
        except Exception as error:
            self._jobs.discard(job)
            for prepared in batch.runs:
                run = prepared.execution
                self.failed.emit(run.script.id, run.trigger_id, str(error))
            self._finish_request()

    def _start_admitted(self, prepared):
        run = prepared.execution
        if self._disabled_reason is not None:
            self.failed.emit(run.script.id, run.trigger_id, self._disabled_reason)
            return
        try:
            self.execution_service.start(prepared)
        except Exception as error:
            self.failed.emit(run.script.id, run.trigger_id, str(error))
        else:
            self.accepted.emit(run.id, run.script.id, run.trigger_id)

    def _admission_finished(self, job, failures):
        self._jobs.discard(job)
        for script_id, trigger_id, error in failures:
            self.failed.emit(script_id, trigger_id, str(error))
        self._finish_request()
