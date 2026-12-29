"""Core search persistence and import boundary tests."""

import os
import subprocess
import sys
from pathlib import Path

from snappy.core.search.history import SearchHistory
from snappy.core.search.reports import SearchOutcome


def test_search_history_reopens_loads_results_and_deletes_run(tmp_path):
    history_path = tmp_path / "search-history.sqlite"
    searches_path = tmp_path / "searches"

    history = SearchHistory(history_path, searches_path)
    run = history.start("needle")
    history.finish(SearchOutcome(), [])

    reopened = SearchHistory(history_path, searches_path)
    [run] = reopened.runs
    assert run.query == "needle"
    [results_file] = list(searches_path.glob("*.json"))
    assert results_file.is_file()
    assert reopened.load_results(run) == []
    assert reopened.delete_run(run)

    reloaded = SearchHistory(history_path, searches_path)
    assert reloaded.runs == []
    assert not results_file.exists()


def test_search_modules_import_without_qt_mvc_application_or_scripts():
    repo_root = Path(__file__).resolve().parents[2]
    script = """
import importlib.abc
import pkgutil
import sys
blocked = (
    "PySide6", "PyQt5", "PyQt6", "qfluentwidgets", "pylizlib.qt", "pylizlib.qtfw",
    "snappy.view", "snappy.controller", "snappy.model", "snappy.application", "snappy.core.scripts",
)
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if any(fullname == item or fullname.startswith(item + ".") for item in blocked):
            raise AssertionError(fullname)
        return None
sys.meta_path.insert(0, Block())
import snappy.core.search as search
for module in pkgutil.walk_packages(search.__path__, search.__name__ + "."):
    __import__(module.name)
"""
    env = os.environ.copy()
    env["PYTHONPATH"] = str(repo_root)
    result = subprocess.run(
        [sys.executable, "-c", script], cwd=repo_root, env=env, capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
