import sqlite3
from contextlib import closing, contextmanager
from contextvars import ContextVar
from enum import Enum

from loguru import logger
from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPersistentModelIndex, Qt

from snappy.application.app import HISTORY_DATABASE_FILENAME, PATH_HISTORY
from snappy.application.i18n import tr
from snappy.domain.scripts import RunRecord, ScriptPresentation


class ActionCategory(str, Enum):
    """
    Enumeration representing different categories of actions in the application.
    """

    BACKUPS = "Backups"
    CATALOGUE = "Catalogue"
    SEARCH = "Search"
    DASHBOARD = "Dashboard"
    SETTINGS = "Settings"
    HELP = "Help"
    HOME = "Home"
    SCRIPTS = "Scripts"
    MCP = "MCP"


class ActionType(str, Enum):
    """
    Enumeration representing specific types of actions that can be logged.
    """

    BACKUP_OPENED_IN_FINDER = "backup.opened.in.finder"
    BACKUP_CREATED = "backup.created"
    BACKUP_CREATED_MANUALLY = "backup.created.manually"
    BACKUP_RESTORED = "backup.restored"
    BACKUP_DELETED = "backup.deleted"
    CATALOGUE_CONFIG_DIALOG_OPENED = "catalogue.config.dialog.opened"
    CATALOGUE_SNAPSHOT_UPDATED = "catalogue.snapshot.updated"
    CATALOGUE_SNAPSHOT_CREATED = "catalogue.snapshot.created"
    CATALOGUE_SNAPSHOT_INSTALLED = "catalogue.snapshot.installed"
    CATALOGUE_SNAPSHOT_DELETED = "catalogue.snapshot.deleted"
    CATALOGUE_SNAPSHOT_DUPLICATED = "catalogue.snapshot.duplicated"
    CATALOGUE_SNAPSHOT_EXPORTED = "catalogue.snapshot.exported"
    CATALOGUE_SNAPSHOTS_IMPORTED = "catalogue.snapshots.imported"
    CATALOGUE_ASSOCIATED_FOLDERS_EXPORTED = "catalogue.associated.folders.exported"
    CATALOGUE_EXPORTED = "catalogue.exported"
    CATALOGUE_INTEGRITY_VERIFIED = "catalogue.integrity.verified"
    CATALOGUE_LOCAL_FOLDER_MAPPING_SAVED = "catalogue.local.folder.mapping.saved"
    CATALOGUE_INSTALLED_FOLDERS_DELETED = "catalogue.installed.folders.deleted"
    CATALOGUE_ASSOCIATED_FOLDERS_UPDATED = "catalogue.associated.folders.updated"
    SEARCH_SNAPSHOT_REMOVED = "search.snapshot.removed"
    SEARCH_SAVED_RUN_DELETED = "search.saved.run.deleted"
    SEARCH_HISTORY_CLEARED = "search.history.cleared"
    SEARCH_STARTED = "search.started"
    SEARCH_STOPPED = "search.stopped"
    SEARCH_COMPLETED = "search.completed"
    SEARCH_FAILED = "search.failed"
    SEARCH_PARTIAL = "search.partial"
    SEARCH_COMPLETED_WITH_ERRORS = "search.completed.with.errors"
    SEARCH_PAGE_OPENED = "search.page.opened"
    DASHBOARD_DATA_LOADED = "dashboard.data.loaded"
    DASHBOARD_REFRESH_STARTED = "dashboard.refresh.started"
    DASHBOARD_REFRESH_COMPLETED = "dashboard.refresh.completed"
    DASHBOARD_F5_PRESSED = "dashboard.f5.pressed"
    DASHBOARD_PAGE_CHANGED = "dashboard.page.changed"
    DASHBOARD_APPLICATION_STARTED = "dashboard.application.started"
    SETTINGS_RESTART_CONFIRMED = "settings.restart.confirmed"
    SETTINGS_CATALOGUE_PATH_CHANGED = "settings.catalogue.path.changed"
    SETTINGS_BACKUP_PATH_CHANGED = "settings.backup.path.changed"
    SETTINGS_BACKUP_CLEANED = "settings.backup.cleaned"
    SETTINGS_CUSTOM_FIELDS_UPDATED = "settings.custom.fields.updated"
    SETTINGS_ACTION_HISTORY_CLEARED = "settings.action.history.cleared"
    HELP_CARD_OPENED = "help.card.opened"
    SCRIPT_CREATED = "script.created"
    SCRIPT_UPDATED = "script.updated"
    SCRIPT_DELETED = "script.deleted"
    SCRIPT_ENABLED = "script.enabled"
    SCRIPT_DISABLED = "script.disabled"
    SCRIPT_ORDER_UPDATED = "script.order.updated"
    SCRIPT_VARIABLES_UPDATED = "script.variables.updated"
    SCRIPT_COMMANDS_UPDATED = "script.commands.updated"
    SCRIPT_EXECUTION_SUCCEEDED = "script.execution.succeeded"
    SCRIPT_EXECUTION_FAILED = "script.execution.failed"
    SCRIPT_EXECUTION_CANCELLED = "script.execution.cancelled"
    SCRIPT_STOP_REQUESTED = "script.stop.requested"
    SCRIPT_IMPORTED = "script.imported"
    SCRIPT_EXPORTED = "script.exported"
    MCP_CLIENT_TOKEN_ISSUED = "mcp.client.token.issued"
    MCP_CLIENT_ACCESS_REVOKED = "mcp.client.access.revoked"
    MCP_REQUEST_HISTORY_CLEARED = "mcp.request.history.cleared"
    OPEN = "open"
    REFRESH = "refresh"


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


_deferred_actions = ContextVar("deferred_action_history", default=None)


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
    pending = []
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


def log_script_execution(run: RunRecord) -> None:
    """Record a script run outcome without storing command contents or output."""
    if run.cancelled:
        action = ActionType.SCRIPT_EXECUTION_CANCELLED
    elif run.success:
        action = ActionType.SCRIPT_EXECUTION_SUCCEEDED
    else:
        action = ActionType.SCRIPT_EXECUTION_FAILED

    if run.trigger is None:
        context = tr("Manual execution")
    else:
        trigger = ScriptPresentation.TRIGGER_NAMES.get(run.trigger, str(run.trigger))
        context = tr("Automatic trigger: {trigger}", trigger=tr(trigger))
    details = tr("Script: {name} · {context}", name=run.script_name, context=context)
    if not run.success and run.code is not None:
        details = f"{details} · {tr('Exit code: {code}', code=run.code)}"
    log_action(ActionCategory.SCRIPTS, action, details)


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
