"""Verify MCP installation uses QT and the real catalogue installation workflow."""

import asyncio
from concurrent.futures import ThreadPoolExecutor

import pytest
from mcp.server.fastmcp.exceptions import ToolError
from pylizlib.qt.domain.view import UiWidgetMode
from PySide6.QtWidgets import QWidget

from snappy.controller.catalogue import CatalogueController
from snappy.controller.dashboard import DashboardController
from snappy.controller.mcp import McpController
from snappy.core.mcp.audit import McpStore
from snappy.core.mcp.protocol import client_scope, create_protocol
from snappy.core.snap import SnapshotCatalogue, SnapshotOperationPhase, SnapshotSettings
from snappy.model.dashboard import DashboardModel, SnappyData


@pytest.mark.parametrize("decision", ["cancel", "install", "change_catalogue"])
def test_install_snapshot_tool_uses_catalogue_confirmation_worker_and_refresh(
    qtbot, tmp_path, monkeypatch, decision
):
    target = tmp_path / "target"
    target.mkdir()
    content = target / "settings.txt"
    content.write_text("captured", encoding="utf-8")
    backup_path = tmp_path / "backups"
    catalogue = SnapshotCatalogue(
        tmp_path / "catalogue", SnapshotSettings(backup_path=backup_path, backup_pre_install=True)
    )
    snapshot = catalogue.create_snapshot(snap_id="demo", name="Example", directory_paths=[target])
    content.write_text("local edits", encoding="utf-8")

    dashboard = DashboardController.__new__(DashboardController)
    dashboard.model = model = DashboardModel(catalogue)
    dashboard.catalogue = CatalogueController(model)
    dashboard._setup_script_install_queue()
    window = QWidget()
    qtbot.addWidget(window)
    dashboard.mcp = McpController(window, install=dashboard._install_mcp_snapshot)
    dashboard.mcp.bind_operation_feedback(model)
    qtbot.addWidget(dashboard.catalogue.view)
    qtbot.addWidget(dashboard.mcp.view)
    dashboard._operation_views = (dashboard.catalogue.view, dashboard.mcp.view)
    dashboard.mcp.update_catalogue(catalogue, SnappyData(snapshots=[snapshot]))
    model.signal_on_updated_data_available.connect(
        lambda data: dashboard.mcp.update_catalogue(catalogue, data)
    )
    model.signal_on_update_started.connect(dashboard._DashboardController__handle_update_started)
    model.signal_on_update_complete.connect(dashboard._DashboardController__handle_update_complete)
    model.signal_on_operation_update.connect(
        dashboard._DashboardController__handle_operation_update
    )
    progress = []
    states = []
    model.signal_on_operation_update.connect(progress.append)
    original_state = dashboard.mcp.view.set_state

    def track_state(state):
        original_state(state)
        states.append(state)

    monkeypatch.setattr(dashboard.mcp.view, "set_state", track_state)
    reader = dashboard.mcp.model._reader
    active_operations = []
    model.signal_on_operation_update.connect(
        lambda _: active_operations.extend(reader.get_active_operations()["operations"])
    )
    store = McpStore(tmp_path / "audit.db")
    protocol = create_protocol(reader, store, 8765)

    def call():
        with client_scope("client"):
            return asyncio.run(protocol.call_tool("install_snapshot", {"snapshot_id": "demo"}))

    with ThreadPoolExecutor(max_workers=2) as worker:

        def confirm(_view, title, _description, _button, sections):
            assert title == "Install snapshot"
            assert sections[1].entries == [target]
            assert content.read_text(encoding="utf-8") == "local edits"
            competing = worker.submit(reader.install_snapshot, "demo")
            with pytest.raises(ValueError, match="already in progress"):
                competing.result(timeout=2)
            if decision == "change_catalogue":
                dashboard.mcp.clear_catalogue()
            return decision != "cancel"

        monkeypatch.setattr(dashboard.catalogue, "confirm", confirm)
        outcome = worker.submit(call)
        try:
            qtbot.waitUntil(outcome.done, timeout=10000)
            if decision == "change_catalogue":
                with pytest.raises(ToolError, match="active catalogue changed"):
                    outcome.result()
            else:
                _, result = outcome.result()
        finally:
            dashboard.mcp._installation.close()

    assert UiWidgetMode.UPDATING in states
    assert states[-1] == UiWidgetMode.DISPLAYING
    assert not dashboard.catalogue.installation.active
    assert not model.operation_active
    assert reader.get_active_operations() == {"operations": []}
    if decision == "install":
        assert result == {"snapshot_id": "demo", "status": "installed"}
        assert any(
            item["phase"] == "copying" and item["progress"] is not None
            for item in active_operations
        )
        assert content.read_text(encoding="utf-8") == "captured"
        assert len(list(backup_path.glob("*.zip"))) == 1
        assert reader.get_snapshot("demo")["last_installed_at"] is not None
        assert any(
            update.phase is SnapshotOperationPhase.COPYING and update.progress is not None
            for update in progress
        )
        assert store.requests()[0][2:4] == ("install_snapshot", "completed")
    else:
        assert content.read_text(encoding="utf-8") == "local edits"
        assert not list(backup_path.glob("*.zip"))
        if decision == "cancel":
            assert result == {"snapshot_id": "demo", "status": "cancelled"}
            assert store.requests()[0][2:4] == ("install_snapshot", "cancelled")
        else:
            assert store.requests()[0][2:4] == ("install_snapshot", "failed")


def test_refresh_catalogue_publishes_new_metadata_before_returning(qtbot, tmp_path):
    catalogue = SnapshotCatalogue(tmp_path / "catalogue")
    dashboard = DashboardModel(catalogue)
    window = QWidget()
    qtbot.addWidget(window)
    controller = McpController(window)
    qtbot.addWidget(controller.view)
    controller.bind_operation_feedback(dashboard)
    dashboard.signal_on_updated_data_available.connect(
        lambda data: controller.update_catalogue(catalogue, data)
    )
    controller.update_catalogue(catalogue, SnappyData())
    catalogue.create_snapshot(snap_id="new", name="New snapshot", directory_paths=[])
    reader = controller.model._reader
    assert reader.list_snapshots(0, 10)["total"] == 0

    with ThreadPoolExecutor() as worker:
        result = worker.submit(reader.refresh_catalogue)
        try:
            qtbot.waitUntil(result.done, timeout=10000)
            assert result.result()["status"] == "refreshed"
            assert reader.list_snapshots(0, 10)["snapshots"][0]["id"] == "new"
        finally:
            controller.model.close()
