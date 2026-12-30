import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from socket import AF_INET, SOCK_STREAM, socket
from time import monotonic, sleep

import httpx
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from snappy.core.mcp import CatalogueContext, CatalogueReader
from snappy.core.mcp.audit import McpStore
from snappy.core.mcp.server import McpHttpServer
from snappy.core.snap import (
    BackupType,
    SnapshotBackupInfo,
    SnapshotCatalogue,
    SnapshotManager,
    SnapshotSettings,
)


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
    snapshot.os_created = "Windows"
    snapshot.tags = ["Lavoro", "Urgente"]
    snapshot.date_modified = datetime(2026, 12, 31, 23, 59)
    if include_second:
        snapshots[1].os_created = "Windows"
        snapshots[1].tags = ["Lavoro"]
    backups = ()
    if include_second:
        backups = (
            SnapshotBackupInfo(
                tmp_path / "latest.zip",
                "latest.zip",
                "demo",
                BackupType.SNAPSHOT_DIRECTORY,
                "",
                datetime(2026, 12, 31),
                False,
            ),
            SnapshotBackupInfo(
                tmp_path / "export.zip",
                "export.zip",
                "demo",
                BackupType.SNAPSHOT_DIRECTORY,
                "",
                datetime(2026, 12, 30),
                True,
            ),
            SnapshotBackupInfo(
                tmp_path / "older.zip",
                "older.zip",
                "archived-snapshot",
                BackupType.ASSOCIATED_DIRECTORIES,
                "",
                datetime(2026, 12, 1),
                False,
            ),
        )
        snapshots[1].tags = ["lavoro"]
    reader = CatalogueReader()
    reader.update(
        CatalogueContext.capture(
            catalogue, snapshots, [tmp_path / "broken"],
            regex_timeout=0.1, max_results=200, backups=backups,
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


def test_snapshot_file_listing_is_paginated_and_uses_the_catalogue_gate(tmp_path):
    reader = _reader(tmp_path)
    catalogue = SnapshotCatalogue(tmp_path / "catalogue")
    stored_name = reader.get_snapshot("demo")["folders"][0]["stored_name"]
    stored = catalogue.path_catalogue / "demo" / stored_name
    (stored / "empty").mkdir()

    first = reader.list_snapshot_files("demo", 0, 2)
    assert first == {
        "snapshot_id": "demo",
        "entries": [
            {"relative_path": stored_name, "type": "directory"},
            {"relative_path": f"{stored_name}/empty", "type": "directory"},
        ],
        "total": 3,
        "next_offset": 2,
    }
    second = reader.list_snapshot_files("demo", first["next_offset"], 2)
    assert second["entries"] == [
        {"relative_path": f"{stored_name}/notes.txt", "type": "file"}
    ]
    assert second["next_offset"] is None
    assert reader.list_snapshot_files("demo", 3, 2)["entries"] == []

    with ThreadPoolExecutor() as worker, catalogue._access(write=True):
        blocked = worker.submit(reader.list_snapshot_files, "demo", 0, 2)
        with pytest.raises(ValueError, match="catalogue is busy"):
            blocked.result(timeout=5)
    assert reader.list_snapshot_files("demo", 0, 2) == first

    (stored / "outside").symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(ValueError, match="unsafe path"):
        reader.list_snapshot_files("demo", 0, 2)


def test_compare_snapshot_reads_backups_with_catalogue_lock(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "notes.txt").write_text("before\n", encoding="utf-8")
    (source / "removed.txt").touch()
    (source / "binary.dat").write_bytes(b"\x00\xff")
    settings = SnapshotSettings(backup_path=tmp_path / "backups")
    catalogue = SnapshotCatalogue(tmp_path / "catalogue", settings)
    snapshot = catalogue.create_snapshot(snap_id="demo", name="Example", directory_paths=[source])
    catalogue.export_snapshot(snapshot.id, settings.backup_path)
    before = next(settings.backup_path.iterdir()).name
    (source / "notes.txt").write_text("after!\n", encoding="utf-8")
    (source / "removed.txt").unlink()
    (source / "added.txt").touch()
    (source / "binary.dat").write_bytes(b"\x00\xfe")
    manager = SnapshotManager(snapshot, catalogue.path_catalogue, settings)
    after = manager.create_backup(
        settings.backup_path, "after", BackupType.ASSOCIATED_DIRECTORIES
    ).name

    reader = CatalogueReader()
    reader.update(
        CatalogueContext.capture(catalogue, [snapshot], [], regex_timeout=0.1, max_results=200)
    )
    first = reader.compare_snapshot(before, after, False, 0, 2)
    assert first["counts"] == {"added": 1, "removed": 1, "modified": 2}
    assert first["next_offset"] == 2
    assert [(entry["relative_path"], entry["type"]) for entry in first["changes"]] == [
        ("added.txt", "added"),
        ("binary.dat", "modified"),
    ]
    assert "diff" not in first["changes"][1]
    second = reader.compare_snapshot(before, after, True, 2, 2)
    assert second["next_offset"] is None
    changed, removed = second["changes"]
    assert changed["relative_path"] == "notes.txt"
    assert changed["diff_status"] == "text"
    assert "-before\n+after!\n" in changed["diff"]
    assert removed["type"] == "removed"
    binary = reader.compare_snapshot(before, after, True, 1, 1)["changes"][0]
    assert binary["diff_status"] == "binary"
    assert reader.compare_snapshot(before, before, False, 0, 2)["changes"] == []
    with pytest.raises(ValueError):
        reader.compare_snapshot("../outside.zip", after, False, 0, 2)

    with ThreadPoolExecutor() as worker, catalogue._access(write=True):
        blocked = worker.submit(reader.compare_snapshot, before, after, False, 0, 2)
        with pytest.raises(ValueError, match="catalogue is busy"):
            blocked.result(timeout=5)


def test_snapshot_backup_listing_marks_unavailable_inventory(tmp_path):
    reader = CatalogueReader()
    reader.update(CatalogueContext(tmp_path, SnapshotSettings(), None, (), (), 0.1, 200))
    assert reader.list_snapshot_backups("demo", 0, 50) == {
        "snapshot_id": "demo",
        "backups": [],
        "total": None,
        "next_offset": None,
        "partial": True,
    }


def test_catalogue_health_distinguishes_live_from_cached_results(tmp_path):
    reader = _reader(tmp_path)
    assert reader.get_health()["live"]["status"] == "ok"
    (tmp_path / "catalogue" / "new-broken").mkdir()

    result = reader.get_health()
    assert result["live"]["status"] == "degraded"
    assert result["live"]["unreadable_snapshot_ids"] == ["new-broken"]
    assert result["last_refresh"]["unreadable_snapshot_ids"] == ["broken"]

    catalogue = SnapshotCatalogue(tmp_path / "catalogue")
    with ThreadPoolExecutor() as worker, catalogue._access(write=True):
        result = worker.submit(reader.get_health).result(timeout=5)
        assert result["live"]["status"] == "busy"
        assert result["partial"] is True

    catalogue.path_catalogue.rename(tmp_path / "moved")
    result = reader.get_health()
    assert result["live"]["status"] == "unavailable"
    assert result["last_refresh"]["readable_snapshot_count"] == 1


def test_snapshot_integrity_checks_the_stored_bytes(tmp_path):
    reader = _reader(tmp_path)
    assert reader.verify_snapshot_integrity("demo")["status"] == "verified"
    folder = reader.get_snapshot("demo")["folders"][0]["stored_name"]
    captured = tmp_path / "catalogue" / "demo" / folder / "notes.txt"
    captured.write_text("changed since capture", encoding="utf-8")
    with pytest.raises(ValueError, match="failed integrity verification"):
        reader.verify_snapshot_integrity("demo")


def test_find_missing_sources_checks_live_local_folders(tmp_path):
    reader = _reader(tmp_path)
    assert reader.find_missing_sources("demo", 0, 10)["issues"] == []
    source = tmp_path / "source"
    source.rename(tmp_path / "moved")
    result = reader.find_missing_sources(None, 0, 10)
    assert result["checked_association_count"] == 1
    assert result["issues"][0]["snapshot_id"] == "demo"
    assert result["issues"][0]["status"] == "missing"
    source.touch()
    assert reader.find_missing_sources("demo", 0, 10)["issues"][0]["status"] == "not_directory"


def test_compare_snapshot_to_source_reports_live_changes(tmp_path):
    reader = _reader(tmp_path)
    source = tmp_path / "source"
    (source / "notes.txt").write_text("current version", encoding="utf-8")
    (source / "new.txt").touch()

    first = reader.compare_snapshot_to_source("demo", 0, 1)
    assert first["counts"] == {"added": 1, "removed": 0, "modified": 1}
    assert first["changes"][0]["relative_path"] == "new.txt"
    assert first["next_offset"] == 1
    second = reader.compare_snapshot_to_source("demo", first["next_offset"], 1)
    assert second["changes"][0]["type"] == "modified"
    assert second["changes"][0]["relative_path"] == "notes.txt"
    assert second["next_offset"] is None

    (source / "notes.txt").unlink()
    result = reader.compare_snapshot_to_source("demo", 0, 10)
    assert result["counts"]["removed"] == 1
    source.rename(tmp_path / "gone")
    result = reader.compare_snapshot_to_source("demo", 0, 10)
    assert result["partial"] is True
    assert result["issues"]
    assert result["changes"] == []


def test_detect_empty_and_unavailable_stored_snapshots(tmp_path):
    reader = _reader(tmp_path, include_second=True)
    root = tmp_path / "catalogue"
    first = reader.get_snapshot("demo")["folders"][0]["stored_name"]
    second = reader.get_snapshot("demo-two")["folders"][0]["stored_name"]
    (root / "demo" / first / "notes.txt").unlink()
    (root / "demo-two" / second).rename(tmp_path / "moved")

    page = reader.find_empty_or_unavailable_snapshots(0, 1)
    assert page["snapshots"] == [{"snapshot_id": "demo", "status": "empty"}]
    assert page["counts"] == {"empty": 1, "unavailable": 1}
    page = reader.find_empty_or_unavailable_snapshots(page["next_offset"], 1)
    item, = page["snapshots"]
    assert item["snapshot_id"] == "demo-two"
    assert item["status"] == "unavailable"
    assert item["reason"] == "missing_content"
    assert page["next_offset"] is None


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
                                "list_tags",
                                "get_snapshot",
                                "get_catalogue_summary",
                                "get_catalogue_health",
                                "get_mcp_activity",
                                "get_active_operations",
                                "refresh_catalogue",
                                "list_snapshot_files",
                                "list_snapshot_backups",
                                "search_snapshot_content",
                                "search_snapshot_metadata",
                                "compare_snapshot",
                                "compare_snapshot_to_source",
                                "install_snapshot",
                                "verify_snapshot_integrity",
                                "find_missing_sources",
                                "find_empty_or_unavailable_snapshots",
                            }
                            for name, tool in exposed.items():
                                is_install = name == "install_snapshot"
                                assert tool.annotations.readOnlyHint is not is_install
                                assert tool.annotations.destructiveHint is is_install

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
                                "list_snapshot_files",
                                {"snapshot_id": "demo", "limit": 1},
                            )
                            assert not response.isError, response.content
                            assert (
                                response.structuredContent["entries"][0]["type"]
                                == "directory"
                            )
                            assert response.structuredContent["next_offset"] == 1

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
                                "search_snapshot_content",
                                {"query": "match", "snapshot_ids": ["demo"], "limit": 1},
                            )
                            assert not response.isError, response.content
                            first_match_page = response.structuredContent
                            assert first_match_page["matches"][0]["preview"] == "match one"
                            assert first_match_page["next_offset"] == 1
                            response = await session.call_tool(
                                "search_snapshot_content",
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
                                "search_snapshot_content",
                                {
                                    "query": "match (one|two)",
                                    "mode": "regex",
                                    "snapshot_ids": ["demo"],
                                },
                            )
                            assert not response.isError, response.content
                            assert len(response.structuredContent["matches"]) == 2
                            response = await session.call_tool(
                                "search_snapshot_content",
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
                                "search_snapshot_content", {"query": "match", "limit": 2}
                            )
                            assert not response.isError, response.content
                            assert response.structuredContent["partial"] is True
                            assert response.structuredContent["issues"] == [
                                {"snapshot_id": "broken", "reason": "unreadable"}
                            ]
                            assert (
                                await session.call_tool(
                                    "search_snapshot_content", {"query": "(", "mode": "regex"}
                                )
                            ).isError
                            assert (
                                await session.call_tool(
                                    "search_snapshot_content",
                                    {"query": "match", "snapshot_ids": ["missing"]},
                                )
                            ).isError

                            backups = await session.call_tool(
                                "list_snapshot_backups", {"snapshot_id": "demo", "limit": 1}
                            )
                            assert not backups.isError, backups.content
                            first = backups.structuredContent
                            assert first["total"] == 2
                            assert first["backups"][0]["filename"] == "latest.zip"
                            assert first["backups"][0]["is_export"] is False
                            assert first["next_offset"] == 1
                            backups = await session.call_tool(
                                "list_snapshot_backups",
                                {"snapshot_id": "demo", "offset": first["next_offset"], "limit": 1},
                            )
                            assert not backups.isError, backups.content
                            second = backups.structuredContent
                            assert second["backups"][0]["filename"] == "export.zip"
                            assert second["backups"][0]["is_export"] is True
                            assert second["next_offset"] is None
                            backups = await session.call_tool(
                                "list_snapshot_backups", {"snapshot_id": "archived-snapshot"}
                            )
                            archived = backups.structuredContent["backups"][0]
                            assert archived["filename"] == "older.zip"

                            summary = await session.call_tool(
                                "get_catalogue_summary", {"tag_limit": 1, "backup_limit": 1}
                            )
                            assert not summary.isError, summary.content
                            assert summary.structuredContent == {
                                "snapshot_count": 2,
                                "unreadable_snapshot_ids": ["broken"],
                                "top_tags": [{"tag": "Lavoro", "snapshot_count": 2}],
                                "backup_count": 2,
                                "recent_backups": [
                                    {
                                        "filename": "latest.zip",
                                        "snapshot_id": "demo",
                                        "backup_type": "snapshot_directory",
                                        "created_at": "2026-12-31T00:00:00",
                                    }
                                ],
                                "partial": True,
                            }

                            filters = {"platform": "windows", "tags": ["lavoro"], "limit": 1}
                            page = await session.call_tool("search_snapshot_metadata", filters)
                            assert not page.isError, page.content
                            assert page.structuredContent["total"] == 2
                            assert page.structuredContent["next_offset"] == 1
                            assert page.structuredContent["partial"] is True
                            page = await session.call_tool(
                                "search_snapshot_metadata",
                                {**filters, "offset": page.structuredContent["next_offset"]},
                            )
                            assert page.structuredContent["snapshots"][0]["id"] == "demo-two"
                            assert page.structuredContent["next_offset"] is None

                            page = await session.call_tool(
                                "search_snapshot_metadata",
                                {
                                    **filters,
                                    "query": "EXAMPLE",
                                    "modified_from": "2026-12-01",
                                    "modified_to": "2026-12-31",
                                },
                            )
                            assert not page.isError, page.content
                            assert [item["id"] for item in page.structuredContent["snapshots"]] == [
                                "demo"
                            ]
                            for extra_filter in (
                                {"tags": ["lav"]},
                                {"tags": ["lavoro", "missing"]},
                                {"platform": "Linux"},
                            ):
                                page = await session.call_tool(
                                    "search_snapshot_metadata", {**filters, **extra_filter}
                                )
                                assert page.structuredContent["total"] == 0
                            page = await session.call_tool(
                                "search_snapshot_metadata",
                                {"modified_from": "2026-12-31", "modified_to": "2026-12-01"},
                            )
                            assert page.isError
                            assert "date range" in page.content[0].text
                            response = await session.call_tool(
                                "compare_snapshot",
                                {"before_backup": "before.zip", "after_backup": "after.zip"},
                            )
                            assert response.isError
                            assert "Configure a backup directory" in response.content[0].text

                            response = await session.call_tool(
                                "install_snapshot", {"snapshot_id": "demo"}
                            )
                            assert response.isError
                            assert "requires the Snappy dashboard" in response.content[0].text
                            tags = await session.call_tool("list_tags", {"limit": 1})
                            assert not tags.isError, tags.content
                            first_tags = tags.structuredContent
                            assert first_tags["tags"] == [{"tag": "Lavoro", "snapshot_count": 2}]
                            assert first_tags["total"] == 2
                            assert first_tags["partial"] is True
                            tags = await session.call_tool(
                                "list_tags", {"offset": first_tags["next_offset"], "limit": 1}
                            )
                            assert tags.structuredContent["tags"] == [
                                {"tag": "Urgente", "snapshot_count": 1}
                            ]
                            assert tags.structuredContent["next_offset"] is None

                            activity = await session.call_tool("get_mcp_activity", {"limit": 1})
                            assert not activity.isError, activity.content
                            report = activity.structuredContent
                            assert report["recent_requests"][0]["tool"] == "list_tags"
                            assert report["recent_requests"][0]["status"] == "partial"
                            assert "client" not in report["recent_requests"][0]
                            assert report["requests_by_tool"]["list_snapshots"] == 2
                            assert "get_mcp_activity" not in report["requests_by_tool"]
                store.revoke("test-client")
                assert (await client.post(url, headers=headers)).status_code == 401

        asyncio.run(run())
        rows = store.requests()
        history = {(row[2], row[3]) for row in rows}
        assert {tool for tool, _ in history} == {
            "list_snapshots",
            "list_tags",
            "get_snapshot",
            "get_catalogue_summary",
            "list_snapshot_files",
            "list_snapshot_backups",
            "search_snapshot_content",
            "search_snapshot_metadata",
            "compare_snapshot",
            "install_snapshot",
            "get_mcp_activity",
        }
        assert ("install_snapshot", "failed") in history
        assert ("list_snapshots", "partial") in history
        assert ("list_snapshot_files", "completed") in history
        assert ("list_snapshot_backups", "completed") in history
        assert ("get_catalogue_summary", "partial") in history
        assert ("get_snapshot", "completed") in history
        assert ("get_snapshot", "failed") in history
        assert ("search_snapshot_metadata", "partial") in history
        assert ("search_snapshot_metadata", "failed") in history
        assert ("search_snapshot_content", "completed") in history
        assert ("search_snapshot_content", "partial") in history
        assert ("search_snapshot_content", "failed") in history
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
    assert len(cards) == 18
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


def test_offline_tool_schemas_match_protocol(tmp_path):
    from snappy.core.mcp.protocol import create_protocol
    from snappy.core.mcp.schemas import TOOL_SCHEMAS

    protocol = create_protocol(CatalogueReader(), McpStore(tmp_path / "audit.db"), 8765)
    tools = asyncio.run(protocol.list_tools())
    assert list(TOOL_SCHEMAS) == [tool.name for tool in tools]
    assert TOOL_SCHEMAS == {tool.name: tool.inputSchema for tool in tools}


def test_disabled_dashboard_does_not_import_mcp_sdk(tmp_path):
    import os
    import subprocess
    import sys
    from textwrap import dedent

    program = dedent("""
        import sys
        from snappy.main import QApplication
        from PySide6.QtWidgets import QWidget
        from snappy.controller.mcp import McpController
        from snappy.view.mcp import McpToolCard

        app = QApplication([])
        parent = QWidget()
        controller = McpController(parent)
        controller.start()
        controller.view.tabs.setCurrentItem("tools")
        assert len(controller.view.findChildren(McpToolCard)) == 18
        assert controller.model.server_info()[0] == "disabled"
        assert not {"mcp", "uvicorn", "snappy.core.mcp.protocol"}.intersection(sys.modules)
    """)
    env = dict(
        os.environ, HOME=str(tmp_path), USERPROFILE=str(tmp_path), QT_QPA_PLATFORM="offscreen"
    )
    subprocess.run([sys.executable, "-c", program], env=env, check=True, timeout=30)


def test_stop_during_startup_releases_listener_and_allows_restart(tmp_path, monkeypatch):
    from threading import Event

    from snappy.core.mcp import server as transport

    entered, resume = Event(), Event()
    create = transport.create_app

    def slow_start(*args):
        entered.set()
        assert resume.wait(5)
        return create(*args)

    monkeypatch.setattr(transport, "create_app", slow_start)
    server = McpHttpServer(CatalogueReader(), McpStore(tmp_path / "audit.db"))
    with socket(AF_INET, SOCK_STREAM) as listener:
        try:
            listener.bind(("127.0.0.1", 0))
        except PermissionError as error:
            pytest.skip(f"The test environment forbids loopback sockets: {error}")
        port = listener.getsockname()[1]
    try:
        server.start(port)
        assert entered.wait(5)
        server.stop()
        resume.set()
        deadline = monotonic() + 5
        while server.active and monotonic() < deadline:
            sleep(0.01)
        assert not server.active and not server.ready
        assert server._server is None
        server.start(port)
        deadline = monotonic() + 5
        while not server.ready and server.active and monotonic() < deadline:
            sleep(0.01)
        assert server.ready
    finally:
        resume.set()
        server.stop()
        deadline = monotonic() + 5
        while server.active and monotonic() < deadline:
            sleep(0.01)
        assert not server.active
