import json
import types
from datetime import datetime
from pathlib import Path

import pytest
from pylizlib.qt.handler.operation_domain import OperationStatus

from snappy.core.snap import (
    QueryType,
    SearchTarget,
    Snapshot,
    SnapshotSearchParams,
    SnapshotSearchReport,
    SnapshotSearchResult,
)
from snappy.model.search import model as catalogue_searcher
from snappy.model.search import results as search_results
from snappy.model.search import task as search_task
from snappy.model.search.history import SearchHistoryModel

SNAPSHOT_CREATED = datetime(2025, 1, 1)


@pytest.fixture
def searcher_module(monkeypatch, tmp_path):
    """Run search model logic without starting the workers."""

    class FakeSignal:
        def connect(self, _slot):
            pass

    class FakeOperationRunner:
        def __init__(self):
            self.runner_start = FakeSignal()
            self.runner_stop = FakeSignal()
            self.runner_finish = FakeSignal()
            self.op_finished = FakeSignal()
            self.op_update_status = FakeSignal()
            self.op_update_progress = FakeSignal()
            self.task_start = FakeSignal()
            self.task_update_message = FakeSignal()
            self.runner_update_progress = FakeSignal()
            self.op_eta_update = FakeSignal()
            self.operations = []
            self.stop_calls = 0

        def clear(self):
            self.operations.clear()

        def adds(self, operations):
            self.operations.extend(operations)

        def start(self):
            pass

        def stop(self):
            self.stop_calls += 1

    def translate(text, **kwargs):
        return text.format(**kwargs) if kwargs else text

    monkeypatch.setattr(
        catalogue_searcher, "SearchHistoryModel", lambda: SearchHistoryModel(tmp_path / "search.db")
    )
    monkeypatch.setattr(catalogue_searcher, "OperationRunner", FakeOperationRunner)
    monkeypatch.setattr(catalogue_searcher, "tr", translate)
    monkeypatch.setattr(search_results, "tr", translate)
    return catalogue_searcher


def test_search_results_tree_model(searcher_module):
    tree_model = search_results.SearchResultsTreeModel()

    first = Snapshot("s1", "S1", "")
    second = Snapshot("s2", "S1", "")
    res1 = SnapshotSearchResult(
        snapshot_name="S1",
        file_path=Path("/a/b.txt"),
        searched_text="abc",
        line_number=7,
        line_content="find abc here",
    )
    res2 = SnapshotSearchResult(snapshot_name="S1", file_path=Path("/a/c.txt"), searched_text="abc")
    res3 = SnapshotSearchResult(snapshot_name="S1", file_path=Path("/a/b.txt"), searched_text="abc")

    tree_model.populate_from_results([(first, [res1, res2]), (second, [res3])])

    # Check tree structure roughly
    assert tree_model.model.rowCount() == 2  # S1 and S2
    item_s1 = tree_model.model.item(0)
    assert item_s1.text() == "S1 [s1] (2)"
    assert tree_model.model.item(1).text() == "S1 [s2] (1)"
    assert item_s1.rowCount() == 2  # 2 files
    preview = item_s1.child(0).child(0)
    assert preview.text() == "Line 7 — find abc here"
    assert preview.data(search_results.RESULT_FILE_PATH_ROLE) == str(res1.file_path)
    assert item_s1.child(1).rowCount() == 0

    tree_model.clear()
    assert tree_model.model.rowCount() == 0


def test_snap_search_task(searcher_module, monkeypatch):

    class FakeCatalogue:
        pass

    snap = Snapshot(
        id="1",
        name="Snap",
        desc="Desc",
        date_created=SNAPSHOT_CREATED,
        tags=[],
        data={},
        directories=[],
    )
    params = SnapshotSearchParams(
        query="abc", query_type=QueryType.TEXT, search_target=SearchTarget.FILE_NAME, extensions=[]
    )

    class FakeSearcher:
        def __init__(self, cat):
            pass

        def search_with_report(self, s, p, on_progress):
            on_progress("file.txt", 10, 1)
            on_progress("file2.txt", 0, 0)
            return SnapshotSearchReport(["result"])

    monkeypatch.setattr(search_task, "SnapshotSearcher", FakeSearcher)

    task = searcher_module.SnapSearchTask(params, snap, FakeCatalogue())
    assert task.execute().results == ["result"]


def test_catalogue_searcher_model(searcher_module):
    dash = types.SimpleNamespace(operation_active=True)
    model = searcher_module.CatalogueSearcherModel(None, dash)
    model.set_snapshots([Snapshot("s2", "S2", "")])
    assert not model.search("text", QueryType.TEXT, SearchTarget.FILE_NAME, [])
    dash.operation_active = False
    from snappy.core.search import InvalidRegexError

    with pytest.raises(InvalidRegexError):
        model.search("[", QueryType.REGEX, SearchTarget.FILE_NAME, [])
    assert not model.history.runs

    assert model.search("text", QueryType.TEXT, SearchTarget.FILE_NAME, [], ignore_case=True)
    run = model.history.runs[0]
    assert run.query == "text" and not run.can_open and run.duration is None
    assert run.parameters["ignore_case"] is True
    model.stop_search()
    assert model.is_search_active and dash.operation_active

    (operation,) = model.runner.operations
    assert operation.tasks[0].params.ignore_case is True
    model.on_task_update_message("T1", "Scanning...")
    model.history.set_progress(45)
    assert run.progress == 45 and run.detail == "Scanning..."

    match = SnapshotSearchResult(Path("path"), "text", "S2", 7, "preview")
    operation.tasks[0].result = SnapshotSearchReport([match], result_limit_exceeded=True)
    operation.status = OperationStatus.Completed
    model.on_operation_finished(operation)
    assert run.matches == 1
    model.on_runner_finished(types.SimpleNamespace(operations=[operation], cancelled_operations=0))
    assert not dash.operation_active
    assert run.progress == 100 and run.can_open
    assert run.status == "Search results are incomplete"

    (exported,) = model.history.searches_path.glob("*.json")
    payload = json.loads(exported.read_text(encoding="utf-8"))
    assert payload["query"] == "text" and payload["matches"] == 1
    assert payload["snapshots"] == [
        {
            "id": "s2",
            "name": "S2",
            "matches": [{"file_path": "path", "line_number": 7, "line_content": "preview"}],
        }
    ]
    exported.unlink()
    saved = SearchHistoryModel(model.history.path)
    assert json.loads(exported.read_text(encoding="utf-8")) == payload
    restored = saved.runs[0]
    assert restored.query == "text" and restored.can_open and restored.matches == 1
    assert saved.load_results(restored)[0][1] == [match]


def test_search_timeout_cancels_worker_and_keeps_partial_results(searcher_module):
    from snappy.application.app import AppSettings

    assert AppSettings.search_max_duration_seconds.defaultValue == 300

    model = searcher_module.CatalogueSearcherModel(None)
    model.set_snapshots([Snapshot("s1", "S1", "")])
    assert model.search("needle", QueryType.TEXT, SearchTarget.FILE_NAME, [])

    run = model.history.runs[0]
    operation = model.runner.operations[0]
    match = SnapshotSearchResult(Path("partial.txt"), "needle", "S1", 3, "found needle")
    operation.tasks[0].result = SnapshotSearchReport([match], cancelled=True)
    outcomes = []
    model.signal_search_finished.connect(outcomes.append)

    model._on_search_timeout()

    assert model.runner.stop_calls == 1
    assert model.is_search_active
    assert "partial results" in run.detail

    model.on_runner_finished(types.SimpleNamespace(operations=[operation], cancelled_operations=1))

    assert outcomes[-1].timed_out and outcomes[-1].cancelled
    assert run.status == "Search interrupted by timeout (partial results)"
    assert run.matches == 1 and run.can_open
    assert model.history.load_results(run)[0][1] == [match]


def test_catalogue_searcher_model_passes_hidden_item_setting(searcher_module):
    from snappy.application.app import AppSettings, app_settings

    option = AppSettings.search_include_hidden
    original = app_settings.get(option)
    try:
        assert option.defaultValue is False
        app_settings.set(option, True)

        model = searcher_module.CatalogueSearcherModel(None)
        model.set_snapshots([Snapshot("s1", "S1", "")])
        assert model.search("needle", QueryType.TEXT, SearchTarget.FILE_NAME, [])

        (operation,) = model.runner.operations
        assert operation.tasks[0].params.include_hidden is True
    finally:
        app_settings.set(option, original)


def test_catalogue_searcher_model_passes_filename_or_relative_path_target(searcher_module):
    model = searcher_module.CatalogueSearcherModel(None)
    model.set_snapshots([Snapshot("s1", "S1", "")])
    assert model.search("config/prod.ini", QueryType.TEXT, SearchTarget.FILE_NAME_OR_PATH, [])

    (operation,) = model.runner.operations
    params = operation.tasks[0].params
    assert params.search_target is SearchTarget.FILE_NAME_OR_PATH
    assert model.history.runs[0].parameters["search_target"] == "FILE_NAME_OR_PATH"


def test_expanded_search_only_increases_candidate_limit(searcher_module):
    from dataclasses import replace

    model = searcher_module.CatalogueSearcherModel(None)
    snapshot = Snapshot(id="s1", name="S1", desc="")
    model.set_snapshots([snapshot])
    assert not model.expand_search()
    assert model.search("pattern", QueryType.REGEX, SearchTarget.FILE_NAME, ["txt"])
    (operation,) = model.runner.operations
    original = operation.tasks[0].params
    operation.tasks[0].result = SnapshotSearchReport([], file_limit_exceeded=True)
    outcomes = []
    model.signal_search_finished.connect(outcomes.append)
    model.on_runner_finished(types.SimpleNamespace(operations=[operation], cancelled_operations=0))
    assert outcomes[-1].file_limit_exceeded

    assert model.expand_search()
    (operation,) = model.runner.operations
    assert operation.tasks[0].params == replace(original, max_files=20_000)
    assert operation.tasks[0].snapshot is snapshot
    assert not model.expand_search()
    model.on_runner_finished(types.SimpleNamespace(operations=[operation], cancelled_operations=0))
    model.set_snapshots([])
    assert not model.expand_search()
