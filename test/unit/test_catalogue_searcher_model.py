import types
from datetime import datetime
from pathlib import Path

import pytest
from pylizlib.core.os.snap import (
    QueryType,
    SearchTarget,
    Snapshot,
    SnapshotSearchParams,
    SnapshotSearchReport,
    SnapshotSearchResult,
)
from pylizlib.qt.handler.operation_domain import OperationStatus
from PySide6.QtCore import Qt

from snappy.model import catalogue_searcher, search_results, search_task

SNAPSHOT_CREATED = datetime(2025, 1, 1)


@pytest.fixture
def searcher_module(monkeypatch):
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
            self._all_operations = []

        def clear(self):
            self._all_operations.clear()

        def adds(self, operations):
            self._all_operations.extend(operations)

        def start(self):
            pass

        def stop(self):
            pass

    def translate(text, **kwargs):
        return text.format(**kwargs) if kwargs else text

    monkeypatch.setattr(catalogue_searcher, "OperationRunner", FakeOperationRunner)
    monkeypatch.setattr(catalogue_searcher, "tr", translate)
    monkeypatch.setattr(search_results, "tr", translate)
    return catalogue_searcher


def test_search_results_table_model(searcher_module):
    model = searcher_module.SearchResultsTableModel()

    snap1 = Snapshot(
        id="s1",
        name="Snap1",
        desc="Desc",
        date_created=SNAPSHOT_CREATED,
        tags=[],
        data={},
        directories=[],
    )
    snap2 = Snapshot(
        id="s2",
        name="Snap2",
        desc="Desc",
        date_created=SNAPSHOT_CREATED,
        tags=[],
        data={},
        directories=[],
    )

    model.update_data([snap1, snap2])
    assert model.rowCount() == 2
    assert model.columnCount() == 5

    # row 0 initial
    assert model.data(model.createIndex(0, 0)) == "Snap1"
    assert model.data(model.createIndex(0, 1)) == "Pending"
    assert model.data(model.createIndex(0, 2)) == ""
    assert model.data(model.createIndex(0, 3)) == "0%"
    assert model.data(model.createIndex(0, 4)) == "--"

    # updates
    model.update_progress_for_snapshot("s1", 50)
    model.update_status_for_snapshot("s1", "Searching")
    model.update_results_for_snapshot("s1", "5")

    assert model.data(model.createIndex(0, 3)) == "50%"
    assert model.data(model.createIndex(0, 1)) == "Searching"
    assert model.data(model.createIndex(0, 2)) == "5"
    assert model.data(model.createIndex(0, 5)) is None

    # invalid role
    assert model.data(model.createIndex(0, 0), Qt.ItemDataRole.EditRole) is None

    assert model.headerData(0, Qt.Orientation.Horizontal) == "Snapshot name"
    assert model.headerData(0, Qt.Orientation.Vertical) is None

    # get_data
    assert model.get_data() == [snap1, snap2]

    # reset state
    model.reset_search_state()
    assert model.data(model.createIndex(0, 3)) == "0%"
    assert model.data(model.createIndex(0, 1)) == "Pending"
    assert model.data(model.createIndex(0, 2)) == ""

    # remove row
    model.remove_snapshot(0)
    assert model.rowCount() == 1
    assert model.data(model.createIndex(0, 0)) == "Snap2"

    model.remove_snapshot(5)  # out of bounds


def test_search_results_table_model_empty_reset(searcher_module):
    model = searcher_module.SearchResultsTableModel()
    model.reset_search_state()  # should not crash


def test_search_results_tree_model(searcher_module):
    tree_model = searcher_module.SearchResultsTreeModel()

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
    assert preview.data(searcher_module.RESULT_FILE_PATH_ROLE) == str(res1.file_path)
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

    class FakeCatalogue:
        def get_all(self):
            return [
                Snapshot(
                    id="s1",
                    name="S1",
                    desc="Desc",
                    date_created=SNAPSHOT_CREATED,
                    tags=[],
                    data={},
                    directories=[],
                )
            ]

    dash = types.SimpleNamespace(operation_active=False)
    model = searcher_module.CatalogueSearcherModel(FakeCatalogue(), dash)

    # Load
    model.set_snapshots(model.catalogue.get_all())
    assert model.table_model.rowCount() == 1

    model.set_snapshots(
        [
            Snapshot(
                id="s2",
                name="S2",
                desc="Desc",
                date_created=SNAPSHOT_CREATED,
                tags=[],
                data={},
                directories=[],
            )
        ]
    )
    assert model.table_model.rowCount() == 1

    # Status card updates via signals
    msgs = []
    model.signal_status_card_update.connect(lambda m, p, e: msgs.append((m, p, e)))

    # Snapshot mutations and searches share the same flag.
    dash.operation_active = True
    assert not model.search("text", QueryType.TEXT, SearchTarget.FILE_NAME, [])
    dash.operation_active = False

    with pytest.raises(ValueError):
        model.search("[", QueryType.REGEX, SearchTarget.FILE_NAME, [])
    assert not model.is_search_active

    # Search
    model.search("text", QueryType.TEXT, SearchTarget.FILE_NAME, [])
    assert len(msgs) > 0
    assert msgs[-1][0] == "Starting..."

    # stop
    model.stop_search()
    assert model.is_search_active
    assert dash.operation_active

    # Fake callbacks
    op_status = OperationStatus.Completed
    op_id = model.runner._all_operations[0].id
    model.on_operation_status_changed(op_id, op_status)
    assert model.table_model._status_data["s2"] == OperationStatus.Completed.value

    model.on_operation_status_changed("invalid-op", op_status)

    model.on_operation_progress_changed(op_id, 75)
    assert model.table_model._progress_data["s2"] == 75

    model.on_operation_progress_changed("invalid-op", 75)

    model.on_task_start("T1")
    assert msgs[-1][0] == "Searching..."

    model.on_task_update_message("T1", "Scanning...")
    assert msgs[-1][0] == "Scanning..."

    model.on_runner_progress(10)
    assert msgs[-1][1] == 10

    model.on_eta_update(op_id, "00:01")
    assert msgs[-1][2] == "00:01"

    # Finish
    class FakeOp:
        def __init__(self, comp, fail, res):
            self.id = op_id
            self.c = comp
            self.f = fail
            self.r = res

        def is_completed(self):
            return self.c

        def is_failed(self):
            return self.f

        def get_task_results(self):
            return self.r

    res = SnapshotSearchResult(snapshot_name="S2", file_path=Path("path"), searched_text="abc")
    report = SnapshotSearchReport([res], result_limit_exceeded=True)
    model.runner._all_operations = [FakeOp(True, False, [report])]
    outcomes = []
    model.signal_search_finished.connect(outcomes.append)
    model.on_runner_finished(
        types.SimpleNamespace(operations=model.runner._all_operations, cancelled_operations=0)
    )
    assert outcomes[0].limited
    assert not outcomes[0].cancelled
    assert not dash.operation_active
    assert model.tree_model_manager.model.rowCount() == 1

    # Operation finished
    model.on_operation_finished(FakeOp(True, False, [report]))
    assert model.table_model._results_count_data["s2"] == "1"

    last_status = msgs[-1]
    with pytest.raises(searcher_module.InvalidRegexError):
        model.search("(", QueryType.REGEX, SearchTarget.FILE_NAME, [])

    assert model.tree_model_manager.model.rowCount() == 1
    assert model.table_model._results_count_data["s2"] == "1"
    assert model.get_results_for_snapshot("s2") == [res]
    assert msgs[-1] == last_status
    assert not model.is_search_active
    assert not dash.operation_active

    model.on_operation_finished(FakeOp(True, False, []))
    assert model.table_model._results_count_data["s2"] == "0"

    model.on_operation_finished(FakeOp(False, True, []))
    assert model.table_model._results_count_data["s2"] == "?"

    # Invalid op
    model.on_operation_finished(FakeOp(False, False, []))  # nothing happens but coverage

    # Missing op id
    class MissingOp:
        id = "missing"

    model.on_operation_finished(MissingOp())


def test_remove_snapshot_hides_its_matches_and_keeps_other_results(searcher_module):
    model = searcher_module.CatalogueSearcherModel(None)
    first = Snapshot("s1", "First", "")
    second = Snapshot("s2", "Second", "")
    model.set_snapshots([first, second])

    def operation(snapshot):
        match = SnapshotSearchResult(
            snapshot_name=snapshot.name,
            file_path=Path(snapshot.id) / "file.txt",
            searched_text="abc",
        )
        report = SnapshotSearchReport([match])
        return types.SimpleNamespace(
            id=snapshot.id, get_task_results=lambda: [report], is_failed=lambda: False
        )

    model._op_id_to_snap_id = {first.id: first.id, second.id: second.id}
    model.runner._all_operations = [operation(first), operation(second)]
    model.on_runner_finished(
        types.SimpleNamespace(operations=model.runner._all_operations, cancelled_operations=0)
    )
    tree = model.tree_model_manager.model
    assert tree.rowCount() == 2

    model.remove_snapshot(0)
    assert model.table_model.get_data() == [second]
    assert tree.rowCount() == 1
    assert tree.item(0).text() == "Second (1)"
