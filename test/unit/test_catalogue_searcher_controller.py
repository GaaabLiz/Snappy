def test_catalogue_searcher_controller(monkeypatch):
    import sys
    import types

    dark_mod = types.ModuleType("darkdetect")
    monkeypatch.setitem(sys.modules, "darkdetect", dark_mod)

    import snappy.application.i18n

    monkeypatch.setattr(snappy.application.i18n, "tr", lambda x, **kw: x.format(**kw) if kw else x)

    # Mocks removed from here

    # Mock log_action
    import snappy.model.history as hist_mod

    actions = []

    def fake_log(c, t, n):
        actions.append((c, t, n))

    monkeypatch.setattr(hist_mod, "log_action", fake_log)

    # Mock QDesktopServices
    import PySide6.QtGui

    opened = []

    class FakeQDS:
        @classmethod
        def openUrl(cls, u):
            opened.append(str(u))

    monkeypatch.setattr(PySide6.QtGui, "QDesktopServices", FakeQDS)

    # Mock MessageBox
    import qfluentwidgets

    messages = []
    buttons = []
    expansions = []

    class FakeMessageBox:
        res = True

        def __init__(self, t, d, parent=None):
            messages.append((t, d))
            self.yesButton = types.SimpleNamespace(
                setText=lambda text: buttons.append(text), setAutoDefault=lambda *_: None
            )
            self.cancelButton = types.SimpleNamespace(
                setText=lambda *_: None, setDefault=lambda *_: None, setFocus=lambda: None
            )

        def exec(self):
            return self.res

    monkeypatch.setattr(qfluentwidgets, "MessageBox", FakeMessageBox)

    # Mock View & Model
    view_mod = types.ModuleType("snappy.view.catalogue_searcher")

    class FakeSignal:
        def __init__(self):
            self.c = None

        def connect(self, f):
            self.c = f

        def emit(self, *args):
            self.c(*args) if self.c else None

    class FakeAction:
        def __init__(self):
            self.triggered = FakeSignal()
            self.enabled = True

        def setEnabled(self, e):
            self.enabled = e

    class FakeBar:
        def __init__(self):
            self.t = ""

        def text(self):
            return self.t

    class FakeView:
        def __init__(self, parent=None):
            self.action_start = FakeAction()
            self.action_stop = FakeAction()
            self.signal_delete_requested = FakeSignal()
            self.signal_file_double_clicked = FakeSignal()
            self.signal_tree_open_parent_folder = FakeSignal()
            self.signal_snapshot_double_clicked = FakeSignal()
            self.signal_snapshot_filter_changed = FakeSignal()
            self.search_bar = FakeBar()

            class FakeTree:
                def setModel(self, m):
                    pass

            self.tree_view = FakeTree()
            self.op_status = None

        def setModel(self, m):
            pass

        def set_operation_status(self, s):
            self.op_status = s

        def get_selected_query_type(self):
            return "Q"

        def get_selected_search_target(self):
            return "T"

        def get_selected_extensions(self):
            return []

        def update_status_card(self, *args):
            pass

        def update_snapshot_menu(self, *args):
            pass

    class FakeResultsDialog:
        def __init__(self, n, v):
            class FakeTree:
                def setModel(self, m):
                    pass

            self.tree_view = FakeTree()
            self.signal_file_double_clicked = FakeSignal()
            self.signal_tree_open_parent_folder = FakeSignal()

        def exec(self):
            pass

    view_mod.CatalogueSearcherView = FakeView
    view_mod.SnapshotResultsDialog = FakeResultsDialog
    monkeypatch.setitem(sys.modules, "snappy.view.catalogue_searcher", view_mod)

    from snappy.model.catalogue_searcher import InvalidRegexError, SearchOutcome

    model_mod = types.ModuleType("snappy.model.catalogue_searcher")
    model_mod.InvalidRegexError = InvalidRegexError
    model_mod.SearchOutcome = SearchOutcome

    class FakeTM:
        def remove_snapshot(self, row):
            pass

        def get_data(self):
            return []

    class FakeTreeMan:
        def __init__(self):
            self.model = None

        def populate_from_results(self, r):
            pass

    class FakeCat:
        def get_all(self):
            return []

    class FakeModel:
        def __init__(self, cat, dash_model=None):
            self.is_search_active = False
            self.table_model = FakeTM()
            self.tree_model_manager = FakeTreeMan()
            self.signal_search_finished = FakeSignal()
            self.signal_status_card_update = FakeSignal()
            self.catalogue = FakeCat()

        def search(self, t, q, s, e):
            return True

        def expand_search(self):
            expansions.append(True)
            return True

        def stop_search(self):
            pass

        def remove_snapshot(self, row):
            self.table_model.remove_snapshot(row)

        def set_snapshots(self, snapshots):
            self.visible = snapshots
            return True

    model_mod.CatalogueSearcherModel = FakeModel
    model_mod.SearchResultsTreeModel = FakeTreeMan
    monkeypatch.setitem(sys.modules, "snappy.model.catalogue_searcher", model_mod)

    sys.modules.pop("snappy.controller.catalogue_searcher", None)
    from snappy.controller.catalogue_searcher import CatalogueSearcherController

    ctrl = CatalogueSearcherController(None)

    # open
    ctrl.open()

    # delete
    from snappy.model.history import ActionType

    ctrl.view.signal_delete_requested.emit(1)
    assert actions[-1][1] == ActionType.SEARCH_SNAPSHOT_REMOVED

    # Mock OS path
    import os

    old_isfile = os.path.isfile
    old_isdir = os.path.isdir
    old_exists = os.path.exists
    os.path.isfile = lambda p: "file" in p if isinstance(p, str) else old_isfile(p)
    os.path.isdir = lambda p: "dir" in p if isinstance(p, str) else old_isdir(p)
    os.path.exists = lambda p: "exist" in p if isinstance(p, str) else old_exists(p)

    # file click
    ctrl.view.signal_file_double_clicked.emit("a_file.txt")
    assert opened[-1].endswith("a_file.txt')")
    ctrl.view.signal_file_double_clicked.emit("a_dir/")  # prints

    # tree parent folder
    ctrl.view.signal_tree_open_parent_folder.emit("a_exist/file.txt")
    assert opened[-1].endswith("a_exist')")

    # search missing
    ctrl.view.action_start.triggered.emit()  # message box

    def invalid_regex(*args):
        raise InvalidRegexError("unclosed group")

    ctrl.view.search_bar.t = "("
    started_search = ctrl.model.search
    monkeypatch.setattr(ctrl.model, "search", invalid_regex)
    action_count = len(actions)
    ctrl.view.action_start.triggered.emit()
    assert messages[-1] == (
        "Invalid regular expression",
        "Invalid regular expression: unclosed group",
    )
    assert len(actions) == action_count
    assert ctrl.view.op_status is None

    def failed_search(*args):
        raise RuntimeError("runner unavailable")

    monkeypatch.setattr(ctrl.model, "search", failed_search)
    ctrl.view.action_start.triggered.emit()
    assert messages[-1] == ("Search error", "The search could not be started: runner unavailable")
    assert actions[-1][1] == ActionType.SEARCH_FAILED
    monkeypatch.setattr(ctrl.model, "search", started_search)

    # search ok
    ctrl.view.search_bar.t = "test"
    ctrl.view.action_start.triggered.emit()
    assert actions[-1][1] == ActionType.SEARCH_STARTED
    assert ctrl.view.op_status is True
    assert not ctrl.view.action_start.enabled

    # stop
    ctrl.view.action_stop.triggered.emit()
    assert ctrl.view.op_status is True
    assert not ctrl.view.action_start.enabled

    ctrl.model.signal_search_finished.emit(SearchOutcome(cancelled=True))
    assert actions[-1][1] == ActionType.SEARCH_STOPPED
    ctrl.model.signal_search_finished.emit(SearchOutcome(limited=[("Snapshot", "More matches")]))
    assert actions[-1][1] == ActionType.SEARCH_PARTIAL
    assert buttons == []
    from snappy.controller import catalogue_searcher as controller_module

    queued = []
    monkeypatch.setattr(
        controller_module,
        "QTimer",
        types.SimpleNamespace(singleShot=lambda _, _view, fn: queued.append(fn)),
    )
    limited = SearchOutcome(limited=[("Snapshot", "Files skipped")], file_limit_exceeded=True)
    FakeMessageBox.res = False
    ctrl.model.signal_search_finished.emit(limited)
    assert buttons[-1] == "Expand search"
    assert queued == []
    FakeMessageBox.res = True
    ctrl.model.signal_search_finished.emit(limited)
    assert actions[-1][1] == ActionType.SEARCH_PARTIAL
    queued.pop()()
    assert expansions == [True]
    assert actions[-1][1] == ActionType.SEARCH_STARTED
    ctrl.model.signal_search_finished.emit(SearchOutcome())
    assert actions[-1][1] == ActionType.SEARCH_COMPLETED

    # filter changed
    first = types.SimpleNamespace(id="some_id", name="first")
    second = types.SimpleNamespace(id="other", name="second")
    ctrl.update_snapshots([first, second])
    ctrl.view.signal_snapshot_filter_changed.emit(["some_id"])
    renamed = types.SimpleNamespace(id="some_id", name="renamed")
    ctrl.update_snapshots([renamed, second])
    assert ctrl.model.visible == [renamed]
    ctrl.update_snapshots([second])
    assert ctrl.model.visible == []
    ctrl.view.signal_snapshot_filter_changed.emit([])
    assert ctrl.model.visible == [second]

    # snapshot double click
    class FakeSnap:
        id = "some_id"
        name = "some_name"

    class FakeTMData:
        def get_data(self):
            return [FakeSnap()]

    ctrl.model.table_model = FakeTMData()

    class FakeResultsDialog:
        def __init__(self, n, v):
            class FakeTree:
                def setModel(self, m):
                    pass

            self.tree_view = FakeTree()
            self.signal_file_double_clicked = FakeSignal()
            self.signal_tree_open_parent_folder = FakeSignal()

        def exec(self):
            pass

    view_mod.SnapshotResultsDialog = FakeResultsDialog

    class FakeTreeModelManager:
        def __init__(self):
            self.model = None

        def populate_from_results(self, r):
            pass

    model_mod.SearchResultsTreeModel = FakeTreeModelManager

    def fake_get_results(i):
        return []

    ctrl.model.get_results_for_snapshot = fake_get_results

    ctrl.view.signal_snapshot_double_clicked.emit(0)

    os.path.isfile = old_isfile
    os.path.isdir = old_isdir
    os.path.exists = old_exists
