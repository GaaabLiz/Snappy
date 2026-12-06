from dataclasses import dataclass
from datetime import datetime

from pylizlib.core.os.snap import BackupType
from pylizlib.core.os.snap.sorting import chronological_key
from PySide6.QtCore import QObject, Signal

from snappy.application.app import AppSettings, app_settings
from snappy.domain.data import SnappySnapshotData


@dataclass(frozen=True)
class HomeSnapshotSummary:
    """Statistics derived from snapshots already loaded by the dashboard."""

    association_count: int
    last_installation: datetime | None
    largest_file_snapshot: str | None


class HomeModel(QObject):
    """Publish dashboard refresh results to the Home view."""

    statistics_updated = Signal(object, object, str, object)
    latest_backup_updated = Signal(object, bool)

    def emit_statistics(self, snapshot_data: SnappySnapshotData):
        stats = snapshot_data.home_statistics
        catalogue_path = (
            stats.catalogue_path
            if stats is not None
            else app_settings.get(AppSettings.catalogue_path)
        )
        backup_count = snapshot_data.backup_count
        summary = None
        if stats is not None:
            if backup_count is None:
                backup_count = stats.backup_count
            snapshots = snapshot_data.snapshot_list
            installations = (snapshot.date_last_used for snapshot in snapshots)
            largest = stats.largest_file
            summary = HomeSnapshotSummary(
                association_count=sum(len(snapshot.directories) for snapshot in snapshots),
                last_installation=max(
                    (date for date in installations if date is not None),
                    key=chronological_key,
                    default=None,
                ),
                largest_file_snapshot=next(
                    (
                        snapshot.name
                        for snapshot in snapshots
                        if largest and snapshot.id == largest.snapshot_id
                    ),
                    None,
                ),
            )
        self.statistics_updated.emit(stats, backup_count, str(catalogue_path), summary)
        backups = snapshot_data.backups
        dated_backups = (
            (created_at, backup)
            for backup in backups or ()
            if not backup.is_export
            and backup.backup_type
            in (BackupType.ASSOCIATED_DIRECTORIES, BackupType.SNAPSHOT_DIRECTORY)
            and backup.snapshot_id
            and (created_at := backup.created_at) is not None
        )
        latest = max(dated_backups, key=lambda item: chronological_key(item[0]), default=None)
        self.latest_backup_updated.emit(latest[1] if latest else None, backups is not None)
