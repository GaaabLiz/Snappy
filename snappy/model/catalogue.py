from datetime import datetime
from pathlib import Path

from pylizlib.core.data.unit import get_normalized_gb_mb_str
from pylizlib.core.os.snap import (
    Snapshot,
    SnapshotBackupInfo,
    SnapshotCatalogueStatistics,
    SnapshotSortKey,
)
from pylizlib.core.os.snap.sorting import sort_snapshots
from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPointF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr


class SnapshotTableModel(QAbstractTableModel):
    """
    A table model for displaying Snapshot data in a QTableView.
    """

    def __init__(self, parent=None):
        """
        Initializes the SnapshotTableModel.

        Args:
            parent: The parent QObject, optional.
        """
        super().__init__(parent)
        self._snapshots: list[Snapshot] = []
        self._headers = []
        self._column_ids: list[str] = []
        self._custom_keys: list[str] = []
        self._last_backup_by_snapshot_id: dict[str, datetime] = {}
        self._associated_folder_availability: dict[str, tuple[int, int]] = {}
        self._installed_copy_paths: dict[str, list[Path] | None] = {}
        self._unreadable_snapshots: tuple[tuple[Path, str], ...] = ()
        self._availability_icons: dict[str, QIcon] = {}
        self.update_headers()

    def update_headers(self):
        """
        Updates the headers based on application settings.
        Dynamically appends any custom snapshot data keys to the header list.
        """
        snap_custom_data = [field.key for field in app_settings.get(AppSettings.snap_custom_data)]
        headers = [tr("Name"), tr("Description")]
        headers.extend(snap_custom_data)
        headers.extend(
            [
                tr("Size"),
                tr("Date/Time"),
                tr("Last Modified"),
                tr("Last installation in catalogue"),
                tr("Installed on this PC"),
                tr("Last Backup"),
                tr("Tags"),
                tr("Author"),
                tr("Local folder availability"),
            ]
        )

        column_ids = ["name", "description"]
        column_ids.extend(f"custom:{key}" for key in snap_custom_data)
        column_ids.extend(
            [
                "size",
                "date_time",
                "last_modified",
                "last_installed",
                "installed_on_this_pc",
                "last_backup",
                "tags",
                "author",
                "associated_folder_availability",
            ]
        )

        if headers != self._headers or column_ids != self._column_ids:
            self.beginResetModel()
            self._custom_keys = snap_custom_data
            self._headers = headers
            self._column_ids = column_ids
            self.endResetModel()
        elif self._headers:
            self.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, len(self._headers) - 1)

    def column_keys(self) -> tuple[str, ...]:
        """Return stable identifiers for the current table columns."""
        return tuple(self._column_ids)

    def set_backups(self, backups: list[SnapshotBackupInfo] | None):
        """Cache the newest known managed backup timestamp for each snapshot."""
        self._last_backup_by_snapshot_id = {}
        for backup in backups or []:
            if backup.is_export or not backup.snapshot_id or backup.created_at is None:
                continue
            current = self._last_backup_by_snapshot_id.get(backup.snapshot_id)
            if current is None or backup.created_at > current:
                self._last_backup_by_snapshot_id[backup.snapshot_id] = backup.created_at

    @staticmethod
    def _make_availability_icon(status: str) -> QIcon:
        """Draw a compact status mark for the local-folder availability column."""
        pixmap = QPixmap(18, 18)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        if status == "available":
            painter.setPen(
                QPen(
                    QColor("#43A66C"),
                    2.2,
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                    Qt.PenJoinStyle.RoundJoin,
                )
            )
            painter.drawLine(3, 9, 7, 13)
            painter.drawLine(7, 13, 15, 4)
        elif status == "partial":
            painter.setPen(QPen(QColor("#E3B341"), 1.0))
            painter.setBrush(QColor("#E3B341"))
            painter.drawPolygon(QPolygonF([QPointF(9, 1.5), QPointF(17, 16), QPointF(1, 16)]))
            painter.setPen(
                QPen(
                    QColor("#303030"),
                    1.8,
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                )
            )
            painter.drawLine(9, 6, 9, 10)
            painter.drawPoint(9, 13)
        else:
            painter.setPen(
                QPen(
                    QColor("#E05252"),
                    2.2,
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                    Qt.PenJoinStyle.RoundJoin,
                )
            )
            painter.drawLine(4, 4, 14, 14)
            painter.drawLine(14, 4, 4, 14)

        painter.end()
        return QIcon(pixmap)

    def set_associated_folder_availability(self, availability: dict[str, tuple[int, int]] | None):
        """Cache locally reachable associated-folder counts for the current refresh."""
        self._associated_folder_availability = availability or {}

    def set_installed_copy_paths(self, paths: dict[str, list[Path] | None] | None):
        """Cache this profile's installed destinations separately from shared last-use dates."""
        self._installed_copy_paths = paths or {}

    def set_unreadable_snapshots(self, snapshots: tuple[tuple[Path, str], ...] = ()):
        """Retain unreadable catalogue entries as non-actionable rows."""
        self._unreadable_snapshots = snapshots

    @staticmethod
    def _format_datetime(value: datetime | None) -> str:
        return value.strftime("%d/%m/%Y %H:%M:%S") if value is not None else "-"

    def rowCount(self, parent=QModelIndex()) -> int:
        """
        Returns the number of rows in the table model.

        Args:
            parent (QModelIndex, optional): The parent model index. Defaults to QModelIndex().

        Returns:
            int: The number of rows.
        """
        if parent.isValid():
            return 0
        return len(self._snapshots) + len(self._unreadable_snapshots)

    def columnCount(self, parent=QModelIndex()) -> int:
        """
        Returns the number of columns in the table model.

        Args:
            parent (QModelIndex, optional): The parent model index. Defaults to QModelIndex().

        Returns:
            int: The number of columns.
        """
        if parent.isValid():
            return 0
        return len(self._headers)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        """
        Retrieves the data for a specific index and role.

        Args:
            index (QModelIndex): The index of the item.
            role (Qt.ItemDataRole, optional): The role for which data is requested. Defaults to
            Qt.ItemDataRole.DisplayRole.

        Returns:
            Any: The data at the specified index and role, or None if not applicable.
        """
        if not index.isValid():
            return None

        try:
            column_key = self._column_ids[index.column()]
        except IndexError:
            return None

        if index.row() >= len(self._snapshots):
            unreadable_index = index.row() - len(self._snapshots)
            if unreadable_index < 0 or unreadable_index >= len(self._unreadable_snapshots):
                return None
            path, reason = self._unreadable_snapshots[unreadable_index]
            if role == Qt.ItemDataRole.DisplayRole and column_key == "name":
                return tr("Unreadable snapshot · {folder}", folder=path.name)
            if role == Qt.ItemDataRole.DecorationRole and column_key == "name":
                if "partial" not in self._availability_icons:
                    self._availability_icons["partial"] = self._make_availability_icon("partial")
                return self._availability_icons["partial"]
            if role == Qt.ItemDataRole.ToolTipRole and column_key == "name":
                return tr("This snapshot entry could not be read: {reason}", reason=reason)
            if role == Qt.ItemDataRole.DisplayRole:
                return "—"
            return None

        try:
            snapshot = self._snapshots[index.row()]
        except IndexError:
            return None

        if column_key == "installed_on_this_pc":
            paths = self._installed_copy_paths.get(snapshot.id)
            if role == Qt.ItemDataRole.DisplayRole:
                if paths is None:
                    return tr("Unknown")
                return tr("Installed") if paths else tr("Not installed")
            if role == Qt.ItemDataRole.ToolTipRole:
                if paths is None:
                    return tr("This PC has no confirmed installation record for this snapshot.")
                if not paths:
                    return tr("No installed folders are recorded for this PC.")
                return "\n".join(str(path) for path in paths)
            if role == Qt.ItemDataRole.TextAlignmentRole:
                return Qt.AlignmentFlag.AlignCenter
            return None

        if column_key == "associated_folder_availability":
            available, total = self._associated_folder_availability.get(
                snapshot.id, (0, len(snapshot.directories))
            )
            if role == Qt.ItemDataRole.DisplayRole:
                return f"{available}/{total}"
            if role == Qt.ItemDataRole.DecorationRole and total > 0:
                status = (
                    "available"
                    if available == total
                    else "missing"
                    if available == 0
                    else "partial"
                )
                if status not in self._availability_icons:
                    self._availability_icons[status] = self._make_availability_icon(status)
                return self._availability_icons[status]
            if role == Qt.ItemDataRole.TextAlignmentRole:
                return Qt.AlignmentFlag.AlignCenter
            if role == Qt.ItemDataRole.ToolTipRole:
                if total == 0:
                    return tr("No folders are associated with this snapshot")
                return tr(
                    "{available} of {total} associated folders are locally available",
                    available=available,
                    total=total,
                )
            return None

        if role != Qt.ItemDataRole.DisplayRole:
            return None

        try:
            table_data = snapshot.get_for_table_array(self._custom_keys)

            tags = table_data.pop()
            date = table_data.pop()

            author = snapshot.author
            size = f"{snapshot.get_assoc_dir_mb_size:.2f} MB"

            table_data.append(size)
            table_data.append(date)
            table_data.append(self._format_datetime(snapshot.date_modified))
            table_data.append(self._format_datetime(snapshot.date_last_used))
            local_installations = self._installed_copy_paths.get(snapshot.id)
            table_data.append(
                tr("Unknown")
                if local_installations is None
                else tr("Installed")
                if local_installations
                else tr("Not installed")
            )
            table_data.append(
                self._format_datetime(self._last_backup_by_snapshot_id.get(snapshot.id))
            )
            table_data.append(tags)
            table_data.append(author)

            return str(table_data[index.column()])
        except (IndexError, KeyError):
            return None

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        """
        Retrieves the header data for a specific section and orientation.

        Args:
            section (int): The section index (column or row number).
            orientation (Qt.Orientation): The orientation of the header.
            role (Qt.ItemDataRole, optional): The role for which data is requested. Defaults to
            Qt.ItemDataRole.DisplayRole.

        Returns:
            Any: The header data, or None if not applicable.
        """
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            try:
                return self._headers[section]
            except IndexError:
                return None
        return None

    def set_snapshots(self, snapshots: list[Snapshot]):
        """
        Resets the model with a new list of snapshots.

        Args:
            snapshots (list[Snapshot]): The list of snapshots to display.
        """
        self.beginResetModel()
        self._snapshots = snapshots if snapshots is not None else []
        self.endResetModel()

    def get_snapshot(self, row: int) -> Snapshot | None:
        """
        Returns the snapshot at a given row.

        Args:
            row (int): The row index.

        Returns:
            Snapshot | None: The snapshot at the given row, or None if the row is invalid.
        """
        try:
            return self._snapshots[row]
        except IndexError:
            return None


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
