"""SQLite persistence for the application action log."""

import sqlite3
from contextlib import closing
from pathlib import Path

from loguru import logger

from .domain import ActionCategory, ActionType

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


class ActionHistoryStore:
    """Open a short-lived connection per operation against one profile database."""

    def __init__(self, path: Path):
        self.path = Path(path)

    def _connect(self) -> sqlite3.Connection:
        """
        Creates and returns a SQLite database connection for the action history database.

        Returns:
            sqlite3.Connection: The active SQLite database connection.
        """
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=0.1)
        conn.row_factory = sqlite3.Row
        return conn

    def initialize(self) -> bool:
        """
        Initializes the action history database by creating the required table if it does not exist.
        """
        try:
            with closing(self._connect()) as conn:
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

    def append(
        self, screen_key: ActionCategory | str, action_key: ActionType | str, details: str = ""
    ) -> None:
        """Record an action without failing the caller on storage errors."""
        try:
            with closing(self._connect()) as conn:
                with conn:
                    conn.execute(
                        "INSERT INTO action_history (screen_key, action_key, details) "
                        "VALUES (?, ?, ?)",
                        (
                            (
                                screen_key.value
                                if isinstance(screen_key, ActionCategory)
                                else screen_key
                            ),
                            (
                                action_key.value
                                if isinstance(action_key, ActionType)
                                else action_key
                            ),
                            details,
                        ),
                    )
                    conn.commit()
        except (sqlite3.Error, OSError) as error:
            logger.warning("Unable to record action {} / {}: {}", screen_key, action_key, error)

    def list_actions(self) -> list[dict[str, str]] | None:
        """
        Retrieves a list of all logged actions from the history database.

        Returns:
            list[dict[str, str]] | None: Logged actions sorted by most recent first, or None if the
            history is unavailable.
        """
        try:
            with closing(self._connect()) as conn:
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

    def clear(self) -> bool:
        """Delete every recorded application action and report whether it succeeded."""
        if not self.initialize():
            return False

        try:
            with closing(self._connect()) as conn:
                with conn:
                    conn.execute("DELETE FROM action_history")
        except (sqlite3.Error, OSError) as error:
            logger.warning("Unable to clear action history: {}", error)
            return False
        return True
