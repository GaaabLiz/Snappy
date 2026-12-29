"""Confirm and act on the local folders associated with a selected snapshot."""

from collections.abc import Callable, Collection
from dataclasses import dataclass
from pathlib import Path

from snappy.core.snap import (
    SnapshotCatalogue,
    SnapshotInstallationPlan,
    SnapshotOperationResult,
    SourceChangedError,
)
from snappy.core.snap.callbacks import MessageCallback, SnapshotPercentCallback


@dataclass(frozen=True)
class FolderAssociations:
    tr: Callable[..., str]
    clear_destination: Callable[[], bool]
    verify_backup: Callable[[], bool]

    def get_installation_plan(
        self, catalogue: SnapshotCatalogue, snapshot_id: str
    ) -> SnapshotInstallationPlan:
        """Read the destinations using the installation mode selected in Snappy."""
        return catalogue.get_installation_plan(
            snapshot_id,
            clear_destination=self.clear_destination(),
        )

    def install_confirmed_snapshot(
        self,
        catalogue: SnapshotCatalogue,
        confirmed: SnapshotInstallationPlan,
        *,
        progress_callback: SnapshotPercentCallback | None = None,
        message_callback: MessageCallback | None = None,
    ) -> SnapshotOperationResult:
        """Install using the destinations shown by the confirmation."""
        return catalogue.install_with_result(
            confirmed.snapshot_id,
            clear_destination=self.clear_destination(),
            expected_plan=confirmed,
            progress_callback=progress_callback,
            message_callback=message_callback,
        )

    def get_associated_folders_to_delete(
        self, catalogue: SnapshotCatalogue, snapshot_id: str
    ) -> list[Path] | None:
        """List the exact local directories to show in the removal confirmation.

        Shared catalogues use the current profile's installation registry. Local
        catalogues retain the legacy association-based removal behavior.
        """
        if catalogue.settings.client_state_directory is not None:
            return catalogue.get_removable_paths(snapshot_id)
        return catalogue.get_associated_paths_for_removal(snapshot_id)

    def delete_associated_folders(
        self,
        catalogue: SnapshotCatalogue,
        snapshot_id: str,
        *,
        expected_catalogue_path: Path,
        expected_paths: Collection[Path],
        message_callback: MessageCallback | None = None,
    ) -> Path | None:
        """Recheck the confirmed paths, back them up and remove their live contents."""
        verify_backup = self.verify_backup()
        if catalogue.settings.client_state_directory is not None:
            if catalogue.path_catalogue != expected_catalogue_path:
                raise ValueError(
                    self.tr("The catalogue changed. Review the folder list and try again.")
                )
            try:
                return catalogue.remove_installed_copies_with_result(
                    snapshot_id,
                    expected_paths=expected_paths,
                    verify_backup=verify_backup,
                ).backup_path
            except SourceChangedError as error:
                raise SourceChangedError(
                    self.tr(
                        "The local folders differ from the backup. Deletion was cancelled and the "
                        "folders were left in place. {error}",
                        error=error,
                    )
                ) from error
        try:
            return catalogue.remove_associated_paths(
                snapshot_id,
                expected_catalogue_path=expected_catalogue_path,
                expected_paths=expected_paths,
                verify_backup=verify_backup,
                message_callback=message_callback,
            )
        except SourceChangedError as error:
            raise SourceChangedError(
                self.tr(
                    (
                        "The local folders differ from the backup. Deletion was cancelled and the "
                        "folders were left in place. {error}"
                    ),
                    error=error,
                )
            ) from error
