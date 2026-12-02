from pathlib import Path

from pylizlib.core.os.snap import SnapshotSearchResult

from snappy.model.search_history import SearchSnapshot
from snappy.model.search_results import SearchResultsTreeModel
from snappy.view.catalogue_searcher import CatalogueSearcherView, SearchResultsWindow


def test_catalogue_searcher_view(qtbot):
    view = CatalogueSearcherView()
    qtbot.addWidget(view)

    class DummySnap:
        def __init__(self, id, name):
            self.id = id
            self.name = name

    view.update_snapshot_menu([DummySnap("id1", "snap1"), DummySnap("id2", "snap2")])
    assert len(view.snapshot_menu.actions()) == 3  # All, snap1, snap2

    view.set_operation_status(True)
    assert view.target_button.isEnabled() is False
    assert view.target_button.isEnabled() is False
    assert view.results_table.isEnabled()


def test_saved_search_preview_is_a_separate_window(qtbot):
    results = SearchResultsTreeModel()
    matches = [SnapshotSearchResult(Path("config.txt"), "needle", "Example", 3, "needle here")]
    results.populate_from_results(
        [
            (SearchSnapshot("one", "Example"), matches),
            (SearchSnapshot("two", "Other"), []),
        ],
        include_empty=True,
    )
    view = CatalogueSearcherView()
    qtbot.addWidget(view)
    view.show()
    window = SearchResultsWindow("needle", view, results)
    qtbot.addWidget(window)
    window.show()

    assert window.isWindow() and not window.isModal() and window.isVisible()
    tree = window.tree_view.model()
    assert tree.item(0).text() == "Example (1)"
    assert tree.item(1).text() == "Other (0)"
    assert tree.item(0).child(0).child(0).text() == "Line 3 — needle here"
