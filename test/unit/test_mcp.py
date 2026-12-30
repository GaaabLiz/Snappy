import asyncio
from socket import AF_INET, SOCK_STREAM, socket
from time import monotonic, sleep

import httpx
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from snappy.core.mcp import CatalogueContext, CatalogueReader
from snappy.core.mcp.audit import McpStore
from snappy.core.mcp.server import McpHttpServer
from snappy.core.snap import SnapshotCatalogue, SnapshotSettings


def _reader(tmp_path, *, include_second=False):
    source = tmp_path / "source"
    source.mkdir()
    (source / "notes.txt").write_text("match one\nmatch two\nthird line\n", encoding="utf-8")
    settings = SnapshotSettings()
    catalogue = SnapshotCatalogue(tmp_path / "catalogue", settings)
    snapshot = catalogue.create_snapshot(
        snap_id="demo", name="Example", directory_paths=[source], data={"category": "test"}
    )
    snapshots = [snapshot]
    if include_second:
        second_source = tmp_path / "second-source"
        second_source.mkdir()
        (second_source / "records.txt").write_text("match production\n", encoding="utf-8")
        snapshots.append(
            catalogue.create_snapshot(
                snap_id="demo-two",
                name="Production",
                directory_paths=[second_source],
                data={"category": "production"},
            )
        )
    reader = CatalogueReader()
    reader.update(
        CatalogueContext(
            catalogue.path_catalogue, settings, None, tuple(snapshots), ("broken",), 0.1, 200
        )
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

    by_name = reader.search("notes", "text", "name", ["demo"], 0, 10)
    assert by_name["matches"][0]["relative_path"].endswith("/notes.txt")
    regex_matches = reader.search("match (one|two)", "regex", "content", ["demo"], 0, 10)
    assert [item["line"] for item in regex_matches["matches"]] == [1, 2]
    with pytest.raises(ValueError, match="non-empty"):
        reader.search("  ", "text", "content", [], 0, 10)
    with pytest.raises(ValueError, match="unavailable"):
        reader.search("match", "text", "content", ["unknown"], 0, 10)


def test_catalogue_reader_rejects_calls_before_it_has_an_active_catalogue():
    reader = CatalogueReader()
    with pytest.raises(ValueError, match="not ready"):
        reader.list_snapshots(0, 10)
    with pytest.raises(ValueError, match="not ready"):
        reader.get_snapshot("demo")
    with pytest.raises(ValueError, match="not ready"):
        reader.search("query", "text", "content", [], 0, 10)


def test_authenticated_mcp_round_trip_records_only_tool_metadata(tmp_path):
    reader = _reader(tmp_path, include_second=True)
    store = McpStore(tmp_path / "audit.db")
    token = store.issue("test-client")
    with socket(AF_INET, SOCK_STREAM) as listener:
        try:
            listener.bind(("127.0.0.1", 0))
        except PermissionError as error:
            pytest.skip(f"The test environment forbids loopback sockets: {error}")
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
                unauthenticated = await client.post(url)
                assert unauthenticated.status_code == 401
                assert unauthenticated.headers["www-authenticate"] == "Bearer"
                invalid_token = await client.post(url, headers={"Authorization": "Bearer invalid"})
                assert invalid_token.status_code == 401
                async with httpx.AsyncClient(headers=headers) as authenticated:
                    assert (await authenticated.get(url)).status_code == 406
                    assert (await authenticated.post(f"{url}/unknown", json={})).status_code == 404
                    async with streamable_http_client(url, http_client=authenticated) as streams:
                        async with ClientSession(*streams[:2]) as session:
                            await session.initialize()
                            tools = await session.list_tools()
                            exposed = {tool.name: tool for tool in tools.tools}
                            assert set(exposed) == {
                                "list_snapshots",
                                "get_snapshot",
                                "search_snapshots",
                            }
                            assert all(tool.annotations.readOnlyHint for tool in exposed.values())
                            assert all(
                                not tool.annotations.destructiveHint for tool in exposed.values()
                            )

                            response = await session.call_tool(
                                "list_snapshots", {"offset": 0, "limit": 1}
                            )
                            assert not response.isError, response.content
                            first_page = response.structuredContent
                            assert first_page["total"] == 2
                            assert first_page["partial"] is True
                            assert first_page["unreadable_snapshot_ids"] == ["broken"]
                            assert first_page["snapshots"][0]["id"] == "demo"
                            assert first_page["next_offset"] == 1
                            response = await session.call_tool(
                                "list_snapshots", {"offset": first_page["next_offset"], "limit": 1}
                            )
                            assert not response.isError, response.content
                            assert response.structuredContent["snapshots"][0]["id"] == "demo-two"
                            assert response.structuredContent["next_offset"] is None
                            assert (await session.call_tool("list_snapshots", {"limit": 0})).isError

                            response = await session.call_tool(
                                "get_snapshot", {"snapshot_id": "demo"}
                            )
                            assert not response.isError, response.content
                            assert response.structuredContent["name"] == "Example"
                            assert response.structuredContent["custom_fields"] == {
                                "category": "test"
                            }
                            assert response.structuredContent["folders"][0]["stored_name"]
                            assert (
                                await session.call_tool("get_snapshot", {"snapshot_id": "broken"})
                            ).isError
                            assert (
                                await session.call_tool("get_snapshot", {"snapshot_id": "missing"})
                            ).isError

                            response = await session.call_tool(
                                "search_snapshots",
                                {"query": "match", "snapshot_ids": ["demo"], "limit": 1},
                            )
                            assert not response.isError, response.content
                            first_match_page = response.structuredContent
                            assert first_match_page["matches"][0]["preview"] == "match one"
                            assert first_match_page["next_offset"] == 1
                            response = await session.call_tool(
                                "search_snapshots",
                                {
                                    "query": "match",
                                    "snapshot_ids": ["demo"],
                                    "offset": first_match_page["next_offset"],
                                    "limit": 1,
                                },
                            )
                            assert not response.isError, response.content
                            assert response.structuredContent["matches"][0]["line"] == 2
                            assert response.structuredContent["next_offset"] is None

                            response = await session.call_tool(
                                "search_snapshots",
                                {
                                    "query": "match (one|two)",
                                    "mode": "regex",
                                    "snapshot_ids": ["demo"],
                                },
                            )
                            assert not response.isError, response.content
                            assert len(response.structuredContent["matches"]) == 2
                            response = await session.call_tool(
                                "search_snapshots",
                                {
                                    "query": "records",
                                    "target": "name",
                                    "snapshot_ids": ["demo-two"],
                                },
                            )
                            assert not response.isError, response.content
                            assert response.structuredContent["matches"][0][
                                "relative_path"
                            ].endswith("records.txt")

                            response = await session.call_tool(
                                "search_snapshots", {"query": "match", "limit": 2}
                            )
                            assert not response.isError, response.content
                            assert response.structuredContent["partial"] is True
                            assert response.structuredContent["issues"] == [
                                {"snapshot_id": "broken", "reason": "unreadable"}
                            ]
                            assert (
                                await session.call_tool(
                                    "search_snapshots", {"query": "(", "mode": "regex"}
                                )
                            ).isError
                            assert (
                                await session.call_tool(
                                    "search_snapshots",
                                    {"query": "match", "snapshot_ids": ["missing"]},
                                )
                            ).isError
                store.revoke("test-client")
                assert (await client.post(url, headers=headers)).status_code == 401

        asyncio.run(run())
        rows = store.requests()
        history = {(row[2], row[3]) for row in rows}
        assert {tool for tool, _ in history} == {
            "list_snapshots",
            "get_snapshot",
            "search_snapshots",
        }
        assert ("list_snapshots", "partial") in history
        assert ("get_snapshot", "completed") in history
        assert ("get_snapshot", "failed") in history
        assert ("search_snapshots", "completed") in history
        assert ("search_snapshots", "partial") in history
        assert ("search_snapshots", "failed") in history
        assert token.encode() not in store.path.read_bytes()
        assert b"match one" not in store.path.read_bytes()
    finally:
        server.stop()
        deadline = monotonic() + 5
        while server.active and monotonic() < deadline:
            sleep(0.01)
        assert not server.active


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
    from snappy.view.settings.page import WidgetSettings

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
        if group.titleLabel.text() == "MCP server"
    )
    assert len({card.height() for card in group.findChildren(SettingCard)}) == 1
    view = controller.view
    view.show_server("ready", "http://127.0.0.1:8765/mcp")
    copy = view.server_card.copy_button
    assert copy.accessibleName()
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


def test_mcp_model_emits_server_info_once_when_disabled(monkeypatch):
    from PySide6.QtCore import QObject

    from snappy.application.app import AppSettings, app_settings
    from snappy.model.mcp import McpModel

    monkeypatch.setattr(
        app_settings, "get", lambda setting: False if setting is AppSettings.mcp_enabled else 8765
    )
    model = McpModel()
    assert isinstance(model, QObject)
    changes = []
    model.server_changed.connect(lambda status, url: changes.append((status, url)))

    model.poll()
    model.poll()

    assert len(changes) == 1
    assert changes[0][0] == "disabled"


def test_page_skips_matches_across_snapshots_without_expanding_limit(tmp_path, monkeypatch):
    reader = _reader(tmp_path, include_second=True)
    calls = []
    search = SnapshotCatalogue.search_snapshot

    def track(self, snapshot_id, params, **kwargs):
        calls.append((params.result_offset, params.max_results))
        return search(self, snapshot_id, params, **kwargs)

    monkeypatch.setattr(SnapshotCatalogue, "search_snapshot", track)
    page = reader.search("match", "text", "content", [], 2, 1)
    assert [item["preview"] for item in page["matches"]] == ["match production"]
    assert calls == [(2, 2), (0, 2)]
    assert reader.search("match", "text", "content", [], 10000, 1)["matches"] == []
    assert calls[-2:] == [(10000, 2), (9998, 2)]


def test_search_limit_can_change_while_busy(monkeypatch):
    reader = CatalogueReader()

    def search():
        return reader.search("match", "text", "content", [], 0, 1)

    def nested(*args):
        with pytest.raises(ValueError, match="Another MCP search"):
            search()
        reader.set_search_limit(2)
        monkeypatch.setattr(reader, "_search", lambda *_: {"matches": []})
        return search()

    monkeypatch.setattr(reader, "_search", nested)
    assert search() == {"matches": []}
    reader.set_search_limit(1)
    assert search() == {"matches": []}
