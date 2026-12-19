"""Exercise the local snapshot search workflow through Snappy's search page."""

from pathlib import Path

from pylizlib.core.os.snap import SearchTarget
from PySide6.QtCore import Qt


def test_search_e2e(running_dashboard, qtbot):
    """Search real snapshot files and open the saved, grouped results."""
    from snappy.view.catalogue_searcher import SearchResultsWindow

    dashboard = running_dashboard
    dashboard.view.switchTo(dashboard.searcher.view)
    searcher_view = dashboard.searcher.view

    # "Any extension" must also search a custom extension such as .md.
    searcher_view.action_ext_any.trigger()
    assert searcher_view.get_selected_extensions() == []
    searcher_view.action_case_sensitive.setChecked(False)
    searcher_view.search_bar.setText("NEEDLE")

    with qtbot.waitSignal(dashboard.searcher.model.signal_search_finished, timeout=10000):
        qtbot.keyClick(searcher_view.search_bar, Qt.Key.Key_Return)

    content_run = dashboard.searcher.model.history.runs[0]
    assert content_run.query == "NEEDLE"
    assert content_run.matches == 2
    assert content_run.parameters["ignore_case"] is True
    content_groups = dashboard.searcher.model.history.load_results(content_run)
    content_paths = {
        Path(result.file_path).suffix for _snapshot, results in content_groups for result in results
    }
    assert ".md" in content_paths
    assert searcher_view.results_table.model().rowCount() == 1

    # Search by relative path, then open the run through the results table signal.
    searcher_view.action_target_map[SearchTarget.FILE_NAME_OR_PATH].trigger()
    searcher_view.action_case_sensitive.setChecked(True)
    searcher_view.search_bar.setText("config/settings.ini")
    with qtbot.waitSignal(dashboard.searcher.model.signal_search_finished, timeout=10000):
        qtbot.keyClick(searcher_view.search_bar, Qt.Key.Key_Return)

    path_run = dashboard.searcher.model.history.runs[0]
    assert path_run.matches == 1
    assert path_run.parameters["search_target"] == SearchTarget.FILE_NAME_OR_PATH.name
    assert searcher_view.results_table.model().rowCount() == 2

    searcher_view.signal_search_run_opened.emit(0)
    qtbot.waitUntil(lambda: bool(searcher_view.findChildren(SearchResultsWindow)), timeout=2000)
    results_window = searcher_view.findChildren(SearchResultsWindow)[0]
    assert results_window.isVisible()
    tree = results_window.tree_view.model()
    assert tree.rowCount() == 1
    assert tree.item(0).rowCount() == 1
    assert tree.item(0).child(0).text() == "settings.ini"
    results_window.close()
