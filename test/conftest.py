import importlib
import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

if sys.platform == "darwin":
    system_temp = Path(tempfile.gettempdir()).resolve(strict=False)
    protected_temp = Path("/var").resolve(strict=False)
    if system_temp == protected_temp or system_temp.is_relative_to(protected_temp):
        # Pyliz rejects paths through macOS's /var symlink for destructive test fixtures.
        os.environ["TMPDIR"] = "/private/tmp"
        tempfile.tempdir = None

temp_home = None


def pytest_configure(config):
    global temp_home
    temp_home = tempfile.mkdtemp(prefix="snappy_test_home_")
    os.environ["HOME"] = temp_home
    os.environ["USERPROFILE"] = temp_home
    os.environ["APPDATA"] = temp_home
    os.environ["LOCALAPPDATA"] = temp_home
    print(f"\n[Pytest] Set fake HOME to: {temp_home}")

    from snappy.model.history import init_action_history_db

    init_action_history_db()


def pytest_unconfigure(config):
    global temp_home
    if temp_home and os.path.exists(temp_home):
        shutil.rmtree(temp_home, ignore_errors=True)


def pytest_runtest_call(item):
    """Skip native-window E2E tests when macOS has no usable WindowServer."""
    if sys.platform != "darwin" or item.path.parent.name != "e2e":
        return

    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app and (app.platformName() != "cocoa" or not app.screens()):
        pytest.skip(
            "E2E GUI tests require a native macOS screen; this test environment is headless."
        )


@pytest.fixture(autouse=True)
def stable_git_fixture_line_endings(monkeypatch):
    """Keep test-created repositories independent of system Git settings."""
    index = int(os.environ.get("GIT_CONFIG_COUNT", "0"))
    monkeypatch.setenv("GIT_CONFIG_COUNT", str(index + 1))
    monkeypatch.setenv(f"GIT_CONFIG_KEY_{index}", "core.autocrlf")
    monkeypatch.setenv(f"GIT_CONFIG_VALUE_{index}", "false")


@pytest.fixture
def fresh_import():
    """Importa un modulo forzando reload e cache pulita."""

    def _import(module_name: str):
        sys.modules.pop(module_name, None)
        return importlib.import_module(module_name)

    return _import
