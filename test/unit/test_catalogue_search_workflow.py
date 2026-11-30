"""Exercise search results and catalogue-wait cancellation with Qt workers."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace

import pytest
from pylizlib.core.os.snap import QueryType, SearchTarget, Snapshot, SnapshotCatalogue
from pylizlib.core.os.snap.storage.coordination import catalogue_access
from PySide6.QtCore import QThread

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.model.catalogue_searcher import CatalogueSearcherModel


@pytest.fixture
def search_workspace():
    """Use a local project directory for snapshot sources and captures."""
    project = Path(__file__).resolve().parents[2]
    with TemporaryDirectory(prefix=".search-workflow-", dir=project) as folder:
        root = Path(folder)
        yield root, SnapshotCatalogue(root / "catalogue")


def test_search_keeps_results_when_other_snapshots_hit_limits_or_fail(
    qtbot, monkeypatch, search_workspace
):
    root, catalogue = search_workspace
    first_dir, second_dir = root / "first", root / "second"
    first_dir.mkdir()
    second_dir.mkdir()
    (first_dir / "config.txt").write_text("needle one\nneedle two\n", encoding="utf-8")
    (second_dir / "config.txt").write_text("needle three\n", encoding="utf-8")
    first = catalogue.create_snapshot(snap_id="first", name="Shared", directory_paths=[first_dir])
    second = catalogue.create_snapshot(
        snap_id="second", name="Shared", directory_paths=[second_dir]
    )
    missing = Snapshot("missing", "Unavailable", "")
    get_setting = app_settings.get

    def get_search_setting(key):
        return 1 if key is AppSettings.search_max_results else get_setting(key)

    monkeypatch.setattr(app_settings, "get", get_search_setting)
    dashboard = SimpleNamespace(operation_active=False)
    model = CatalogueSearcherModel(catalogue, dashboard)
    snapshots = [first, second, missing]
    assert model.set_snapshots(snapshots)
    completions = []

    def record(outcome):
        completions.append(
            (outcome, model.is_search_active, dashboard.operation_active, QThread.currentThread())
        )

    model.signal_search_finished.connect(record)
    with qtbot.waitSignal(model.signal_search_finished, timeout=5000):
        assert model.search("needle", QueryType.TEXT, SearchTarget.FILE_CONTENT, [".txt"])
        assert dashboard.operation_active
        assert not model.set_snapshots([second])

    ((outcome, search_active, dashboard_active, thread),) = completions
    assert not search_active and not dashboard_active
    assert thread == model.thread()
    assert not outcome.cancelled
    assert outcome.limited == [("Shared", tr("More matches were found than can be displayed."))]
    assert len(outcome.failures) == 1 and outcome.failures[0][0] == "Unavailable"
    assert "missing" in outcome.failures[0][1]
    tree = model.tree_model_manager.model
    assert [tree.item(i).text() for i in range(tree.rowCount())] == [
        "Shared [first] (1)",
        "Shared [second] (1)",
    ]
    matches = model.get_results_for_snapshot("first")
    assert len(matches) == 1 and matches[0].line_number == 1
    matches.clear()
    assert len(model.get_results_for_snapshot("first")) == 1

    model.remove_snapshot(0)
    assert tree.rowCount() == 1 and tree.item(0).text() == "Shared (1)"
    assert model.set_snapshots([second])
    assert tree.rowCount() == 0
    assert model.get_results_for_snapshot("second") == []


def test_search_releases_dashboard_after_cancelled_catalogue_wait(qtbot, search_workspace):
    _, catalogue = search_workspace
    snapshot = catalogue.create_snapshot(snap_id="waiting", name="Waiting", directory_paths=[])
    dashboard = SimpleNamespace(operation_active=False)
    model = CatalogueSearcherModel(catalogue, dashboard)
    assert model.set_snapshots([snapshot])
    entered, release = Event(), Event()
    messages = []
    model.signal_status_card_update.connect(lambda message, *_: messages.append(message))

    def hold_catalogue():
        with catalogue_access(catalogue.path_catalogue):
            entered.set()
            assert release.wait(10)

    with ThreadPoolExecutor(max_workers=1) as executor:
        holder = executor.submit(hold_catalogue)
        try:
            assert entered.wait(5)
            assert model.search("needle", QueryType.TEXT, SearchTarget.FILE_CONTENT, [])
            qtbot.waitUntil(lambda: tr("Waiting for the catalogue...") in messages)
            with qtbot.waitSignal(model.signal_search_finished, timeout=5000) as finished:
                model.stop_search()
                assert model.is_search_active and dashboard.operation_active

            (outcome,) = finished.args
            assert outcome.cancelled and not outcome.failures
            assert not model.is_search_active and not dashboard.operation_active
            assert not holder.done()
        finally:
            release.set()
            model.runner.thread_pool.waitForDone(5000)
        holder.result(timeout=5)
