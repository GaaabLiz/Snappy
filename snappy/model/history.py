import sqlite3
from contextlib import closing, contextmanager
from contextvars import ContextVar

from loguru import logger
from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPersistentModelIndex, Qt

from snappy.application.app import HISTORY_DATABASE_FILENAME, PATH_HISTORY
from snappy.application.i18n import tr
from snappy.core.history import ActionCategory as ActionCategory
from snappy.core.history import ActionType as ActionType

PATH_ACTION_HISTORY_DB = PATH_HISTORY / HISTORY_DATABASE_FILENAME
_HIDDEN_ACTION_KEYS = (
    ActionType.DASHBOARD_DATA_LOADED.value,
    ActionType.DASHBOARD_REFRESH_STARTED.value,
    ActionType.DASHBOARD_REFRESH_COMPLETED.value,
    ActionType.DASHBOARD_F5_PRESSED.value,
    ActionType.DASHBOARD_PAGE_CHANGED.value,
    ActionType.SEARCH_PAGE_OPENED.value,
    ActionType.CATALOGUE_CONFIG_DIALOG_OPENED.value,
    ActionType.HELP_CARD_OPENED.value,
)


def _get_connection() -> sqlite3.Connection:
    """
    Creates and returns a SQLite database connection for the action history database.

    Returns:
        sqlite3.Connection: The active SQLite database connection.
    """
    PATH_ACTION_HISTORY_DB.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(PATH_ACTION_HISTORY_DB, timeout=0.1)
    conn.row_factory = sqlite3.Row
    return conn


def init_action_history_db() -> bool:
    """
    Initializes the action history database by creating the required table if it does not exist.
    """
    try:
        with closing(_get_connection()) as conn:
            with conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS action_history (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                        screen_key TEXT NOT NULL,
                        action_key TEXT NOT NULL,
                        details TEXT NOT NULL DEFAULT ''
                    )
                    """
                )
                conn.commit()
    except (sqlite3.Error, OSError) as error:
        logger.warning("Unable to initialize action history database: {}", error)
        return False
    return True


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
    try:
        with closing(_get_connection()) as conn:
            with conn:
                conn.execute(
                    "INSERT INTO action_history (screen_key, action_key, details) VALUES (?, ?, ?)",
                    (
                        (
                            screen_key.value
                            if isinstance(screen_key, ActionCategory)
                            else screen_key
                        ),
                        (action_key.value if isinstance(action_key, ActionType) else action_key),
                        details,
                    ),
                )
                conn.commit()
    except (sqlite3.Error, OSError) as error:
        logger.warning("Unable to record action {} / {}: {}", screen_key, action_key, error)


def list_actions() -> list[dict[str, str]] | None:
    """
    Retrieves a list of all logged actions from the history database.

    Returns:
        list[dict[str, str]] | None: Logged actions sorted by most recent first, or None if the
        history is unavailable.
    """
    try:
        with closing(_get_connection()) as conn:
            placeholders = ", ".join("?" for _ in _HIDDEN_ACTION_KEYS)
            rows = conn.execute(
                "SELECT created_at, screen_key, action_key, details FROM action_history "
                f"WHERE action_key NOT IN ({placeholders}) ORDER BY id DESC",
                _HIDDEN_ACTION_KEYS,
            ).fetchall()
    except (sqlite3.Error, OSError) as error:
        logger.warning("Unable to read action history: {}", error)
        return None

    return [
        {
            "created_at": str(row["created_at"]),
            "screen_key": str(row["screen_key"]),
            "action_key": str(row["action_key"]),
            "details": str(row["details"]),
        }
        for row in rows
    ]


def clear_action_history() -> bool:
    """Delete every recorded application action and report whether it succeeded."""
    if not init_action_history_db():
        return False

    try:
        with closing(_get_connection()) as conn:
            with conn:
                conn.execute("DELETE FROM action_history")
    except (sqlite3.Error, OSError) as error:
        logger.warning("Unable to clear action history: {}", error)
        return False
    return True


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
