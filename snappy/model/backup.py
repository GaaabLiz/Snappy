from pylizlib.core.os.snap.domain import BackupType, SnapshotBackupInfo
from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt

from snappy.application.i18n import tr


class BackupTableModel(QAbstractTableModel):
    """
    Model representing a table of backup items for a QTableView.

    This class provides a table model interface for a list of SnapshotBackupInfo
    objects, allowing them to be displayed.
    """

    def __init__(self, parent=None):
        """
        Initializes the BackupTableModel.

        Args:
            parent: The parent QObject, optional.
        """
        super().__init__(parent)
        self._backups: list[SnapshotBackupInfo] = []
        self._headers = [tr("File Name"), tr("Snapshot ID"), tr("Backup Type"), tr("Created At")]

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
        return len(self._backups)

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
        if not index.isValid() or role != Qt.ItemDataRole.DisplayRole:
            return None
        try:
            backup = self._backups[index.row()]
            col = index.column()
            if col == 0:
                return backup.file_name
            elif col == 1:
                return backup.snapshot_id or "-"
            elif col == 2:
                if backup.backup_type == BackupType.ASSOCIATED_DIRECTORIES:
                    return tr("Associated Directories")
                elif backup.backup_type == BackupType.SNAPSHOT_DIRECTORY:
                    return tr("Snapshot Directory")
                return "-"
            elif col == 3:
                if backup.created_at:
                    return backup.created_at.strftime("%Y-%m-%d %H:%M:%S")
                return "-"
        except IndexError:
            return None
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

    def set_backups(self, backups: list[SnapshotBackupInfo]):
        """
        Sets the list of backups to be displayed in the model.

        Args:
            backups (list[SnapshotBackupInfo]): The list of backup information objects.
        """
        self.beginResetModel()
        self._backups = backups if backups is not None else []
        self.endResetModel()

    def get_backup(self, row: int) -> SnapshotBackupInfo | None:
        """
        Retrieves the backup object at the specified row.

        Args:
            row (int): The row index.

        Returns:
            SnapshotBackupInfo | None: The backup object, or None if the row is invalid.
        """
        try:
            return self._backups[row]
        except IndexError:
            return None


class BackupModel:
    """
    Manages the data and business logic for snapshot backups.
    """

    FILTER_BY_SNAPSHOT = "snapshot"
    FILTER_BY_TYPE = "type"

    SORT_BY_CREATED = "created"
    SORT_BY_NAME = "name"
    SORT_BY_SNAPSHOT = "snapshot"
    SORT_BY_TYPE = "type"
    SORT_BY_SIZE = "size"

    def __init__(self):
        """Initialize the backup model, filters, and default order."""
        self._backups: list[SnapshotBackupInfo] = []
        self.table_model = BackupTableModel()
        self.filter_mode = self.FILTER_BY_SNAPSHOT
        self.filter_value: str | BackupType | None = None
        self.snapshot_filter: str | None = None
        self.sort_key = self.SORT_BY_CREATED
        self.sort_reverse = True

    def set_backups(self, backups: list[SnapshotBackupInfo]):
        """Display refreshed backups while retaining valid filters and order."""
        self._backups = backups or []
        if (
            self.filter_mode == self.FILTER_BY_SNAPSHOT
            and self.filter_value is not None
            and self.filter_value not in self.backup_snapshot_ids()
        ):
            self.filter_value = None
            self.snapshot_filter = None
        self._refresh_table_model()

    def backup_snapshot_ids(self) -> set[str]:
        return {
            backup.snapshot_id
            for backup in self._backups
            if backup.snapshot_id is not None
        }

    def filter_by_snapshot(self, snapshot_id: str | None):
        self.set_filter(self.FILTER_BY_SNAPSHOT, snapshot_id)

    def filter_by_type(self, backup_type: BackupType | None):
        self.set_filter(self.FILTER_BY_TYPE, backup_type)

    def set_filter(self, filter_mode: str, filter_value: str | BackupType | None = None):
        """Apply the selected snapshot or backup type filter."""
        if filter_mode not in (self.FILTER_BY_SNAPSHOT, self.FILTER_BY_TYPE):
            raise ValueError(f"Unsupported backup filter: {filter_mode}")

        self.filter_mode = filter_mode
        self.filter_value = filter_value
        self.snapshot_filter = (
            filter_value if filter_mode == self.FILTER_BY_SNAPSHOT else None
        )
        self._refresh_table_model()

    def sort(self, sort_key: str, reverse: bool = False):
        """Sort backups by a supported field and refresh the filtered table."""
        valid_keys = {
            self.SORT_BY_CREATED,
            self.SORT_BY_NAME,
            self.SORT_BY_SNAPSHOT,
            self.SORT_BY_TYPE,
            self.SORT_BY_SIZE,
        }
        if sort_key not in valid_keys:
            raise ValueError(f"Unsupported backup sort key: {sort_key}")

        self.sort_key = sort_key
        self.sort_reverse = reverse
        self._refresh_table_model()

    def _sort_value(self, backup: SnapshotBackupInfo):
        if self.sort_key == self.SORT_BY_NAME:
            name = getattr(backup, "file_name", None)
            return name.casefold() if name else None
        if self.sort_key == self.SORT_BY_SNAPSHOT:
            snapshot_id = getattr(backup, "snapshot_id", None)
            return snapshot_id.casefold() if snapshot_id else None
        if self.sort_key == self.SORT_BY_TYPE:
            backup_type = getattr(backup, "backup_type", None)
            if backup_type is None:
                return None
            return str(getattr(backup_type, "value", backup_type)).casefold()
        if self.sort_key == self.SORT_BY_SIZE:
            try:
                return backup.path.stat().st_size
            except (AttributeError, OSError, TypeError, ValueError):
                return None

        created_at = getattr(backup, "created_at", None)
        if created_at is None:
            return None
        timestamp = getattr(created_at, "timestamp", None)
        if callable(timestamp):
            try:
                return (0, float(timestamp()))
            except (OSError, OverflowError, TypeError, ValueError):
                pass
        return (1, str(created_at).casefold())

    def _ordered_backups(self) -> list[SnapshotBackupInfo]:
        sortable = []
        without_value = []
        for backup in self._backups:
            value = self._sort_value(backup)
            if value is None:
                without_value.append(backup)
            else:
                sortable.append((value, backup))

        sortable.sort(key=lambda item: item[0], reverse=self.sort_reverse)
        return [backup for _, backup in sortable] + without_value

    def _refresh_table_model(self):
        ordered_backups = self._ordered_backups()
        if self.filter_value is None:
            filtered_backups = ordered_backups
        elif self.filter_mode == self.FILTER_BY_SNAPSHOT:
            filtered_backups = [
                backup for backup in ordered_backups
                if backup.snapshot_id == self.filter_value
            ]
        else:
            filtered_backups = [
                backup for backup in ordered_backups
                if backup.backup_type == self.filter_value
            ]

        self.table_model.set_backups(filtered_backups)

    def get_backup_at(self, row: int) -> SnapshotBackupInfo | None:
        """
        Retrieves the backup object at the specified row from the table model.

        Args:
            row (int): The row index.

        Returns:
            SnapshotBackupInfo | None: The backup object, or None if the row is invalid.
        """
        return self.table_model.get_backup(row)

    def count(self) -> int:
        """Return the number of backups currently visible in the table."""
        return self.table_model.rowCount()

    def total_count(self) -> int:
        """Return the total number of loaded backups, before filtering."""
        return len(self._backups)
