"""Core MCP audit import boundary and request accounting tests."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from snappy.core.mcp.audit import McpStore, record_request


def test_record_request_tracks_completed_partial_and_failed_actions(tmp_path):
    store = McpStore(tmp_path / "audit.sqlite")

    completed = {"ok": True}
    assert record_request(store, "client", "complete", lambda value: value, completed) is completed
    assert store.requests()[0][1:4] == ("client", "complete", "completed")

    partial = {"partial": True}
    assert record_request(store, "client", "partial", lambda: partial) is partial
    assert store.requests()[0][1:4] == ("client", "partial", "partial")

    cancelled = {"status": "cancelled"}
    assert record_request(store, "client", "cancel", lambda: cancelled) is cancelled
    assert store.requests()[0][1:4] == ("client", "cancel", "cancelled")

    def fail():
        raise ValueError("action failed")

    with pytest.raises(ValueError, match="action failed"):
        record_request(store, "client", "failure", fail)
    assert store.requests()[0][1:4] == ("client", "failure", "failed")


def test_mcp_modules_import_without_qt_or_mvc_dependencies():
    repo_root = Path(__file__).resolve().parents[2]
    script = """
import importlib.abc
import pkgutil
import sys
blocked = (
    "PySide6", "PyQt5", "PyQt6", "qfluentwidgets",
    "pylizlib.qt", "pylizlib.qtfw", "snappy.view", "snappy.controller", "snappy.model",
    "snappy.application", "snappy.core.scripts",
)
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if any(fullname == item or fullname.startswith(item + ".") for item in blocked):
            raise AssertionError(fullname)
        return None
sys.meta_path.insert(0, Block())
import snappy.core.mcp as mcp
modules = [m.name for m in pkgutil.walk_packages(mcp.__path__, mcp.__name__ + ".")]
for name in modules:
    __import__(name)
assert "snappy.core.mcp.protocol" in modules
assert "snappy.core.mcp.server" in modules
"""
    env = os.environ.copy()
    env["PYTHONPATH"] = str(repo_root)
    result = subprocess.run(
        [sys.executable, "-c", script], cwd=repo_root, env=env, capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
