"""Shared local catalogue fixtures for GUI end-to-end workflows."""

import sys
from types import SimpleNamespace

import pytest
from pylizlib.core.os.snap import SnapshotCatalogue, SnapshotSettings
from PySide6.QtWidgets import QApplication


@pytest.fixture(autouse=True)
def require_native_e2e_screen(qtbot):
    """Skip before test fixtures construct frameless windows without a macOS screen."""
    if sys.platform != "darwin":
        return

    app = QApplication.instance()
    if app and (app.platformName() != "cocoa" or not app.screens()):
        pytest.skip(
            "E2E GUI tests require a native macOS screen; this test environment is headless."
        )


@pytest.fixture
def local_snapshot_workspace(tmp_path):
    """Create a real catalogue with nested and custom-extension files."""
    source = tmp_path / "source"
    config_directory = source / "config"
    config_directory.mkdir(parents=True)
    config_file = config_directory / "settings.ini"
    config_file.write_text("Mode = Safe\nNeedle in config\n", encoding="utf-8")
    markdown_file = source / "notes.md"
    markdown_file.write_text("needle in markdown\n", encoding="utf-8")

    backup_path = tmp_path / "backups"
    catalogue = SnapshotCatalogue(tmp_path / "catalogue", SnapshotSettings(backup_path=backup_path))
    snapshot = catalogue.create_snapshot(
        snap_id="e2e-snapshot",
        name="E2E snapshot",
        directory_paths=[source],
    )

    return SimpleNamespace(
        root=tmp_path,
        source=source,
        config_file=config_file,
        markdown_file=markdown_file,
        backup_path=backup_path,
        catalogue=catalogue,
        snapshot=snapshot,
    )


@pytest.fixture
def dashboard_catalogue(local_snapshot_workspace):
    """Use the default local catalogue unless a workflow overrides this fixture."""
    return local_snapshot_workspace.catalogue


@pytest.fixture
def running_dashboard(qtbot, monkeypatch, dashboard_catalogue):
    """Start Snappy against the fixture catalogue and stop its worker pools."""
    from snappy.application.app import AppSettings, app_settings
    from snappy.controller.dashboard import DashboardController

    previous_path = app_settings.get(AppSettings.catalogue_path)
    app_settings.set(
        AppSettings.catalogue_path,
        str(dashboard_catalogue.path_catalogue),
    )

    # These workflows do not exercise MCP; keep the tests independent of its listener.
    monkeypatch.setattr(
        "snappy.controller.dashboard.UiUtils.show_message", lambda *_args, **_kwargs: None
    )
    import snappy.model.catalogue_searcher as searcher_model_module

    history_model = searcher_model_module.SearchHistoryModel
    monkeypatch.setattr(
        searcher_model_module,
        "SearchHistoryModel",
        lambda: history_model(dashboard_catalogue.path_catalogue.parent / "SearchHistory.db"),
    )
    dashboard = DashboardController(dashboard_catalogue)
    monkeypatch.setattr(dashboard.mcp, "start", lambda: None)
    qtbot.addWidget(dashboard.view)

    try:
        with qtbot.waitSignal(dashboard.model.signal_on_update_complete, timeout=10000):
            dashboard.start()
        yield dashboard
    finally:
        dashboard.searcher.model.runner.thread_pool.waitForDone(10000)
        dashboard.model.runner.thread_pool.waitForDone(10000)
        app_settings.set(AppSettings.catalogue_path, previous_path)
