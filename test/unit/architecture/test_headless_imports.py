"""Every core module must import without UI or application dependencies."""

import os
import subprocess
import sys
from pathlib import Path


def test_core_modules_import_headlessly() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    script = """
import importlib.abc
import pkgutil
import sys
blocked = (
    "PySide6", "PyQt5", "PyQt6", "qfluentwidgets", "pylizlib.qt", "pylizlib.qtfw",
    "snappy.view", "snappy.controller", "snappy.model", "snappy.application",
)
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if any(fullname == item or fullname.startswith(item + ".") for item in blocked):
            raise AssertionError(fullname)
        return None
sys.meta_path.insert(0, Block())
import snappy.core as core
for module in pkgutil.walk_packages(core.__path__, core.__name__ + "."):
    __import__(module.name)
"""
    env = os.environ.copy()
    env["PYTHONPATH"] = str(repo_root)
    result = subprocess.run(
        [sys.executable, "-c", script], cwd=repo_root, env=env, capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
