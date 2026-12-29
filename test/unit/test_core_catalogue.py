"""Core catalogue statistics and import boundary tests."""

import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from snappy.core.catalogue.statistics import summarize
from snappy.core.snap import BackupType


def test_summarize_uses_loaded_snapshot_and_backup_data():
    first_date = datetime(2026, 1, 2)
    latest_date = datetime(2026, 1, 3)
    first = SimpleNamespace(
        id="a", name="Alpha", directories=("one", "two"), date_last_used=first_date
    )
    largest = SimpleNamespace(snapshot_id="a")
    stats = SimpleNamespace(backup_count=4, largest_file=largest)
    selected_backup = SimpleNamespace(
        created_at=latest_date,
        is_export=False,
        backup_type=BackupType.SNAPSHOT_DIRECTORY,
        snapshot_id="a",
    )
    newer_export = SimpleNamespace(
        created_at=datetime(2026, 1, 4),
        is_export=True,
        backup_type=BackupType.SNAPSHOT_DIRECTORY,
        snapshot_id="a",
    )
    snapshot_data = SimpleNamespace(
        home_statistics=stats,
        backup_count=None,
        snapshot_list=(first,),
        backups=(selected_backup, newer_export),
    )

    count, summary, latest = summarize(snapshot_data)

    assert count == 4
    assert summary.association_count == 2
    assert summary.last_installation == first_date
    assert summary.largest_file_snapshot == "Alpha"
    assert latest is selected_backup


def test_catalogue_modules_import_without_qt_mvc_application_or_scripts():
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
import snappy.core.catalogue as catalogue
for module in pkgutil.walk_packages(catalogue.__path__, catalogue.__name__ + "."):
    __import__(module.name)
"""
    env = os.environ.copy()
    env["PYTHONPATH"] = str(repo_root)
    result = subprocess.run(
        [sys.executable, "-c", script], cwd=repo_root, env=env, capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
