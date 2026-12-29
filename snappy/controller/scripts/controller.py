"""Coordinate the script workspace with dashboard and execution events."""

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QWidget

from snappy.application.app import AppSettings, app_settings
from snappy.controller.scripts.workspace import ScriptWorkspaceController
from snappy.model.scripts.workspace import ScriptModel
from snappy.view.scripts.notifications import show_execution_result


class ScriptController(QObject):
    """Connect all listeners before scheduling the first recovery pass."""

    def __init__(self, data_root, catalogue, *, shells=(), snapshots=(), parent=None):
        super().__init__(parent)
        self.model = ScriptModel(
            data_root, catalogue, shells=shells, snapshots=snapshots, parent=self
        )
        self._history_errors: dict[str, str] = {}
        self._notification_parent = parent if isinstance(parent, QWidget) else None
        self.workspace = ScriptWorkspaceController(
            self.model.store, self.model.history, self.model.service, parent=self
        )
        self.workspace.view.setEnabled(False)
        self.model.ready.connect(self._ready)
        self.model.warning.connect(self.workspace.show_error)
        self.model.delivery.accepted.connect(lambda *_: self.workspace.refresh())
        self.model.delivery.failed.connect(lambda _, __, error: self.workspace.show_error(error))
        self.model.bridge.warning.connect(self.workspace.show_error)
        self.model.service.history_error.connect(self._remember_history_error)
        self.model.service.finished.connect(self._notify_result)
        self.model.start_maintenance()

    def _ready(self):
        self.workspace.view.setEnabled(True)
        self.workspace.refresh()

    def has_active_work(self):
        return self.workspace.has_active_work() or self.model.has_active_work()

    def _remember_history_error(self, run_id, error):
        # ExecutionService emits this before finished on the same thread.
        self._history_errors[run_id] = error

    def _notify_result(self, run_id, execution):
        history_error = self._history_errors.pop(run_id, None)
        show_execution_result(
            self._notification_parent,
            execution,
            history_error,
            notify_automatic_success=app_settings.get(AppSettings.script_notify_automatic_success),
            show_error=self.workspace.show_error,
        )
