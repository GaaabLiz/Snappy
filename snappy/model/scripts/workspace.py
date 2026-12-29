"""Assemble the local script workspace and its single catalogue event bridge."""

from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from snappy.application.app import AppSettings, app_settings
from snappy.core.scripts.definitions.store import (
    ActionCatalogueOption,
    ActionSnapshotOption,
    DefinitionStore,
    LocalEnvironment,
)
from snappy.core.scripts.history.store import ExecutionHistory
from snappy.model.scripts.delivery import EventDelivery
from snappy.model.scripts.events import CatalogueEventBridge, catalogue_identity
from snappy.model.scripts.execution import ExecutionService
from snappy.model.scripts.maintenance import ExecutionMaintenance


class ScriptModel(QObject):
    """Own script state and block event admission until initial recovery succeeds."""

    ready = Signal()
    warning = Signal(str)

    def __init__(self, data_root: Path, catalogue, *, shells=(), snapshots=(), parent=None):
        super().__init__(parent)
        self.catalogue = catalogue
        self._ready = False
        self._maintenance_pending = False
        self._unresolved_recovery = ()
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
        self.delivery = EventDelivery(self.store, self.service, parent=self)
        self.delivery.pause()
        self.bridge = CatalogueEventBridge(self.delivery, parent=self)
        self.maintenance = ExecutionMaintenance(self.history, self.store.execution_dir, parent=self)
        self.maintenance.completed.connect(self._maintenance_complete)
        self.maintenance.failed.connect(self._maintenance_failed)
        AppSettings.script_execution_retention_days.valueChanged.connect(self._request_maintenance)
        AppSettings.script_log_retention_days.valueChanged.connect(self._request_maintenance)
        self._maintenance_timer = QTimer(self)
        self._maintenance_timer.setInterval(60 * 60 * 1000)
        self._maintenance_timer.timeout.connect(self.start_maintenance)
        self._maintenance_timer.start()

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
            self.ready.emit()
            self.delivery.resume()

        if self._unresolved_recovery and self._unresolved_recovery != previously_unresolved:
            self.warning.emit("Some interrupted script executions require recovery.")
        self._continue_maintenance()

    def _continue_maintenance(self):
        if self._maintenance_pending:
            self._maintenance_pending = False
            self.start_maintenance()

    def _maintenance_failed(self, error):
        if not self._ready:
            self.delivery.disable(str(error))
        self.warning.emit(error)
        self._continue_maintenance()

    def _request_maintenance(self, *_):
        self.start_maintenance()

    def start_maintenance(self):
        """Recover interrupted work and clean expired managed data in a worker."""
        if self.maintenance.running:
            self._maintenance_pending = True
            return
        self.maintenance.start(
            recovery_safe=lambda *_: True,
            retention_days=app_settings.get(AppSettings.script_execution_retention_days),
            log_retention_days=app_settings.get(AppSettings.script_log_retention_days),
            protected=self._protected_paths(),
        )

    def has_active_work(self):
        return self.delivery.pending_count() > 0 or self.maintenance.running
