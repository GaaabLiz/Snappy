"""Expose the script engine through queued Qt workers and signals."""

from pathlib import Path

from PySide6.QtCore import QObject, Signal

from snappy.core.scripts.execution.contracts import ExecutionObserver
from snappy.core.scripts.execution.engine import ExecutionEngine
from snappy.core.scripts.execution.preparation import PreparedExecution
from snappy.core.scripts.history.store import ExecutionHistory
from snappy.model.scripts.pool import ExecutionPool
from snappy.model.scripts.shell import QtCommandExecutor


class ExecutionService(QObject):
    """Run captured commands without filesystem work on the GUI thread.

    Signals identify each run and action. Initial directory/history work and
    final history publication run in workers. ``start_failed`` reports an
    initialization error; ``history_error`` reports a final recording error.
    An optional snapshot association scope receives the target and the captured
    event context, and must coordinate access for the entire file action.
    """

    output = Signal(str, str, str)
    terminal_requested = Signal(str, str, object)
    catalogue_update = Signal(str, str, object)
    input_requested = Signal(str, object)
    alert_requested = Signal(str, object, str)
    interaction_closed = Signal(str)
    phase_changed = Signal()
    stopping = Signal(str)
    finished = Signal(str, object)
    start_failed = Signal(str, str)
    history_error = Signal(str, str)

    def __init__(
        self,
        history: ExecutionHistory,
        execution_root: Path,
        *,
        protected: tuple[Path, ...] = (),
        max_threads: int = 4,
        association_scope=None,
        resolve_catalogue=None,
        current_catalogue=None,
        verify_event_snapshot=None,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self.pool = ExecutionPool(max_threads=max_threads, parent=self)
        self.engine = ExecutionEngine(
            history,
            execution_root,
            protected=protected,
            association_scope=association_scope,
            resolve_catalogue=resolve_catalogue,
            current_catalogue=current_catalogue,
            verify_event_snapshot=verify_event_snapshot,
            scheduler=self.pool,
            executor=QtCommandExecutor(),
            observer=ExecutionObserver(
                output=self.output.emit,
                terminal_requested=self.terminal_requested.emit,
                catalogue_update=self.catalogue_update.emit,
                input_requested=self.input_requested.emit,
                alert_requested=self.alert_requested.emit,
                interaction_closed=self.interaction_closed.emit,
                phase_changed=self.phase_changed.emit,
                stopping=self.stopping.emit,
                finished=self.finished.emit,
                start_failed=self.start_failed.emit,
                history_error=self.history_error.emit,
            ),
        )
        self.pool.worker_finished.connect(self.engine.worker_finished)
        self.pool.finished.connect(self.engine.segment_finished)

    @property
    def history(self):
        return self.engine.history

    @property
    def logs(self):
        return self.engine.logs

    @property
    def storage_paths(self):
        return self.engine.storage_paths

    @property
    def protected(self):
        return self.engine.protected

    @protected.setter
    def protected(self, value):
        self.engine.protected = value

    @property
    def current_catalogue(self):
        return self.engine.current_catalogue

    @current_catalogue.setter
    def current_catalogue(self, value):
        self.engine.current_catalogue = value

    @property
    def install_snapshot(self):
        return self.engine.install_snapshot

    @install_snapshot.setter
    def install_snapshot(self, value):
        self.engine.install_snapshot = value

    def start(self, prepared: PreparedExecution, *, confirmed_targets: dict | None = None) -> str:
        return self.engine.start(prepared, confirmed_targets=confirmed_targets)

    def stop(self, run_id: str) -> bool:
        return self.engine.stop(run_id)

    def active_ids(self, script_id: str | None = None) -> tuple[str, ...]:
        return self.engine.active_ids(script_id)

    def active_details(self) -> tuple[tuple[str, str, str], ...]:
        return self.engine.active_details()

    def block_script(self, script_id: str) -> bool:
        return self.engine.block_script(script_id)

    def unblock_script(self, script_id: str) -> None:
        return self.engine.unblock_script(script_id)

    def interaction_pending(self, run_id, node_id, phase):
        return self.engine.interaction_pending(run_id, node_id, phase)

    def script_name(self, run_id):
        return self.engine.script_name(run_id)

    def respond_to_input(self, run_id, node_id, value):
        return self.engine.respond_to_input(run_id, node_id, value)

    def acknowledge_alert(self, run_id, node_id):
        return self.engine.acknowledge_alert(run_id, node_id)
