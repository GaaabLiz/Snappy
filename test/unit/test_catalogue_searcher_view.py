from pathlib import Path

from snappy.core.snap import QueryType, SearchTarget, SnapshotSearchResult
from snappy.model.search.history import SearchSnapshot
from snappy.model.search.results import SearchResultsTreeModel
from snappy.view.search.page import CatalogueSearcherView
from snappy.view.search.results import SearchResultsWindow


def test_text_matching_options_apply_only_to_text_searches(qtbot):
    from snappy.application.i18n import tr

    view = CatalogueSearcherView()
    qtbot.addWidget(view)

    case_sensitive = view.action_case_sensitive
    whole_word = view.action_match_whole_word
    assert case_sensitive.text() == tr("Case sensitive")
    assert whole_word.text() == tr("Match whole word")
    assert case_sensitive.isChecked()
    assert case_sensitive.isEnabled()
    assert not view.get_ignore_case()
    assert not view.get_match_whole_word()

    case_sensitive.setChecked(False)
    whole_word.setChecked(True)
    assert view.get_ignore_case()
    assert view.get_match_whole_word()

    view.action_query_type_map[QueryType.REGEX].trigger()
    assert not case_sensitive.isEnabled()
    assert not whole_word.isEnabled()
    assert not view.get_ignore_case()
    assert not view.get_match_whole_word()

    view.set_search_parameters("Config", QueryType.TEXT, SearchTarget.FILE_CONTENT, [], True, True)
    assert case_sensitive.isEnabled()
    assert not case_sensitive.isChecked()
    assert whole_word.isChecked()
    assert view.get_ignore_case()
    assert view.get_match_whole_word()

    view.set_search_parameters("Config", QueryType.REGEX, SearchTarget.FILE_CONTENT, [], True, True)
    assert not case_sensitive.isEnabled()
    assert not whole_word.isEnabled()
    assert case_sensitive.isChecked()
    assert not view.get_ignore_case()
    assert not view.get_match_whole_word()


def test_target_menu_keeps_file_name_and_adds_relative_path(qtbot):
    from snappy.application.i18n import tr

    view = CatalogueSearcherView()
    qtbot.addWidget(view)

    filename_action = view.action_target_map[SearchTarget.FILE_NAME]
    path_action = view.action_target_map[SearchTarget.FILE_NAME_OR_PATH]
    assert filename_action.text() == tr("File name")
    assert path_action.text() == tr("File name or relative path")
    target_menu = view.target_button.menu()
    assert target_menu.view.minimumWidth() >= target_menu.view.sizeHint().width() + 24

    filename_action.trigger()
    assert view.get_selected_search_target() is SearchTarget.FILE_NAME
    assert view.search_bar.placeholderText() == tr("Search the name of a file")

    path_action.trigger()
    assert view.get_selected_search_target() is SearchTarget.FILE_NAME_OR_PATH
    assert view.search_bar.placeholderText() == tr("Search the file name or its relative path")

    view.action_query_type_map[QueryType.REGEX].trigger()
    assert view.search_bar.placeholderText() == tr(
        "Search the file name or its relative path using a regex"
    )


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
