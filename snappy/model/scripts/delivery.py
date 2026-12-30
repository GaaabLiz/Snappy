"""Move successful catalogue events to the script execution service safely."""

from collections import deque
from threading import Lock

from PySide6.QtCore import QObject, Qt, QThreadPool, Signal

from snappy.core.scripts.events.delivery import admit_runs
from snappy.core.scripts.events.dispatch import select_event_runs
from snappy.core.scripts.validation import validate_event_context


class _SelectionSignals(QObject):
    completed = Signal(object, object)


class _AdmissionSignals(QObject):
    start_requested = Signal(object)
    completed = Signal(object)


class _Selection:
    def __init__(self, store, context, signals):
        self.store = store
        self.context = context
        self.signals = signals

    def run(self):
        try:
            batch = select_event_runs(self.store, self.context)
        except Exception as error:
            self.signals.completed.emit(None, error)
        else:
            self.signals.completed.emit(batch, None)


class _Admission:
    def __init__(self, store, runs, signals):
        self.store = store
        self.runs = runs
        self.signals = signals

    def run(self):
        failures = admit_runs(self.store, self.runs, self.signals.start_requested.emit)
        self.signals.completed.emit(failures)


class EventDelivery(QObject):
    """Prepare and admit matching runs without blocking the owning Qt thread.

    ``publish`` may be called by the worker that completed the source operation,
    after it released catalogue access. Selection and lock waits happen in workers;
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
        # Connect once per service. Per-job callbacks capturing their own runnable
        # keep event contexts and prepared runs alive after the pool releases them.
        self._selection = _SelectionSignals(self)
        self._selection.completed.connect(self._selected, Qt.ConnectionType.QueuedConnection)
        self._admission = _AdmissionSignals(self)
        self._admission.start_requested.connect(
            self._start_admitted, Qt.ConnectionType.BlockingQueuedConnection
        )
        self._admission.completed.connect(
            self._admission_finished, Qt.ConnectionType.QueuedConnection
        )
        self._pending_lock = Lock()
        self._pending = 0
        self._paused = False
        self._queued = deque()
        self._default_workers = self.pool.maxThreadCount()
        self._in_flight = 0
        self._disabled_reason = None
        self._requested.connect(self._select, Qt.ConnectionType.QueuedConnection)

    def set_workers(self, count: int):
        """Apply the limit to future work without cancelling active admissions."""
        self.pool.setMaxThreadCount(count or self._default_workers)
        self._drain()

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
        self._drain()

    def disable(self, reason):
        """Reject queued and future events after an unrecoverable startup error."""
        self._disabled_reason = reason
        queued, self._queued = self._queued, deque()
        for _ in queued:
            self.failed.emit("", "", reason)
            self._finish_request()

    def _select(self, context):
        if self._disabled_reason is not None:
            self.failed.emit("", "", self._disabled_reason)
            self._finish_request()
            return
        self._queued.append(context)
        self._drain()

    def _drain(self):
        # Keep excess events as contexts until a selection AND admission slot is free.
        while self._queued and not self._paused and self._in_flight < self.pool.maxThreadCount():
            context = self._queued.popleft()
            self._in_flight += 1
            try:
                self.pool.start(_Selection(self.store, context, self._selection).run)
            except Exception as error:
                self._in_flight -= 1
                self.failed.emit("", "", str(error))
                self._finish_request()

    def _complete_event(self):
        self._in_flight -= 1
        self._finish_request()
        self._drain()

    def pending_count(self):
        """Count events queued for selection or waiting to start their runs."""
        with self._pending_lock:
            return self._pending

    def _finish_request(self):
        with self._pending_lock:
            self._pending -= 1
            count = self._pending
        self.pending_changed.emit(count)

    def _selected(self, batch, error):
        if error is not None:
            self.failed.emit("", "", str(error))
            self._complete_event()
            return
        try:
            self._publish_selected(batch)
        except Exception as failure:
            self.failed.emit("", "", str(failure))
            self._complete_event()

    def _publish_selected(self, batch):
        for failure in batch.failures:
            self.failed.emit(failure.script_id, failure.trigger_id, failure.reason)
        if not batch.runs:
            self._complete_event()
            return

        try:
            self.pool.start(_Admission(self.store, batch.runs, self._admission).run)
        except Exception as error:
            for prepared in batch.runs:
                run = prepared.execution
                self.failed.emit(run.script.id, run.trigger_id, str(error))
            self._complete_event()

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

    def _admission_finished(self, failures):
        for script_id, trigger_id, error in failures:
            self.failed.emit(script_id, trigger_id, str(error))
        self._complete_event()
