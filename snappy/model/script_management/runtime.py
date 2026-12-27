"""Assemble the local script workspace and its single catalogue event bridge."""

from pathlib import Path

from pylizlib.qtfw.ui.notifications import notify
from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QWidget
from qfluentwidgets import InfoBarIcon

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.controller.script_workspace import ScriptWorkspaceController
from snappy.domain import script_definitions as d
from snappy.model.script_management.definition_store import (
    ActionCatalogueOption,
    ActionSnapshotOption,
    DefinitionStore,
    LocalEnvironment,
)
from snappy.model.script_management.event_bridge import CatalogueEventBridge, catalogue_identity
from snappy.model.script_management.event_delivery import EventDelivery
from snappy.model.script_management.execution_history import ExecutionHistory
from snappy.model.script_management.execution_maintenance import ExecutionMaintenance
from snappy.model.script_management.execution_service import ExecutionService


class ScriptRuntime(QObject):
    """Own the local store, workspace, execution service and event delivery.

    ``data_root`` must be an existing application profile directory. The caller
    supplies the currently selected catalogue and refreshes its snapshot and
    shell information when the dashboard changes. No old dispatcher is started
    by this object.
    """

    def __init__(self, data_root: Path, catalogue, *, shells=(), snapshots=(), parent=None):
        super().__init__(parent)
        self.catalogue = catalogue
        self._ready = False
        self._maintenance_pending = False
        self._unresolved_recovery = ()
        self._history_errors: dict[str, str] = {}
        self._notification_parent = parent if isinstance(parent, QWidget) else None
        self.store = DefinitionStore(data_root)
        self.update_environment(catalogue, shells=shells, snapshots=snapshots)
        self.history = ExecutionHistory(self.store.history_path)
        self.service = ExecutionService(
            self.history,
            self.store.execution_dir,
            protected=self._protected_paths(),
            resolve_catalogue=self.resolve_catalogue,
            current_catalogue=catalogue,
            parent=self,
        )
        self.workspace = ScriptWorkspaceController(
            self.store, self.history, self.service, parent=self
        )
        self.delivery = EventDelivery(self.store, self.service, parent=self)
        self.delivery.pause()
        self.workspace.view.setEnabled(False)
        self.bridge = CatalogueEventBridge(self.delivery, parent=self)
        self.delivery.accepted.connect(lambda *_: self.workspace.refresh())
        self.service.history_error.connect(self._remember_history_error)
        self.service.finished.connect(self._notify_result)
        self.delivery.failed.connect(lambda _, __, error: self.workspace._error(error))
        self.bridge.warning.connect(self.workspace._error)
        self.maintenance = ExecutionMaintenance(self.history, self.store.execution_dir, parent=self)
        self.maintenance.completed.connect(self._maintenance_complete)
        self.maintenance.failed.connect(self._maintenance_failed)
        AppSettings.script_execution_retention_days.valueChanged.connect(self._request_maintenance)
        AppSettings.script_log_retention_days.valueChanged.connect(self._request_maintenance)
        self._maintenance_timer = QTimer(self)
        self._maintenance_timer.setInterval(60 * 60 * 1000)
        self._maintenance_timer.timeout.connect(self.start_maintenance)
        self._maintenance_timer.start()
        self.start_maintenance()

    def _protected_paths(self):
        return (
            self.store.definitions_dir,
            self.store.transaction_dir,
            self.store.repositories_dir,
            self.store._lock_path,
            self.catalogue.path_catalogue,
        )

    def resolve_catalogue(self, identity: str):
        """Return only the selected catalogue when its current identity matches."""
        catalogue = self.catalogue
        return catalogue if catalogue_identity(catalogue) == identity else None

    def update_environment(self, catalogue, *, shells, snapshots):
        """Refresh the profile's available shells and currently known snapshot IDs."""
        self.catalogue = catalogue
        profiles = frozenset((item.family.value, item.executable) for item in shells)
        snapshots = tuple(snapshots)
        identity = catalogue_identity(catalogue)
        identifiers = frozenset(snapshot.id for snapshot in snapshots)
        options = tuple(
            ActionSnapshotOption(
                snapshot.id,
                snapshot.name,
                tuple(
                    (association.folder_id, str(association.original_path))
                    for association in snapshot.directories
                ),
            )
            for snapshot in snapshots
        )
        self.store.environment = LocalEnvironment(
            profiles,
            {identity: identifiers},
            (ActionCatalogueOption(identity, str(catalogue.path_catalogue), options),),
        )
        if hasattr(self, "service"):
            self.service.protected = self._protected_paths()
            self.service.current_catalogue = catalogue

    def _maintenance_complete(self, unresolved, report):
        # Maintenance already protects records and directories with unresolved recovery.
        previously_unresolved = self._unresolved_recovery
        self._unresolved_recovery = tuple(unresolved)
        if not self._ready:
            self._ready = True
            self.workspace.view.setEnabled(True)
            self.delivery.resume()
            self.workspace.refresh()
        if self._unresolved_recovery and self._unresolved_recovery != previously_unresolved:
            self.workspace._error("Some interrupted script executions require recovery.")
        self._continue_maintenance()

    def _continue_maintenance(self):
        if self._maintenance_pending:
            self._maintenance_pending = False
            self.start_maintenance()

    def _maintenance_failed(self, error):
        if not self._ready:
            self.delivery.disable(str(error))
        self.workspace._error(error)
        self._continue_maintenance()

    def _request_maintenance(self, *_):
        self.start_maintenance()

    def _remember_history_error(self, run_id, error):
        # ExecutionService emits this before finished on the same thread.
        self._history_errors[run_id] = error

    def _notify_result(self, run_id, execution):
        history_error = self._history_errors.pop(run_id, None)
        if execution.status is d.ExecutionStatus.SUCCEEDED:
            icon, title, duration = InfoBarIcon.SUCCESS, tr("Script completed"), 6000
        elif execution.status is d.ExecutionStatus.CANCELLED:
            icon, title, duration = InfoBarIcon.INFORMATION, tr("Script cancelled"), 6000
        else:
            icon, title, duration = InfoBarIcon.ERROR, tr("Script completed with errors"), -1

        if history_error is not None:
            message = f"{execution.script.name} — {title}\n{history_error}"
            title = tr("Execution history could not be saved")
            if self._notification_parent is None:
                self.workspace._error(f"{title}\n{message}")
            else:
                notify(self._notification_parent, InfoBarIcon.WARNING, title, message, duration=-1)
            return

        if self._notification_parent is None:
            return
        if (
            execution.status is d.ExecutionStatus.SUCCEEDED
            and execution.context is not None
            and not app_settings.get(AppSettings.script_notify_automatic_success)
        ):
            return
        notify(self._notification_parent, icon, title, execution.script.name, duration=duration)

    def start_maintenance(self):
        """Recover interrupted work and clean expired managed data in a worker."""
        if self.maintenance._runner is not None:
            self._maintenance_pending = True
            return
        self.maintenance.start(
            recovery_safe=lambda *_: True,
            retention_days=app_settings.get(AppSettings.script_execution_retention_days),
            log_retention_days=app_settings.get(AppSettings.script_log_retention_days),
            protected=self._protected_paths(),
        )

    def has_active_work(self):
        """Block shutdown while starts, event selection or executions remain active."""
        return (
            self.workspace.has_active_work()
            or self.delivery.pending_count() > 0
            or self.maintenance._runner is not None
        )
