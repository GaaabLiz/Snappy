import sqlite3
from unittest.mock import MagicMock, Mock

import pytest

from snappy.core.history import ActionCategory, ActionType


def test_history(monkeypatch, tmp_path):
    db_path = tmp_path / "test_history.db"

    import snappy.model.history as ah

    monkeypatch.setattr(ah._store, "path", db_path)

    ah.init_action_history_db()

    # enum
    ah.log_action(ActionCategory.DASHBOARD, ActionType.DASHBOARD_F5_PRESSED, "details")

    # str
    ah.log_action("CustomScreen", "CustomAction", "CustomDetails")

    actions = ah.list_actions()

    assert len(actions) == 1

    assert actions[0]["screen_key"] == "CustomScreen"
    assert actions[0]["action_key"] == "CustomAction"
    assert actions[0]["details"] == "CustomDetails"


@pytest.mark.parametrize("stage", ["connect", "execute", "commit", "exit", "directory"])
def test_log_action_storage_failure_is_logged_without_raising(monkeypatch, stage):
    import snappy.model.history as history

    connection = MagicMock()
    connection.__enter__.return_value = connection
    get_connection = Mock(return_value=connection)
    error = sqlite3.OperationalError("history unavailable")
    if stage == "directory":
        get_connection.side_effect = PermissionError("history directory is not writable")
    elif stage == "connect":
        get_connection.side_effect = error
    elif stage == "exit":
        connection.__exit__.side_effect = error
    else:
        getattr(connection, stage).side_effect = error
    monkeypatch.setattr(history._store, "_connect", get_connection)
    from snappy.core.history import store

    warning = Mock()
    monkeypatch.setattr(store.logger, "warning", warning)

    history.log_action(
        ActionCategory.CATALOGUE,
        ActionType.CATALOGUE_SNAPSHOT_INSTALLED,
        "Snapshot",
    )
    warning.assert_called_once()
