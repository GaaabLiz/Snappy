"""Run catalogue archive transfers and report their outcomes."""

from collections.abc import Callable
from pathlib import Path

from loguru import logger
from pylizlib.core.os.snap import Snapshot, SnapshotCatalogue

from snappy.application.i18n import tr
from snappy.model.history import ActionCategory, ActionType, log_action


def import_archive(
    catalogue: SnapshotCatalogue, archive: Path, *, single_snapshot: bool
) -> tuple[str, str]:
    """Import the selected ZIP and return the title and body for the result message."""
    title = tr("Import complete")
    message = tr("Imported snapshots are available in the catalogue.")
    if single_snapshot:
        catalogue.import_snapshot(archive)
        count = 1
    else:
        report = catalogue.import_catalogue_with_report(archive)
        count = len(report.imported)
        message = tr(
            "Imported: {imported}. Already present: {skipped}. Failed: {failed}.",
            imported=count,
            skipped=len(report.skipped),
            failed=len(report.failed),
        )
        if report.failed:
            title = tr("Import incomplete")
            first_entry, first_error = next(iter(report.failed.items()))
            message += "\n\n" + tr(
                "First failure in {entry}: {error}", entry=first_entry, error=first_error
            )
            if len(report.failed) > 1:
                message += "\n" + tr("See the log for the other failures.")
    if count:
        log_action(
            ActionCategory.CATALOGUE,
            ActionType.CATALOGUE_SNAPSHOTS_IMPORTED,
            f"{archive.name} ({count})",
        )
    return title, message


def export_catalogue(catalogue: SnapshotCatalogue, destination: Path) -> tuple[str, str]:
    archive = catalogue.export_catalogue(destination.parent, destination.name)
    if archive is None:
        return tr("Export catalogue"), tr("There are no snapshots to export.")
    log_action(ActionCategory.CATALOGUE, ActionType.CATALOGUE_EXPORTED, str(archive))
    return tr("Export complete"), tr("Catalogue exported to {path}.", path=str(archive))


def export_snapshot_content(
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
    log_action(ActionCategory.CATALOGUE, action_type, f"{snap.name} -> {directory}")
