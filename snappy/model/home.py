from PySide6.QtCore import QObject, Signal

from snappy.application.app import AppSettings, app_settings
from snappy.core.catalogue.statistics import HomeSnapshotSummary as HomeSnapshotSummary
from snappy.core.catalogue.statistics import summarize
from snappy.model.catalogue.data import SnappySnapshotData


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
        backup_count, summary, latest = summarize(snapshot_data)
        self.statistics_updated.emit(stats, backup_count, str(catalogue_path), summary)
        self.latest_backup_updated.emit(latest, snapshot_data.backups is not None)
