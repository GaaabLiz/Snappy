"""Run catalogue archive transfers and report their outcomes."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from loguru import logger

from snappy.core.history import ActionCategory, ActionType
from snappy.core.snap import Snapshot, SnapshotCatalogue


@dataclass(frozen=True)
class ArchiveTransfers:
    log_action: Callable[[ActionCategory, ActionType, str], None]

    def import_archive(self, catalogue: SnapshotCatalogue, archive: Path, *, single_snapshot: bool):
        """Import the selected ZIP and return the catalogue report for bulk imports."""
        report = None
        if single_snapshot:
            catalogue.import_snapshot(archive)
            count = 1
        else:
            report = catalogue.import_catalogue_with_report(archive)
            count = len(report.imported)
        if count:
            self.log_action(
                ActionCategory.CATALOGUE,
                ActionType.CATALOGUE_SNAPSHOTS_IMPORTED,
                f"{archive.name} ({count})",
            )
        return report

    def export_catalogue(self, catalogue: SnapshotCatalogue, destination: Path) -> Path | None:
        archive = catalogue.export_catalogue(destination.parent, destination.name)
        if archive is not None:
            self.log_action(ActionCategory.CATALOGUE, ActionType.CATALOGUE_EXPORTED, str(archive))
        return archive

    def export_snapshot_content(
        self,
        snap: Snapshot,
        directory: str,
        export_method: Callable[[str, Path], object],
        *,
        action_type: ActionType,
        log_prefix: str,
    ) -> None:
        """Write the selected export and record the directory chosen in the dialog."""
        export_method(snap.id, Path(directory))
        logger.info(f"{log_prefix} of {snap.name} to {directory} completed.")
        self.log_action(ActionCategory.CATALOGUE, action_type, f"{snap.name} -> {directory}")
