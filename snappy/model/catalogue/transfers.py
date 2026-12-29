"""Run catalogue archive transfers and report their outcomes."""

from pathlib import Path

from snappy.application.i18n import tr
from snappy.core.catalogue.transfers import ArchiveTransfers
from snappy.core.snap import SnapshotCatalogue
from snappy.model.history import log_action

_service = ArchiveTransfers(lambda category, action, details: log_action(category, action, details))
export_snapshot_content = _service.export_snapshot_content


def import_archive(
    catalogue: SnapshotCatalogue, archive: Path, *, single_snapshot: bool
) -> tuple[str, str]:
    """Import the selected ZIP and return the title and body for the result message."""
    title = tr("Import complete")
    message = tr("Imported snapshots are available in the catalogue.")
    report = _service.import_archive(catalogue, archive, single_snapshot=single_snapshot)
    if report is not None:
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
    return title, message


def export_catalogue(catalogue: SnapshotCatalogue, destination: Path) -> tuple[str, str]:
    archive = _service.export_catalogue(catalogue, destination)
    if archive is None:
        return tr("Export catalogue"), tr("There are no snapshots to export.")
    return tr("Export complete"), tr("Catalogue exported to {path}.", path=str(archive))
