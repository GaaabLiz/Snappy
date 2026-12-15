"""Assemble the local script workspace and its single catalogue event bridge."""

from pathlib import Path

from PySide6.QtCore import QObject

from snappy.application.app import AppSettings, app_settings
from snappy.controller.script_workspace import ScriptWorkspaceController
from snappy.model.script_management.definition_store import DefinitionStore, LocalEnvironment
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
        self.store = DefinitionStore(data_root)
        self.update_environment(catalogue, shells=shells, snapshots=snapshots)
        self.history = ExecutionHistory(self.store.history_path)
        self.service = ExecutionService(
            self.history,
            self.store.execution_dir,
            protected=self._protected_paths(),
            resolve_catalogue=self.resolve_catalogue,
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
        self.delivery.failed.connect(lambda _, __, error: self.workspace._error(error))
        self.bridge.warning.connect(self.workspace._error)
        self.maintenance = ExecutionMaintenance(self.history, self.store.execution_dir, parent=self)
        self.maintenance.completed.connect(self._maintenance_complete)
        self.maintenance.failed.connect(self._maintenance_failed)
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
        identifiers = frozenset(snapshot.id for snapshot in snapshots)
        self.store.environment = LocalEnvironment(
            profiles, {catalogue_identity(catalogue): identifiers}
        )
        if hasattr(self, "service"):
            self.service.protected = self._protected_paths()

    def _maintenance_complete(self, unresolved, report):
        if unresolved:
            self._maintenance_failed("Some interrupted script executions require recovery.")
            return
        self.workspace.view.setEnabled(True)
        self.delivery.resume()
        self.workspace.refresh()

    def _maintenance_failed(self, error):
        self.delivery.disable(str(error))
        self.workspace._error(error)

    def start_maintenance(self):
        """Recover interrupted work and clean expired managed data in a worker."""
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
