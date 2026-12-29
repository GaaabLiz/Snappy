"""Core action history storage and recorder behavior."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from snappy.core.history import ActionCategory, ActionHistoryStore, ActionRecorder, ActionType


def test_nested_deferral_flushes_on_exception_and_recorders_are_independent(tmp_path):
    store = ActionHistoryStore(tmp_path / "history.sqlite")
    assert store.initialize()
    first = ActionRecorder(store)
    second = ActionRecorder(store)
    with pytest.raises(RuntimeError, match="flush deferred actions"):
        with first.defer():
            first.log_action(ActionCategory.DASHBOARD, ActionType.DASHBOARD_APPLICATION_STARTED)
            with first.defer():
                first.log_action(ActionCategory.SCRIPTS, ActionType.SCRIPT_CREATED)
            second.log_action(ActionCategory.SCRIPTS, ActionType.SCRIPT_UPDATED)
            actions = store.list_actions()
            assert actions is not None
            assert [row["action_key"] for row in actions] == [ActionType.SCRIPT_UPDATED.value]
            raise RuntimeError("flush deferred actions")

    actions = store.list_actions()
    assert actions is not None
    assert [row["action_key"] for row in actions] == [
        ActionType.SCRIPT_CREATED.value,
        ActionType.DASHBOARD_APPLICATION_STARTED.value,
        ActionType.SCRIPT_UPDATED.value,
    ]


def test_existing_sqlite_data_order_hidden_keys_clear_and_failure(tmp_path):
    path = tmp_path / "history.sqlite"
    store = ActionHistoryStore(path)
    assert store.initialize()
    store.append("visible", "first")
    store.append("hidden", ActionType.DASHBOARD_F5_PRESSED)
    store.append("visible", "third")
    reopened = ActionHistoryStore(path)
    assert reopened.initialize()

    actions = reopened.list_actions()
    assert actions is not None
    assert [row["action_key"] for row in actions] == ["third", "first"]
    assert reopened.clear()
    assert reopened.list_actions() == []

    failure = ActionHistoryStore(tmp_path)
    assert not failure.initialize()
    assert failure.list_actions() is None


def test_core_history_imports_without_qt_mvc_or_application():
    repo_root = Path(__file__).resolve().parents[2]
    script = """
import importlib.abc
import sys
blocked = (
    "PySide6", "PyQt5", "PyQt6", "qfluentwidgets", "pylizlib.qt",
    "snappy.view", "snappy.controller", "snappy.model", "snappy.application",
)
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if any(fullname == item or fullname.startswith(item + ".") for item in blocked):
            raise AssertionError(fullname)
        return None
sys.meta_path.insert(0, Block())
import snappy.core.history
"""
    env = os.environ.copy()
    env["PYTHONPATH"] = str(repo_root)
    result = subprocess.run(
        [sys.executable, "-c", script], cwd=repo_root, env=env, capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
