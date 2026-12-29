"""Adapt one snapshot search to a Qt background task."""

from pylizlib.qt.handler.operation_core import Task

from snappy.application.i18n import tr
from snappy.core.snap import (
    Snapshot,
    SnapshotCatalogue,
    SnapshotOperationCancelled,
    SnapshotOperationUpdate,
    SnapshotSearcher,
    SnapshotSearchParams,
    SnapshotSearchReport,
    run_snapshot_operation,
)
from snappy.model.catalogue.tasks import operation_status


class SnapSearchTask(Task):
    """A background task for searching within a single snapshot."""

    def __init__(
        self, params: SnapshotSearchParams, snapshot: Snapshot, catalogue: SnapshotCatalogue
    ):
        """Keep the requested snapshot and search parameters for the worker."""
        super().__init__(tr("Search in {name}", name=snapshot.name))
        self.params = params
        self.snapshot = snapshot
        self.searcher = SnapshotSearcher(catalogue)

    def execute(self) -> SnapshotSearchReport:
        """Run the search and forward library messages and progress to Qt."""

        def on_progress(_file_name: str, _total_files: int, _current_file: int) -> bool:
            return not self.is_cancelled

        def on_update(update: SnapshotOperationUpdate):
            message = operation_status(update)
            if update.detail:
                message = f"{message} {update.detail}"
            self.task_update_message.emit(self.name, message)
            if update.progress is not None:
                self.update_task_progress(update.progress)

        try:
            return run_snapshot_operation(
                lambda: self.searcher.search_with_report(
                    self.snapshot, self.params, on_progress=on_progress
                ),
                on_update=on_update,
                is_cancelled=lambda: self.is_cancelled,
            )
        except SnapshotOperationCancelled:
            self.cancel()
            return SnapshotSearchReport([], cancelled=True)
