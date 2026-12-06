import sqlite3
from unittest.mock import MagicMock, Mock

import pytest


def test_history(monkeypatch, tmp_path):
    db_path = tmp_path / "test_history.db"

    # Need to patch app before importing action_history because it's imported at module level
    import snappy.application.app

    monkeypatch.setattr(snappy.application.app.app, "get_path", lambda: str(tmp_path))

    import snappy.model.history as ah

    monkeypatch.setattr(ah, "PATH_ACTION_HISTORY_DB", db_path)

    ah.init_action_history_db()

    # enum
    ah.log_action(ah.ActionCategory.DASHBOARD, ah.ActionType.DASHBOARD_F5_PRESSED, "details")

    # str
    ah.log_action("CustomScreen", "CustomAction", "CustomDetails")

    actions = ah.list_actions()

    assert len(actions) == 1

    assert actions[0]["screen_key"] == "CustomScreen"
    assert actions[0]["action_key"] == "CustomAction"
    assert actions[0]["details"] == "CustomDetails"


def test_script_execution_is_added_to_action_history(monkeypatch, tmp_path):
    import snappy.application.app
    from snappy.application import i18n
    from snappy.domain.scripts import RunRecord, Trigger

    monkeypatch.setattr(snappy.application.app.app, "get_path", lambda: str(tmp_path))
    monkeypatch.setattr(i18n, "_current_language", "en")
    import snappy.model.history as history

    monkeypatch.setattr(history, "PATH_ACTION_HISTORY_DB", tmp_path / "actions.db")
    history.init_action_history_db()
    run = RunRecord(
        "2026-12-06T12:00:00+01:00",
        "Create backup",
        Trigger.SNAPSHOT_INSTALLED,
        0.2,
        False,
        code=2,
    )

    history.log_script_execution(run)

    action = history.list_actions()[0]
    assert action["screen_key"] == history.ActionCategory.SCRIPTS.value
    assert action["action_key"] == history.ActionType.SCRIPT_EXECUTION_FAILED.value
    assert action["details"] == (
        "Script: Create backup · Automatic trigger: Snapshot installed · Exit code: 2"
    )


def test_script_service_records_execution_in_action_history(monkeypatch, tmp_path):
    import snappy.application.app
    from snappy.application import i18n
    from snappy.domain.scripts import RunRecord
    from snappy.model.script_management.service import ScriptService
    from snappy.model.script_management.storage import ScriptStore

    monkeypatch.setattr(snappy.application.app.app, "get_path", lambda: str(tmp_path))
    monkeypatch.setattr(i18n, "_current_language", "en")
    import snappy.model.history as history

    monkeypatch.setattr(history, "PATH_ACTION_HISTORY_DB", tmp_path / "actions.db")
    history.init_action_history_db()
    run = RunRecord("2026-12-06T12:00:00+01:00", "Manual task", None, 0.1, True)

    ScriptService(ScriptStore(tmp_path / "Scripts"))._record_run(run, announce_finished=False)

    action = history.list_actions()[0]
    assert action["action_key"] == history.ActionType.SCRIPT_EXECUTION_SUCCEEDED.value
    assert action["details"] == "Script: Manual task · Manual execution"


def test_script_configuration_changes_are_added_to_action_history(monkeypatch):
    from dataclasses import replace

    from snappy.controller import scripts
    from snappy.domain.scripts import (
        Command,
        RunCommands,
        Script,
        ScriptConfiguration,
        Shell,
        Trigger,
        Variable,
    )
    from snappy.model.history import ActionCategory, ActionType

    old_command = Command("cmd", "Build", Shell.POSIX, "/bin/sh", "echo private-old")
    old_script = Script(
        "script",
        "Build project",
        RunCommands((old_command.id,)),
        trigger=Trigger.SNAPSHOT_CREATED,
        enabled=False,
    )
    deleted_script = Script("deleted", "Old task", RunCommands((old_command.id,)))
    before = ScriptConfiguration(
        variables=(Variable("TOKEN", "private-old"),),
        commands=(old_command,),
        scripts=(old_script, deleted_script),
    )
    new_script = replace(old_script, name="Build release", enabled=True)
    imported_script = Script("imported", "Imported task", RunCommands((old_command.id,)))
    after = ScriptConfiguration(
        variables=(Variable("TOKEN", "private-new"),),
        commands=(replace(old_command, text="echo private-new"),),
        scripts=(new_script, imported_script),
    )
    events = []
    monkeypatch.setattr(scripts, "log_action", lambda *event: events.append(event))

    scripts.ScriptsController._log_configuration_changes(
        before, after, imported_script_id=imported_script.id
    )

    assert all(event[0] == ActionCategory.SCRIPTS for event in events)
    assert {event[1] for event in events} == {
        ActionType.SCRIPT_UPDATED,
        ActionType.SCRIPT_ENABLED,
        ActionType.SCRIPT_DELETED,
        ActionType.SCRIPT_IMPORTED,
        ActionType.SCRIPT_VARIABLES_UPDATED,
        ActionType.SCRIPT_COMMANDS_UPDATED,
    }
    assert "private-old" not in str(events)
    assert "private-new" not in str(events)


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
    monkeypatch.setattr(history, "_get_connection", get_connection)
    warning = Mock()
    monkeypatch.setattr(history.logger, "warning", warning)

    history.log_action(
        history.ActionCategory.CATALOGUE,
        history.ActionType.CATALOGUE_SNAPSHOT_INSTALLED,
        "Snapshot",
    )
    warning.assert_called_once()
