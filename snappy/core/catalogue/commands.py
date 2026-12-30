"""Run snapshot catalogue changes and record their published results."""

from __future__ import annotations

from collections.abc import Callable, Collection
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, TypedDict

from loguru import logger
from pylizlib.core.data.gen import gen_random_string

from snappy.core.catalogue.domain import SnapshotInput
from snappy.core.history import ActionCategory, ActionType
from snappy.core.snap import (
    BackupType,
    Snapshot,
    SnapshotCatalogue,
    SnapshotInstallationPlan,
    SnapshotManager,
    SnapshotOperationResult,
)
from snappy.core.snap.storage.coordination import catalogue_access

if TYPE_CHECKING:
    from snappy.core.snap.operations.sync import SnapshotSyncPlan


class _SnapshotFieldChanges(TypedDict, total=False):
    """Optional field updates collected from the form."""

    name: str
    desc: str
    data_remove: tuple[str, ...]


@dataclass(frozen=True)
class CatalogueCommands:
    tr: Callable[..., str]
    log_action: Callable[[ActionCategory, ActionType, str], None]
    get_system_username: Callable[[], str]
    exclude_script_recovery: Callable[..., AbstractContextManager]
    retained_tree_exclusion_entries: Callable[[Path], tuple[tuple[Path, int, int], ...]]
    install_confirmed_snapshot: Callable[..., SnapshotOperationResult]
    delete_associated_folders: Callable[..., Path | None]

    def _log_automatic_backup(
        self, snap: Snapshot, backup_path: Path | None, operation: str
    ) -> None:
        """Record the automatic backup when the library returns its published path."""
        if backup_path is not None:
            self.log_action(
                ActionCategory.BACKUPS,
                ActionType.BACKUP_CREATED,
                f"snapshot={snap.name}; before={operation}; archive={backup_path.name}",
            )

    def create_snapshot(
        self,
        catalogue: SnapshotCatalogue,
        form: SnapshotInput,
        *,
        retained_tree_locks: Path | None = None,
        action_type: ActionType = ActionType.CATALOGUE_SNAPSHOT_CREATED,
    ) -> Snapshot:
        """Capture the selected folders and record the name of the saved snapshot."""
        with self.exclude_script_recovery(form.directories, retained_tree_locks):
            snapshot = catalogue.create_snapshot(
                snap_id=form.id,
                name=form.name,
                desc=form.desc,
                author=self.get_system_username(),
                tags=form.tags,
                directory_paths=form.directories,
                data=form.custom_data,
            )
        self.log_action(ActionCategory.CATALOGUE, action_type, snapshot.name)
        return snapshot

    def edit_snapshot(
        self,
        catalogue: SnapshotCatalogue,
        original: Snapshot,
        form: SnapshotInput,
        *,
        retained_tree_locks: Path | None = None,
    ) -> None:
        """Send only edited values and let the catalogue verify the original snapshot."""
        fields: _SnapshotFieldChanges = {}
        if form.name != original.name:
            fields["name"] = form.name
        if form.desc != original.desc:
            fields["desc"] = form.desc
        tags = form.tags if set(form.tags) != set(original.tags) else None
        custom = {
            key: value
            for key, value in form.custom_data.items()
            if value != original.data.get(key, "")
        }
        directories = form.directories if form.directories_changed else None
        if custom_removals := form.custom_data_remove:
            fields["data_remove"] = custom_removals
        folder_ids = form.folder_ids
        if (
            directories is not None
            and folder_ids is None
            and (catalogue.settings.client_state_directory is not None)
        ):
            mapped = {path: key for key, path in catalogue.get_client_paths(original.id).items()}
            folder_ids = tuple(mapped.get(Path(path)) for path in directories)
        captures = directories or ()
        if folder_ids is not None and directories is not None:
            captures = [
                path for path, key in zip(directories, folder_ids, strict=True) if key is None
            ]
        with self.exclude_script_recovery(captures, retained_tree_locks):
            result = catalogue.update_snapshot_with_result(
                original.id,
                **fields,
                tags=tags,
                directory_paths=directories,
                **({"folder_ids": folder_ids} if folder_ids is not None else {}),
                data_updates=custom or None,
                expected_snapshot=original,
            )
        self._log_automatic_backup(original, result.backup_path, "edit")
        self.log_action(
            ActionCategory.CATALOGUE, ActionType.CATALOGUE_SNAPSHOT_UPDATED, result.snapshot.name
        )

    def delete_snapshot(self, catalogue: SnapshotCatalogue, snap: Snapshot) -> None:
        """Delete the confirmed snapshot and record its automatic backup, if created."""
        result = catalogue.delete_with_result(snap, require_unchanged=True)
        logger.info(f"Configuration deletion {snap.name} completed.")
        self._log_automatic_backup(snap, result.backup_path, "delete")
        self.log_action(ActionCategory.CATALOGUE, ActionType.CATALOGUE_SNAPSHOT_DELETED, snap.name)

    def create_manual_backup(
        self,
        catalogue: SnapshotCatalogue,
        selected_snapshot: Snapshot,
        backup_type: BackupType,
        *,
        expected_backup_path: Path,
        retained_tree_locks: Path | None = None,
    ) -> Path:
        """Create a manual backup of the latest stored version of a selected snapshot."""
        if backup_type not in (BackupType.ASSOCIATED_DIRECTORIES, BackupType.SNAPSHOT_DIRECTORY):
            raise ValueError(f"Unsupported backup type: {backup_type}")

        with catalogue_access(
            catalogue.path_catalogue,
            verify_root=(
                catalogue.remote_identity.verify if catalogue.remote_identity is not None else None
            ),
        ):
            backup_path = catalogue.settings.backup_path
            if backup_path is None:
                raise ValueError(self.tr("The backup folder is not configured."))
            if backup_path != expected_backup_path:
                raise ValueError(self.tr("The backup folder changed. Review the backup again."))
            snapshot = catalogue.get_by_id(selected_snapshot.id)
            if snapshot is None:
                raise ValueError(self.tr("This snapshot is no longer in the catalogue."))
            if snapshot != selected_snapshot:
                raise ValueError(
                    self.tr("The snapshot changed. Reload it and review the backup again.")
                )
            if backup_type == BackupType.ASSOCIATED_DIRECTORIES:
                if catalogue.settings.client_state_directory is not None:
                    client_paths = catalogue.get_client_paths(snapshot.id)
                    roots = [client_paths[folder.folder_id] for folder in snapshot.directories]
                else:
                    roots = [Path(folder.original_path) for folder in snapshot.directories]
            else:
                roots = []
            with self.exclude_script_recovery(
                roots,
                retained_tree_locks,
                catalogue.settings.local_source_excluded_directory_prefixes,
            ):
                archive = SnapshotManager(
                    snapshot, catalogue.path_catalogue, catalogue.settings
                ).create_backup(backup_path, "manual", backup_type)

        logger.info(
            "Manual snapshot backup created snapshot={} type={} archive={}",
            snapshot.name,
            backup_type.name,
            archive.name,
        )
        self.log_action(
            ActionCategory.BACKUPS,
            ActionType.BACKUP_CREATED_MANUALLY,
            f"snapshot={snapshot.name}; type={backup_type.name}; archive={archive.name}",
        )
        return archive

    def local_duplicate_input(
        self,
        catalogue: SnapshotCatalogue,
        snap: Snapshot,
        *,
        local_paths: dict[str, Path] | None = None,
    ) -> SnapshotInput:
        """Prepare a fresh snapshot from the original metadata and live source paths."""
        snap_id = gen_random_string(catalogue.settings.snap_id_length)
        while snap_id == snap.id:
            snap_id = gen_random_string(catalogue.settings.snap_id_length)
        return SnapshotInput(
            id=snap_id,
            name=self.tr("{name} Copy", name=snap.name),
            desc=snap.desc,
            tags=list(snap.tags),
            custom_data=dict(snap.data),
            directories=[
                str(local_paths[association.folder_id])
                if local_paths is not None
                else association.original_path
                for association in snap.directories
            ],
            directories_changed=True,
        )

    def duplicate_snapshot(
        self,
        catalogue: SnapshotCatalogue,
        snap: Snapshot,
        *,
        local_form: SnapshotInput | None = None,
        retained_tree_locks: Path | None = None,
    ) -> Snapshot | None:
        """Duplicate the selected catalogue entry and record the source name."""
        if local_form is not None:
            return self.create_snapshot(
                catalogue,
                local_form,
                retained_tree_locks=retained_tree_locks,
                action_type=ActionType.CATALOGUE_SNAPSHOT_DUPLICATED,
            )
        catalogue.duplicate_by_id(snap.id)
        logger.info(f"Configuration duplication {snap.name} completed.")
        self.log_action(
            ActionCategory.CATALOGUE, ActionType.CATALOGUE_SNAPSHOT_DUPLICATED, snap.name
        )
        return None

    def install_snapshot(
        self, catalogue: SnapshotCatalogue, snap: Snapshot, confirmed: SnapshotInstallationPlan
    ) -> None:
        """Install using the plan the user confirmed."""
        result = self.install_confirmed_snapshot(catalogue, confirmed)
        logger.info(f"Configuration installation {snap.name} completed.")
        self._log_automatic_backup(snap, result.backup_path, "install")
        self.log_action(
            ActionCategory.CATALOGUE, ActionType.CATALOGUE_SNAPSHOT_INSTALLED, snap.name
        )

    def remove_installed_folders(
        self,
        catalogue: SnapshotCatalogue,
        snap: Snapshot,
        *,
        expected_catalogue_path: Path,
        expected_paths: Collection[Path],
    ) -> None:
        """Remove the confirmed local paths and record a deletion when a backup is returned."""
        backup = self.delete_associated_folders(
            catalogue,
            snap.id,
            expected_catalogue_path=expected_catalogue_path,
            expected_paths=expected_paths,
        )
        logger.info(f"Installed folders deletion for {snap.name} completed.")
        if backup is not None:
            self._log_automatic_backup(snap, backup, "remove installed folders")
        self.log_action(
            ActionCategory.CATALOGUE, ActionType.CATALOGUE_INSTALLED_FOLDERS_DELETED, snap.name
        )

    def sync_snapshot(
        self,
        catalogue: SnapshotCatalogue,
        snap: Snapshot,
        plan: SnapshotSyncPlan,
        *,
        backup_before_update: bool = False,
        retained_tree_locks: Path | None = None,
    ) -> None:
        """Recapture local folders while omitting verified Snappy retained copies."""
        retained_entries = (
            self.retained_tree_exclusion_entries(retained_tree_locks)
            if retained_tree_locks is not None
            else ()
        )
        result = catalogue.sync_with_result(
            snap.id,
            expected_plan=plan,
            backup_before_update=backup_before_update,
            additional_excluded_source_entries=retained_entries,
        )
        logger.info(f"Associated folders update for {snap.name} completed.")
        self._log_automatic_backup(snap, result.backup_path, "update with local")
        self._log_automatic_backup(
            snap, getattr(result, "local_backup_path", None), "update with local (local folders)"
        )
        self.log_action(
            ActionCategory.CATALOGUE, ActionType.CATALOGUE_ASSOCIATED_FOLDERS_UPDATED, snap.name
        )
