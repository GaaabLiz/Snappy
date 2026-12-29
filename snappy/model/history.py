from contextlib import contextmanager
from contextvars import ContextVar

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPersistentModelIndex, Qt

from snappy.application.app import HISTORY_DATABASE_FILENAME, PATH_HISTORY
from snappy.application.i18n import tr
from snappy.core.history import ActionCategory as ActionCategory
from snappy.core.history import ActionHistoryStore
from snappy.core.history import ActionType as ActionType

_store = ActionHistoryStore(PATH_HISTORY / HISTORY_DATABASE_FILENAME)
init_action_history_db = _store.initialize
list_actions = _store.list_actions
clear_action_history = _store.clear

_deferred_actions: ContextVar[list[tuple[str, str, str]] | None] = ContextVar(
    "deferred_action_history", default=None
)


@contextmanager
def defer_action_history():
    """Delay action-history writes until the enclosing catalogue work returns.

    Nested users share the same queue. Even on failure, already observed action
    records are flushed only after the outer context has released its lock.
    """
    existing = _deferred_actions.get()
    if existing is not None:
        yield
        return
    pending: list[tuple[str, str, str]] = []
    token = _deferred_actions.set(pending)
    try:
        yield
    finally:
        _deferred_actions.reset(token)
        for screen_key, action_key, details in pending:
            log_action(screen_key, action_key, details)


def log_action(screen_key: ActionCategory | str, action_key: ActionType | str, details: str = ""):
    """
    Logs an action without letting history storage errors affect the operation.

    Args:
        screen_key (ActionCategory | str): The screen or category where the action occurred.
        action_key (ActionType | str): The specific action that was performed.
        details (str, optional): Additional details about the action. Defaults to an empty string.
    """
    deferred = _deferred_actions.get()
    if deferred is not None:
        deferred.append((screen_key, action_key, details))
        return
    _store.append(screen_key, action_key, details)


class ActionHistoryTableModel(QAbstractTableModel):
    """
    Model representing a table of action history items for a QTableView.
    """

    def __init__(self):
        """
        Initializes the ActionHistoryTableModel.
        """
        super().__init__()
        self._rows: list[dict[str, str]] = []
        self._headers = [tr("Timestamp"), tr("Screen"), tr("Action"), tr("Details")]

    def set_rows(self, rows: list[dict[str, str]]):
        """
        Sets the list of rows to be displayed in the model.

        Args:
            rows (list[dict[str, str]]): The list of action dictionaries to display.
        """
        self.beginResetModel()
        self._rows = rows
        self.endResetModel()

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
        return len(self._rows)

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
        return 4

    def headerData(self, section: int, orientation, role=Qt.ItemDataRole.DisplayRole):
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
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal and 0 <= section < len(self._headers):
            return self._headers[section]
        return None

    def data(
        self, index: QModelIndex | QPersistentModelIndex, role: int = Qt.ItemDataRole.DisplayRole
    ):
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

        row = self._rows[index.row()]
        col = index.column()
        if col == 0:
            return row.get("created_at", "")
        if col == 1:
            return tr(row.get("screen_key", ""))
        if col == 2:
            return tr(row.get("action_key", ""))
        if col == 3:
            return row.get("details", "")
        return None
