"""Exercise search results and catalogue-wait cancellation with Qt workers."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace

import pytest
from pylizlib.core.os.snap import (
    QueryType,
    SearchTarget,
    Snapshot,
    SnapshotCatalogue,
    SnapshotSearchReport,
    SnapshotSearchResult,
)
from pylizlib.core.os.snap.storage.coordination import catalogue_access
from PySide6.QtCore import QThread

from snappy.application.app import AppSettings, app_settings
from snappy.application.i18n import tr
from snappy.model.catalogue_searcher import CatalogueSearcherModel
from snappy.model.search_results import SearchResultsTreeModel


@pytest.fixture
def search_workspace():
    """Use a temporary directory for snapshot sources and captures."""
    with TemporaryDirectory(prefix=".search-workflow-") as folder:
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
    # The runner queues completion between snapshots, which can run late on CI.
    with qtbot.waitSignal(model.signal_search_finished, timeout=20000):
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
    run = model.history.runs[0]
    assert run.matches == 2 and run.progress == 100
    assert run.duration is not None
    groups = model.history.load_results(run)
    preview = SearchResultsTreeModel()
    preview.populate_from_results(groups, include_empty=True)
    tree = preview.model
    assert [tree.item(i).text() for i in range(tree.rowCount())] == [
        "Shared [first] (1)",
        "Shared [second] (1)",
        "Unavailable (0)",
    ]
    assert groups[0][1][0].line_number == 1
    assert model.set_snapshots([second])
    assert model.history.runs[0] is run


def test_search_releases_dashboard_after_cancelled_catalogue_wait(qtbot, search_workspace):
    _, catalogue = search_workspace
    snapshot = catalogue.create_snapshot(snap_id="waiting", name="Waiting", directory_paths=[])
    dashboard = SimpleNamespace(operation_active=False)
    model = CatalogueSearcherModel(catalogue, dashboard)
    assert model.set_snapshots([snapshot])
    entered, release = Event(), Event()

    def hold_catalogue():
        with catalogue_access(catalogue.path_catalogue):
            entered.set()
            assert release.wait(10)

    with ThreadPoolExecutor(max_workers=1) as executor:
        holder = executor.submit(hold_catalogue)
        try:
            assert entered.wait(5)
            assert model.search("needle", QueryType.TEXT, SearchTarget.FILE_CONTENT, [])
            qtbot.waitUntil(
                lambda: model.history.active.detail == tr("Waiting for the catalogue...")
            )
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


def test_search_timeout_stops_worker_and_saves_partial_results(
    qtbot, monkeypatch, search_workspace
):
    root, catalogue = search_workspace
    source = root / "source"
    source.mkdir()
    snapshot = catalogue.create_snapshot(
        snap_id="timeout", name="Timeout", directory_paths=[source]
    )
    get_setting = app_settings.get

    def get_search_setting(key):
        if key is AppSettings.search_max_duration_seconds:
            return 0.05
        return get_setting(key)

    monkeypatch.setattr(app_settings, "get", get_search_setting)
    entered, release = Event(), Event()
    match = SnapshotSearchResult(Path("partial.txt"), "needle", "Timeout", 1, "needle found")

    def slow_search(_searcher, _snapshot, _params, on_progress):
        entered.set()
        assert release.wait(5)
        return SnapshotSearchReport([match], cancelled=not on_progress("partial.txt", 1, 1))

    monkeypatch.setattr("snappy.model.search_task.SnapshotSearcher.search_with_report", slow_search)
    dashboard = SimpleNamespace(operation_active=False)
    model = CatalogueSearcherModel(catalogue, dashboard)
    assert model.set_snapshots([snapshot])
    assert model.search("needle", QueryType.TEXT, SearchTarget.FILE_NAME, [])
    assert entered.wait(5)

    qtbot.waitUntil(lambda: model._search_timed_out, timeout=5000)
    assert model.is_search_active and dashboard.operation_active
    assert model.history.active.detail

    with qtbot.waitSignal(model.signal_search_finished, timeout=5000) as finished:
        release.set()

    (outcome,) = finished.args
    run = model.history.runs[0]
    assert outcome.timed_out and outcome.cancelled
    assert not model.is_search_active and not dashboard.operation_active
    assert run.status == "Search interrupted by timeout (partial results)"
    assert run.matches == 1 and run.can_open
    assert model.history.load_results(run)[0][1] == [match]
