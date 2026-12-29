import sys
import types
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QObject


def _import_dashboard_module(monkeypatch):
    actions = []

    class FakeSignal:
        def __init__(self):
            self._slots = []

        def connect(self, slot):
            self._slots.append(slot)

        def emit(self, *args, **kwargs):
            for slot in list(self._slots):
                slot(*args, **kwargs)

    class FakePageView:
        def __init__(self, window_name):
            self.window_name = window_name
            self.states = []
            self.progress = []
            self.text = []
            self.wait_enabled = False
            self.update_cancel_requested = FakeSignal()
            self.signal_clear_search_history_request = FakeSignal()

        def isVisible(self):
            return False

        def set_state(self, state):
            self.states.append(state)

        def set_updating_progress(self, p):
            self.progress.append(p)

        def set_updating_text(self, t):
            self.text.append(t)

        def set_updating_detail_text(self, text):
            self.detail = text

        def set_wait_cancel_enabled(self, enabled):
            self.wait_enabled = enabled

    class FakeStackedWidget:
        def __init__(self):
            self.currentChanged = FakeSignal()
            self.widgets = {}

        def widget(self, index):
            return self.widgets.get(index, types.SimpleNamespace())

    class FakeDashboardView:
        def finish_pending_close(self):
            pass

        def __init__(self):
            self.window_size_changed = FakeSignal()
            self.f5_pressed = FakeSignal()
            self.stop_cli_requested = FakeSignal()
            self.stackedWidget = FakeStackedWidget()
            self.added_sub_interfaces = []
            self.switched_to = None
            self.shown = False

        def addSubInterface(self, view, icon, name, position):
            self.added_sub_interfaces.append((view, icon, name, position))

        def switchTo(self, view):
            self.switched_to = view

        def show(self):
            self.shown = True

    class FakeHomeController:
        def __init__(self):
            self.view = FakePageView("Home")
            self.view.open_catalogue_requested = FakeSignal()
            self.view.scripts_requested = FakeSignal()
            self.view.script_history_requested = FakeSignal()
            self.view.set_running_scripts = lambda count: None
            self.view.set_script_counts = lambda *counts: None
            self.update_data_calls = []

        def update_script_definitions(self, config):
            pass

        def update_data(self, data):
            self.update_data_calls.append(data)

    class FakeSearcherController:
        def __init__(self, _snap_catalogue, _view, _dash_model):
            self.view = FakePageView("Search")
            self.open_calls = []
            self.snapshots = []

        def clear_search_history(self):
            pass

        def update_snapshots(self, snapshots, *, reset_scope=False):
            self.snapshots = snapshots
            self.scope_reset = reset_scope

        def open(self, snapshot=None):
            self.open_calls.append(snapshot)

    class FakeActionHistoryController:
        def __init__(self):
            self.view = FakePageView("History")
            self.reload_count = 0

        def initialize_storage(self):
            return True

        def reload(self):
            self.reload_count += 1

    class FakeHelpController:
        def __init__(self):
            self.view = FakePageView("Help")

    class FakeCatalogueController:
        def __init__(self, _model, _open_search_page):
            self.view = FakePageView("Catalogue")
            self.view.reload_data = lambda: None
            self.view.signal_open_catalogue_folder_requested = FakeSignal()
            self.update_data_calls = []
            self.init_count = 0

        def update_data(self, data):
            self.update_data_calls.append(data)

        def init(self):
            self.init_count += 1

        def create_manual_backup(self, *_):
            pass

    class FakeScriptsController:
        def __init__(self):
            self.view = FakePageView("Scripts")
            self.scripts_changed = FakeSignal()
            self.active_changed = FakeSignal()

        def close_editors(self):
            return True

        def refresh(self):
            pass

        def show_history(self):
            pass

    class FakeScriptController:
        @property
        def model(self):
            return self

        def __init__(self, *args, **kwargs):
            self.workspace = FakeScriptsController()
            self.bridge = object()
            self.service = SimpleNamespace(install_snapshot=None)
            self.history = SimpleNamespace(locks=Path("script-history-locks"))
            self.environments = []

        def has_active_work(self):
            return False

        def update_environment(self, *args, **kwargs):
            self.environments.append((args, kwargs))

    class FakeAutoUpdater:
        def start(self):
            pass

    class FakeMcpController:
        def __init__(self, _view):
            self.view = FakePageView("MCP")
            self.started = False
            self.catalogue_data = None

        def start(self):
            self.started = True

        def update_catalogue(self, _catalogue, data):
            self.catalogue_data = data

        def clear_catalogue(self):
            self.catalogue_data = None

    class FakeSettingController:
        def __init__(self, _model, *, cli_running=None, auto_updater=None):
            self.view = FakePageView("Settings")
            self.model = types.SimpleNamespace(
                backup_path_updated=FakeSignal(), custom_fields_saved=FakeSignal()
            )

    class FakeDashboardModel(QObject):
        def __init__(self, catalogue=None):
            super().__init__()
            self.signal_on_update_already_running = FakeSignal()
            self.signal_on_update_started = FakeSignal()
            self.signal_on_update_complete = FakeSignal()
            self.signal_on_updated_data_available = FakeSignal()
            self.signal_on_catalogue_invalidated = FakeSignal()
            self.signal_on_operation_update = FakeSignal()
            self.cancel_count = 0
            self.signal_on_heavy_operation_success = FakeSignal()
            self.signal_on_heavy_operation_error = FakeSignal()
            self.signal_on_heavy_operation_warning = FakeSignal()
            self.snap_catalogue = catalogue or types.SimpleNamespace(path_catalogue=None)
            self.update_count = 0

        def cancel_catalogue_wait(self):
            self.cancel_count += 1

        def save_window_size(self, width, height):
            self.window_size = (width, height)

        def update(self):
            self.update_count += 1

    class FakeUiWidgetMode:
        UPDATING = "UPDATING"
        DISPLAYING = "DISPLAYING"

    class FakeFluentIcon:
        HOME = "HOME"
        LINK = "LINK"
        BOOK_SHELF = "BOOK_SHELF"
        SEARCH = "SEARCH"
        HISTORY = "HISTORY"
        HELP = "HELP"
        SETTING = "SETTING"
        SAVE = "SAVE"
        COMMAND_PROMPT = "COMMAND_PROMPT"

    class FakeNavigationItemPosition:
        TOP = "TOP"
        BOTTOM = "BOTTOM"

    class FakeAppSettings:
        @staticmethod
        def get(_key):
            return "/tmp/snappy-catalogue"

    class FakeAppSettingsKeys:
        catalogue_path = "catalogue_path"
        startup_screen = "startup_screen"
        backup_path = "backup_path"
        backup_before_install = "backup_before_install"
        backup_before_edit = "backup_before_edit"
        backup_before_delete = "backup_before_delete"

    class FakeSnappySnapshotData:
        def __init__(
            self,
            snapshot_list,
            home_statistics=None,
            backup_count=None,
            backups=None,
            unreadable_snapshots=(),
            associated_folder_availability=None,
            installed_copy_paths=None,
        ):
            self.snapshot_list = snapshot_list
            self.home_statistics = home_statistics
            self.backup_count = backup_count
            self.backups = backups
            self.unreadable_snapshots = unreadable_snapshots
            self.associated_folder_availability = associated_folder_availability or {}
            self.installed_copy_paths = installed_copy_paths or {}

    class FakeSnappyData:
        def __init__(self, snapshots=None):
            self.snapshots = snapshots or []

    class FakeBackupController:
        def __init__(self, _model, _create_backup):
            self.view = FakePageView("Backup")
            self.update_data_calls = 0

        def update_data(self, backups, snapshots=None):
            self.backups = backups
            self.update_data_calls += 1

    fake_action_history_module = types.ModuleType("snappy.model.history")

    def fake_log_action(screen_key, action_key, details=""):
        actions.append(
            (
                getattr(screen_key, "value", screen_key),
                getattr(action_key, "value", action_key),
                details,
            )
        )

    fake_action_history_module.log_action = fake_log_action
    from snappy.model.history import ActionCategory, ActionType

    fake_action_history_module.ActionCategory = ActionCategory
    fake_action_history_module.ActionType = ActionType

    class FakeSnapSettings:
        pass

    fake_app_module = types.ModuleType("snappy.application.app")
    fake_app_module.PATH_SCRIPTS = Path("/tmp/snappy/Scripts")
    fake_app_module.app_settings = FakeAppSettings()
    fake_app_module.AppSettings = FakeAppSettingsKeys
    fake_app_module.snap_settings = FakeSnapSettings()

    fake_data_module = types.ModuleType("snappy.domain.data")
    fake_data_module.SnappyData = FakeSnappyData
    fake_data_module.SnappySnapshotData = FakeSnappySnapshotData

    fake_qfluentwidgets = types.ModuleType("qfluentwidgets")
    fake_qfluentwidgets.InfoBar = types.SimpleNamespace(warning=lambda **kwargs: None)
    fake_qfluentwidgets.InfoBarPosition = types.SimpleNamespace(TOP_RIGHT="TOP_RIGHT")
    fake_qfluentwidgets.FluentIcon = FakeFluentIcon
    fake_qfluentwidgets.NavigationItemPosition = FakeNavigationItemPosition

    fake_ui_module = types.ModuleType("pylizlib.qt.domain.view")
    fake_ui_module.UiWidgetMode = FakeUiWidgetMode

    fake_logger_module = types.ModuleType("loguru")
    fake_logger_module.logger = types.SimpleNamespace(
        debug=lambda *a, **k: None, info=lambda *a, **k: None
    )

    fake_ui_utils_module = types.ModuleType("pylizlib.qtfw.util.ui")

    class FakeUiUtils:
        @staticmethod
        def show_message(title, message):
            pass

    fake_ui_utils_module.UiUtils = FakeUiUtils
    monkeypatch.setitem(sys.modules, "pylizlib.qtfw.util.ui", fake_ui_utils_module)

    monkeypatch.setitem(sys.modules, "snappy.model.history", fake_action_history_module)
    monkeypatch.setitem(sys.modules, "snappy.application.app", fake_app_module)
    monkeypatch.setitem(sys.modules, "snappy.domain.data", fake_data_module)
    monkeypatch.setitem(sys.modules, "qfluentwidgets", fake_qfluentwidgets)
    monkeypatch.setitem(sys.modules, "pylizlib.qt.domain.view", fake_ui_module)
    monkeypatch.setitem(sys.modules, "loguru", fake_logger_module)

    for module_name, cls_name, cls in [
        ("snappy.controller.mcp", "McpController", FakeMcpController),
        ("snappy.controller.scripts.controller", "ScriptController", FakeScriptController),
        ("snappy.controller.updates", "AutoUpdateController", FakeAutoUpdater),
        ("snappy.controller.history", "ActionHistoryController", FakeActionHistoryController),
        (
            "snappy.controller.catalogue_searcher",
            "CatalogueSearcherController",
            FakeSearcherController,
        ),
        ("snappy.controller.catalogue", "CatalogueController", FakeCatalogueController),
        ("snappy.controller.help", "HelpController", FakeHelpController),
        ("snappy.controller.home", "HomeController", FakeHomeController),
        ("snappy.controller.setting", "SettingController", FakeSettingController),
        ("snappy.controller.backup", "BackupController", FakeBackupController),
        ("snappy.model.dashboard", "DashboardModel", FakeDashboardModel),
        ("snappy.view.dashboard", "DashboardView", FakeDashboardView),
    ]:
        module = types.ModuleType(module_name)
        setattr(module, cls_name, cls)
        monkeypatch.setitem(sys.modules, module_name, module)

    shells_module = types.ModuleType("snappy.model.scripts.shells")
    shells_module.shell_profiles = lambda: []
    monkeypatch.setitem(sys.modules, "snappy.model.scripts.shells", shells_module)

    sys.modules.pop("snappy.controller.dashboard", None)
    import snappy.controller.dashboard as dashboard_module

    return dashboard_module, actions


def test_start_connects_signals_and_runs_initial_refresh(monkeypatch):
    dashboard_module, actions = _import_dashboard_module(monkeypatch)
    controller = dashboard_module.DashboardController()
    assert controller.catalogue.retained_tree_locks == Path("script-history-locks")

    assert len(controller.view.added_sub_interfaces) == 9

    controller.start()

    assert controller.view.shown is True
    assert controller.mcp.started is True
    assert controller.history.reload_count == 0
    assert controller.model.update_count == 1
    assert controller.catalogue.init_count == 1
    assert controller.view.scripts_active() is False
    assert controller.script_controller.model.service.install_snapshot.__self__ is controller
    assert ("Dashboard", "dashboard.application.started", "") in actions

    controller.view.window_size_changed.emit(900, 600)
    assert controller.model.window_size == (900, 600)
    controller.view.f5_pressed.emit()
    assert controller.model.update_count == 2
    assert not any(action[1] == "dashboard.f5.pressed" for action in actions)

    controller.view.stackedWidget.widgets[3] = types.SimpleNamespace(window_name="Catalogue")
    controller.view.stackedWidget.currentChanged.emit(3)
    assert not any(action[1] == "dashboard.page.changed" for action in actions)


def test_open_search_page_switches_view_and_logs_scope(monkeypatch):
    dashboard_module, actions = _import_dashboard_module(monkeypatch)
    controller = dashboard_module.DashboardController()

    controller._DashboardController__open_search_page()
    assert controller.searcher.open_calls[-1] is None
    assert controller.view.switched_to is controller.searcher.view
    assert not any(action[1] == "search.page.opened" for action in actions)

    snap = types.SimpleNamespace(name="snap-1")
    controller._DashboardController__open_search_page(snap)
    assert controller.searcher.open_calls[-1] is snap
    assert not any(action[1] == "search.page.opened" for action in actions)


def test_update_started_and_complete_toggle_all_states(monkeypatch):
    dashboard_module, actions = _import_dashboard_module(monkeypatch)
    controller = dashboard_module.DashboardController()

    controller._DashboardController__handle_update_started("Reading")
    assert controller.home.view.states[-1] == "UPDATING"
    assert controller.catalogue.view.states[-1] == "UPDATING"
    assert controller.searcher.view.states[-1] == "UPDATING"
    assert controller.history.view.states[-1] == "UPDATING"
    assert controller.backup.view.states[-1] == "UPDATING"
    assert controller.help.view.states[-1] == "UPDATING"
    assert controller.settings.view.states[-1] == "UPDATING"
    assert not any(action[1] == "dashboard.refresh.started" for action in actions)

    controller._DashboardController__handle_update_complete()
    assert controller.home.view.states[-1] == "DISPLAYING"
    assert controller.catalogue.view.states[-1] == "DISPLAYING"
    assert controller.searcher.view.states[-1] == "DISPLAYING"
    assert controller.history.view.states[-1] == "DISPLAYING"
    assert controller.backup.view.states[-1] == "DISPLAYING"
    assert controller.help.view.states[-1] == "DISPLAYING"
    assert controller.settings.view.states[-1] == "DISPLAYING"
    assert not any(action[1] == "dashboard.refresh.completed" for action in actions)


def test_settings_view_shows_and_cancels_a_waiting_operation(monkeypatch):
    dashboard_module, _ = _import_dashboard_module(monkeypatch)
    controller = dashboard_module.DashboardController()
    controller.start()
    settings = controller.settings.view

    controller.model.signal_on_update_started.emit("Cleaning backup folder")
    assert settings.states[-1] == "UPDATING"
    assert settings.text[-1] == "Cleaning backup folder"

    controller.model.signal_on_operation_update.emit(
        dashboard_module.SnapshotOperationUpdate(
            dashboard_module.SnapshotOperationPhase.WAITING_FOR_CATALOGUE
        )
    )
    assert settings.wait_enabled
    settings.update_cancel_requested.emit()
    assert controller.model.cancel_count == 1

    controller.model.signal_on_operation_update.emit(
        dashboard_module.SnapshotOperationUpdate(
            dashboard_module.SnapshotOperationPhase.PUBLISHING, 50, "archive"
        )
    )
    assert not settings.wait_enabled
    assert settings.progress[-1] == 50
    assert settings.detail == "archive"


def test_handle_data_updated_distributes_worker_data(monkeypatch):
    dashboard_module, actions = _import_dashboard_module(monkeypatch)
    controller = dashboard_module.DashboardController()

    data = types.SimpleNamespace(
        snapshots=["s1", "s2", "s3"],
        home_statistics=object(),
        backup_count=2,
        backups=["archive"],
        unreadable_snapshots=(("/broken", "Invalid JSON"),),
        associated_folder_availability={},
        installed_copy_paths={},
    )
    controller._DashboardController__handle_data_updated(data)

    assert controller.cached_data is data
    assert (
        controller.catalogue.update_data_calls[0].unreadable_snapshots == data.unreadable_snapshots
    )
    assert len(controller.catalogue.update_data_calls) == 1
    assert len(controller.home.update_data_calls) == 1
    assert controller.catalogue.update_data_calls[0].snapshot_list == ["s1", "s2", "s3"]
    assert controller.catalogue.update_data_calls[0] is controller.home.update_data_calls[0]
    assert controller.home.update_data_calls[0].home_statistics is data.home_statistics
    assert controller.home.update_data_calls[0].backup_count == 2
    assert controller.searcher.snapshots is data.snapshots
    assert controller.history.reload_count == 0
    assert controller.backup.update_data_calls == 1
    assert controller.backup.backups is data.backups
    assert not any(action[1] == "dashboard.data.loaded" for action in actions)


def test_catalogue_invalidation_clears_previous_views(monkeypatch):
    dashboard_module, _ = _import_dashboard_module(monkeypatch)
    controller = dashboard_module.DashboardController()
    controller.start()
    data = types.SimpleNamespace(
        snapshots=["old"],
        home_statistics=None,
        backup_count=1,
        backups=["archive"],
        unreadable_snapshots=(("/broken", "bad JSON"),),
        associated_folder_availability={},
        installed_copy_paths={},
    )
    controller.model.signal_on_updated_data_available.emit(data)
    controller.model.signal_on_catalogue_invalidated.emit()

    assert controller.cached_data is None
    assert controller.catalogue.update_data_calls[-1].snapshot_list == []
    assert controller.home.update_data_calls[-1].snapshot_list == []
    assert controller.searcher.snapshots == []
    assert controller.searcher.scope_reset
    assert controller.backup.update_data_calls == 2
    assert controller.backup.backups == []


def test_backup_path_change_clears_old_rows_even_when_listing_fails(monkeypatch):
    dashboard_module, _ = _import_dashboard_module(monkeypatch)
    controller = dashboard_module.DashboardController()
    controller.start()
    data = types.SimpleNamespace(
        snapshots=[],
        home_statistics=None,
        backup_count=1,
        backups=["old archive"],
        unreadable_snapshots=(),
        associated_folder_availability={},
        installed_copy_paths={},
    )
    controller.model.signal_on_updated_data_available.emit(data)
    assert controller.backup.backups == ["old archive"]

    controller.settings.model.backup_path_updated.emit("new backup folder")
    assert controller.backup.backups == []
    data.backups = None
    controller.model.signal_on_updated_data_available.emit(data)
    assert controller.backup.backups == []
