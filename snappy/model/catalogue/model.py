from pathlib import Path

from pylizlib.core.data.unit import get_normalized_gb_mb_str

from snappy.core.snap import (
    Snapshot,
    SnapshotBackupInfo,
    SnapshotCatalogueStatistics,
    SnapshotSortKey,
)
from snappy.core.snap.sorting import sort_snapshots
from snappy.model.catalogue.table import SnapshotTableModel


class CatalogueModel:
    """
    Manages the data and business logic for the snapshot catalogue.
    """

    def __init__(self):
        """
        Initializes the CatalogueModel and its underlying table model.
        """
        self._all_snapshots: list[Snapshot] = []
        self._filtered_snapshots: list[Snapshot] = []
        self._is_filtered = False
        self._filter_text = ""
        self._sort_key = SnapshotSortKey.NAME
        self._sort_reverse = False
        self._statistics: SnapshotCatalogueStatistics | None = None
        self.table_model = SnapshotTableModel()

    def set_snapshots(
        self,
        snapshots: list[Snapshot] | None,
        statistics: SnapshotCatalogueStatistics | None = None,
        backups: list[SnapshotBackupInfo] | None = None,
        associated_folder_availability: dict[str, tuple[int, int]] | None = None,
        installed_copy_paths: dict[str, list[Path] | None] | None = None,
        unreadable_snapshots: tuple[tuple[Path, str], ...] = (),
    ):
        """
        Sets the master list of snapshots and updates the table view.

        Args:
            snapshots (list[Snapshot] | None): The snapshots to manage, or None to clear the list.
            statistics (SnapshotCatalogueStatistics | None): Totals for the whole catalogue.
            backups (list[SnapshotBackupInfo] | None): Backup metadata for the catalogue.
            associated_folder_availability: Locally reachable folder counts keyed by snapshot ID.
            installed_copy_paths: This profile's registered destination paths keyed by snapshot ID.
            unreadable_snapshots: Catalogue folders whose metadata or recovery state could not be
                read.
        """
        self._statistics = statistics
        self.table_model.set_backups(backups)
        self.table_model.set_associated_folder_availability(associated_folder_availability)
        self.table_model.set_installed_copy_paths(installed_copy_paths)
        self.table_model.set_unreadable_snapshots(unreadable_snapshots)
        self._all_snapshots = snapshots if snapshots is not None else []
        self._all_snapshots = sort_snapshots(
            self._all_snapshots, self._sort_key, reverse=self._sort_reverse
        )
        self.filter(self._filter_text)

    def get_snapshot_at(self, row: int) -> Snapshot | None:
        """
        Gets the snapshot at a specific row of the current view (filtered or not).

        Args:
            row (int): The row index.

        Returns:
            Snapshot | None: The requested snapshot, or None if the row is invalid.
        """
        return self.table_model.get_snapshot(row)

    def sort(self, sort_key: SnapshotSortKey, reverse: bool = False):
        """
        Sorts the master list of snapshots and updates the view.

        Args:
            sort_key (SnapshotSortKey): The key by which to sort the snapshots.
            reverse (bool, optional): Whether to reverse the sort order. Defaults to False.
        """
        self._sort_key = sort_key
        self._sort_reverse = reverse
        self._all_snapshots = sort_snapshots(self._all_snapshots, sort_key, reverse=reverse)
        self.filter(self._filter_text)

    def filter(self, text: str):
        """
        Filters snapshots based on a text query and updates the view.

        Args:
            text (str): The search query to filter snapshots by.
        """
        text = text.lower().strip()
        self._filter_text = text
        if not text:
            self._is_filtered = False
            self._filtered_snapshots = []
            self.table_model.set_snapshots(self._all_snapshots)
        else:
            self._is_filtered = True
            self._filtered_snapshots = [
                config
                for config in self._all_snapshots
                if (
                    text in config.name.lower()
                    or text in config.desc.lower()
                    or any(text in tag.lower() for tag in config.tags)
                    or (
                        config.data
                        and any(text in str(value).lower() for value in config.data.values())
                    )
                )
            ]
            self.table_model.set_snapshots(self._filtered_snapshots)

    def count(self) -> int:
        """Return the total number of snapshots in the catalogue."""
        if self._statistics is not None:
            return self._statistics.snapshot_count + len(self.table_model._unreadable_snapshots)
        return len(self._all_snapshots) + len(self.table_model._unreadable_snapshots)

    def get_mb_size(self) -> str:
        """Format the total captured size of the catalogue when available."""
        if self._statistics is None:
            return "—"
        return get_normalized_gb_mb_str(self._statistics.total_size_bytes)
