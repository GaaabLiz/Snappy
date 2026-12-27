"""Create script backups under the shared catalogue access protocol."""

import platform
from dataclasses import dataclass
from pathlib import Path

from pylizlib.core.os.snap import BackupType, SnapshotManager

from snappy.domain import script_definitions as d
from snappy.model.script_management.catalogue_access import run_catalogue_action
from snappy.model.script_management.recovery_sources import exclude_script_recovery


@dataclass(frozen=True)
class ScriptBackupResult:
    """The archive published for one completed script backup action."""

    archive: Path
    snapshot_id: str


class CatalogueBackupHandler:
    """Back up the current stored snapshot without emitting a manual-backup event.

    The caller resolves the catalogue ID to the local catalogue instance. For
    event snapshots, ``verify_event_snapshot`` must verify a stable incarnation
    identity captured with the event: it must return True only for the same
    snapshot incarnation. Missing or inconclusive verification fails closed.
    """

    def __init__(
        self,
        resolve_catalogue,
        context,
        *,
        verify_event_snapshot=None,
        on_update=None,
        retained_tree_locks: Path | None = None,
    ):
        self.resolve_catalogue = resolve_catalogue
        self.context = context
        self.verify_event_snapshot = verify_event_snapshot
        self.on_update = on_update
        self.retained_tree_locks = retained_tree_locks

    def __call__(self, action: d.CreateBackup, task, *, snapshot_value=None) -> ScriptBackupResult:
        event_context = self.context
        event_verifier = self.verify_event_snapshot
        if snapshot_value is not None:
            catalogue_id = snapshot_value.catalogue_id
            snapshot_id = snapshot_value.snapshot.id
        elif action.source is d.TargetSource.EVENT:
            if event_context is None or event_context.snapshot is None:
                raise ValueError("The event has no snapshot to back up")
            if event_verifier is None:
                raise ValueError("Event snapshot identity cannot be verified")
            catalogue_id = event_context.catalogue_id
            snapshot_id = event_context.snapshot.id
        elif action.source is d.TargetSource.CONFIGURED:
            catalogue_id, snapshot_id = action.catalogue_id, action.snapshot_id
        else:
            raise ValueError("Invalid backup source")
        if not catalogue_id or not snapshot_id:
            raise ValueError("A catalogue and snapshot are required")
        catalogue = self.resolve_catalogue(catalogue_id)
        if catalogue is None:
            raise ValueError("The selected catalogue is unavailable")
        expected_backup_path = catalogue.settings.backup_path
        if expected_backup_path is None:
            raise ValueError("The backup directory is not configured")
        backup_type = {
            d.BackupType.SNAPSHOT: BackupType.SNAPSHOT_DIRECTORY,
            d.BackupType.LOCAL_FOLDERS: BackupType.ASSOCIATED_DIRECTORIES,
        }.get(action.backup_type)
        if backup_type is None:
            raise ValueError("Invalid backup type")

        def create():
            if self.resolve_catalogue(catalogue_id) is not catalogue:
                raise ValueError("The selected catalogue changed while waiting")
            if catalogue.settings.backup_path != expected_backup_path:
                raise ValueError("The backup directory changed while waiting")
            snapshot = catalogue.get_by_id(snapshot_id)
            if snapshot is None:
                raise ValueError("The snapshot is no longer available")
            if snapshot_value is not None:
                if (
                    catalogue.snapshot_identity(snapshot_id)
                    != snapshot_value.snapshot.incarnation_id
                ):
                    raise ValueError("The selected snapshot has changed or is unavailable")
            elif action.source is d.TargetSource.EVENT:
                if event_context is None or event_verifier is None:
                    raise ValueError("Event snapshot identity cannot be verified")
                if event_verifier(catalogue, snapshot, event_context) is not True:
                    raise ValueError("Event snapshot identity changed or is unavailable")
            roots = []
            if backup_type is BackupType.ASSOCIATED_DIRECTORIES:
                if catalogue.settings.client_state_directory is not None:
                    mapping = catalogue.get_client_paths(snapshot.id)
                    try:
                        roots = [mapping[folder.folder_id] for folder in snapshot.directories]
                    except KeyError as error:
                        raise ValueError("A local folder mapping is missing") from error
                elif (
                    catalogue.remote_identity is not None
                    or snapshot.os_created != platform.system()
                ):
                    raise ValueError("Local folder mappings are unavailable for this client")
                else:
                    roots = [Path(folder.original_path) for folder in snapshot.directories]
            with exclude_script_recovery(
                roots,
                self.retained_tree_locks,
                catalogue.settings.local_source_excluded_directory_prefixes,
            ):
                archive = SnapshotManager(
                    snapshot, catalogue.path_catalogue, catalogue.settings
                ).create_backup(expected_backup_path, "script", backup_type)
            return ScriptBackupResult(Path(archive), snapshot.id)

        return run_catalogue_action(
            catalogue, create, is_cancelled=lambda: task.is_cancelled, on_update=self.on_update
        )
