import asyncio
from socket import AF_INET, SOCK_STREAM, socket
from time import monotonic, sleep

import httpx
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from pylizlib.core.os.snap import SnapshotCatalogue, SnapshotSettings

from snappy.model.mcp.audit import McpStore
from snappy.model.mcp.catalogue import CatalogueContext, CatalogueReader
from snappy.model.mcp.server import McpHttpServer


def _reader(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "notes.txt").write_text("match one\nmatch two\nthird line\n", encoding="utf-8")
    settings = SnapshotSettings()
    catalogue = SnapshotCatalogue(tmp_path / "catalogue", settings)
    snapshot = catalogue.create_snapshot(
        snap_id="demo", name="Example", directory_paths=[source], data={"category": "test"}
    )
    reader = CatalogueReader()
    reader.update(
        CatalogueContext(catalogue.path_catalogue, settings, (snapshot,), ("broken",), 0.1, 200)
    )
    return reader


def test_catalogue_search_reuses_pylizlib_and_reports_partial_coverage(tmp_path):
    reader = _reader(tmp_path)
    assert reader.list_snapshots(0, 10)["unreadable_snapshot_ids"] == ["broken"]
    assert reader.get_snapshot("demo")["custom_fields"] == {"category": "test"}
    with pytest.raises(ValueError, match="metadata could not be loaded"):
        reader.get_snapshot("broken")
    first = reader.search("match", "text", "content", [], 0, 1)
    assert first["partial"]
    assert first["next_offset"] == 1
    assert first["matches"][0]["preview"] == "match one"
    second = reader.search("match", "text", "content", ["demo"], first["next_offset"], 1)
    assert not second["partial"]
    assert second["next_offset"] is None
    assert second["matches"][0]["line"] == 2
    assert second["matches"][0]["relative_path"].endswith("/notes.txt")
    with pytest.raises(ValueError, match="Invalid regular expression"):
        reader.search("(", "regex", "content", [], 0, 10)


def test_authenticated_mcp_round_trip_records_only_tool_metadata(tmp_path):
    reader = _reader(tmp_path)
    store = McpStore(tmp_path / "audit.db")
    token = store.issue("test-client")
    with socket(AF_INET, SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    server = McpHttpServer(reader, store)
    server.start(port)
    try:
        deadline = monotonic() + 5
        while not server.ready and server.active and monotonic() < deadline:
            sleep(0.01)
        assert server.ready
        url = f"http://127.0.0.1:{port}/mcp"
        headers = {"Authorization": f"Bearer {token}"}

        async def run():
            async with httpx.AsyncClient() as client:
                assert (await client.post(url)).status_code == 401
                async with httpx.AsyncClient(headers=headers) as authenticated:
                    async with streamable_http_client(url, http_client=authenticated) as streams:
                        async with ClientSession(*streams[:2]) as session:
                            await session.initialize()
                            tools = await session.list_tools()
                            assert {tool.name for tool in tools.tools} == {
                                "list_snapshots",
                                "get_snapshot",
                                "search_snapshots",
                            }
                            response = await session.call_tool(
                                "get_snapshot", {"snapshot_id": "demo"}
                            )
                            assert not response.isError, response.content
                            assert response.structuredContent["name"] == "Example"
                            response = await session.call_tool(
                                "search_snapshots", {"query": "match", "snapshot_ids": ["demo"]}
                            )
                            assert not response.isError, response.content
                            assert len(response.structuredContent["matches"]) == 2
                store.revoke("test-client")
                assert (await client.post(url, headers=headers)).status_code == 401

        asyncio.run(run())
        rows = store.requests()
        assert [(row[1], row[2], row[3]) for row in rows] == [
            ("test-client", "search_snapshots", "completed"),
            ("test-client", "get_snapshot", "completed"),
        ]
        assert token.encode() not in store.path.read_bytes()
        assert b"match one" not in store.path.read_bytes()
    finally:
        server.stop()
        deadline = monotonic() + 5
        while server.active and monotonic() < deadline:
            sleep(0.01)


def test_mcp_settings_group_and_history_view(qtbot):
    from PySide6.QtWidgets import QApplication, QWidget
    from qfluentwidgets import (
        SettingCard,
        SettingCardGroup,
        SwitchSettingCard,
        TextEdit,
        ToolButton,
    )

    from snappy.controller.mcp import McpController
    from snappy.view.mcp import McpToolCard
    from snappy.view.setting import WidgetSettings

    dashboard = QWidget()
    settings = WidgetSettings(dashboard)
    controller = McpController(dashboard)
    qtbot.addWidget(dashboard)
    qtbot.addWidget(controller.view)
    settings.mcp_controller = controller
    assert any("MCP" in card.titleLabel.text() for card in settings.findChildren(SwitchSettingCard))
    controller.view.show_requests(
        [("2026-01-01T10:00:00+00:00", "agent", "list_snapshots", "completed", 8)]
    )
    table = controller.view.table
    assert table.rowCount() == 1
    assert table.item(0, 2).text() == "list_snapshots"

    group = next(
        group
        for group in settings.findChildren(SettingCardGroup)
        if group.titleLabel.text() == "MCP"
    )
    assert len({card.height() for card in group.findChildren(SettingCard)}) == 1
    view = controller.view
    view.show_server("ready", "http://127.0.0.1:8765/mcp")
    copy = next(
        button
        for button in view.findChildren(ToolButton)
        if button.accessibleName() == "Copy endpoint"
    )
    copy.click()
    assert QApplication.clipboard().text() == "http://127.0.0.1:8765/mcp"
    view.tabs.setCurrentItem("tools")
    cards = view.pages.currentWidget().findChildren(McpToolCard)
    assert len(cards) == 3
    toggle = cards[0].findChild(ToolButton)
    schema = cards[0].findChild(TextEdit)
    assert schema.parentWidget().isHidden()
    toggle.click()
    assert not schema.parentWidget().isHidden()
    assert "offset" in schema.toPlainText()
