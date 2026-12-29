import importlib.util
import sys
import types
from pathlib import Path

import pytest


def _import_dashboard_model_module(monkeypatch):
    logs = {"info": [], "debug": [], "error": []}

    class FakeSignal:
        def __init__(self, *_args, **_kwargs):
            self._slots = []

        def connect(self, slot):
            self._slots.append(slot)

        def emit(self, *args, **kwargs):
            for slot in list(self._slots):
                slot(*args, **kwargs)

    class FakeQObject:
        pass

    class FakeOperation:
        def __init__(self, tasks, operation_info):
            self.tasks = tasks
            self.operation_info = operation_info
            self._results = {}

        def get_task_result_by_id(self, task_id):
            return self._results[task_id]

    class FakeOperationInfo:
        def __init__(self, name, description, delay_each_task=0):
            self.name = name
            self.description = description
            self.delay_each_task = delay_each_task

    class FakeRunnerStatistics:
        def __init__(self, operations=None, failed=False, first_error="boom"):
            self.operations = operations or []
            self._failed = failed
            self._first_error = first_error

        def has_ops_failed(self):
            return self._failed

        def get_first_error(self):
            return self._first_error

    class FakeOperationRunner:
        instances = []

        def __init__(self, abort_all_on_error):
            self.abort_all_on_error = abort_all_on_error
            self.runner_start = FakeSignal()
            self.runner_stop = FakeSignal()
            self.runner_finish = FakeSignal()
            self.runner_update_progress = FakeSignal()
            self.task_update_message = FakeSignal()
            self.clear_count = 0
            self.added_ops = []
            self.start_count = 0
            self.instances.append(self)

        def clear(self):
            self.clear_count += 1

        def add(self, op):
            self.added_ops.append(op)

        def start(self):
            self.start_count += 1

    class FakeSnapshotCatalogue:
        def __init__(self, path_catalogue, settings):
            self.path_catalogue = path_catalogue
            self.settings = settings

    class FakeTask:
        next_id = 1

        def __init__(self, name="task"):
            self.name = name
            self.id = f"t{FakeTask.next_id}"
            FakeTask.next_id += 1

    class FakeTaskGetMonitoredSoftware(FakeTask):
        def __init__(self):
            super().__init__("monitored")

    class FakeCatalogueTask(FakeTask):
        def __init__(self, name, action, on_update):
            super().__init__(name)
            self.action = action
            self.on_update = on_update
            self.result = None
            self.prepare()

        def prepare(self):
            self.cancellation_requested = False

        def request_cancellation(self):
            self.cancellation_requested = True

    class FakeTaskGetSnapshots(FakeCatalogueTask):
        def __init__(self, catalogue):
            super().__init__("snapshots", None, None)
            self.catalogue = catalogue

    class FakeSnappyData:
        def __init__(
            self,
            snapshots=None,
            monitored_software=None,
            home_statistics=None,
            backup_count=None,
            backups=None,
            unreadable_snapshots=(),
            associated_folder_availability=None,
            installed_copy_paths=None,
        ):
            self.snapshots = snapshots
            self.monitored_software = monitored_software
            self.home_statistics = home_statistics
            self.backup_count = backup_count
            self.backups = backups
            self.unreadable_snapshots = unreadable_snapshots
            self.associated_folder_availability = associated_folder_availability or {}
            self.installed_copy_paths = installed_copy_paths or {}

    fake_qtcore = types.ModuleType("PySide6.QtCore")
    fake_qtcore.QObject = FakeQObject
    fake_qtcore.Signal = FakeSignal
    fake_qtcore.Slot = lambda *_args: lambda slot: slot

    fake_runner_module = types.ModuleType("pylizlib.qt.handler.operation_runner")
    fake_runner_module.OperationRunner = FakeOperationRunner
    fake_runner_module.RunnerStatistics = FakeRunnerStatistics

    class FakeGenericTask:
        def __init__(self, name, func):
            pass

    fake_operation_core_module = types.ModuleType("pylizlib.qt.handler.operation_core")
    fake_operation_core_module.Operation = FakeOperation
    fake_operation_core_module.Task = object  # or some fake task class if needed
    fake_operation_core_module.GenericTask = FakeGenericTask

    fake_operation_domain_module = types.ModuleType("pylizlib.qt.handler.operation_domain")
    fake_operation_domain_module.OperationInfo = FakeOperationInfo

    fake_snap_module = types.ModuleType("snappy.core.snap")
    fake_snap_module.SnapshotCatalogue = FakeSnapshotCatalogue
    fake_snap_module.SnapshotInstallMetadataError = type(
        "SnapshotInstallMetadataError", (Exception,), {}
    )

    fake_data_module = types.ModuleType("snappy.domain.data")
    fake_data_module.SnappyData = FakeSnappyData

    fake_update_module = types.ModuleType("snappy.model.snappy_update")
    fake_update_module.TaskGetMonitoredSoftware = FakeTaskGetMonitoredSoftware
    fake_update_module.TaskGetSnapshots = FakeTaskGetSnapshots

    fake_view_module = types.ModuleType("snappy.view.dashboard")

    class FakeDashboardView:
        pass

    fake_view_module.DashboardView = FakeDashboardView

    fake_app_module = types.ModuleType("snappy.application.app")

    class FakeAppSettings:
        @staticmethod
        def get(_key):
            return str(Path.cwd() / "catalogue")

    class FakeAppSettingsKeys:
        catalogue_path = "catalogue_path"
        startup_screen = "startup_screen"

    fake_app_module.app_settings = FakeAppSettings()
    fake_app_module.AppSettings = FakeAppSettingsKeys
    fake_app_module.PATH_BACKUPS = "/tmp/backups"
    fake_app_module.snap_settings = "snap-settings"

    fake_catalogue_config_module = types.ModuleType("snappy.model.catalogue.configuration")

    def fake_catalogue_from_saved_configuration():
        path = Path(fake_app_module.app_settings.get("catalogue_path"))
        if not path.is_absolute():
            raise ValueError("Choose an absolute catalogue path.")
        return FakeSnapshotCatalogue(path, fake_app_module.snap_settings)

    fake_catalogue_config_module.catalogue_from_saved_configuration = (
        fake_catalogue_from_saved_configuration
    )
    fake_catalogue_config_module.app_settings = fake_app_module.app_settings

    fake_i18n_module = types.ModuleType("snappy.application.i18n")
    fake_i18n_module.tr = lambda key, **kwargs: key.format(**kwargs) if kwargs else key

    fake_ui_mode_module = types.ModuleType("pylizlib.qt.domain.view")
    fake_ui_mode_module.UiWidgetMode = types.SimpleNamespace()

    fake_logger_module = types.ModuleType("loguru")
    fake_logger_module.logger = types.SimpleNamespace(
        info=lambda msg: logs["info"].append(msg),
        debug=lambda msg: logs["debug"].append(msg),
        error=lambda msg: logs["error"].append(msg),
    )

    monkeypatch.setitem(sys.modules, "PySide6.QtCore", fake_qtcore)
    monkeypatch.setitem(sys.modules, "pylizlib.qt.handler.operation_runner", fake_runner_module)
    monkeypatch.setitem(
        sys.modules, "pylizlib.qt.handler.operation_core", fake_operation_core_module
    )
    monkeypatch.setitem(
        sys.modules, "pylizlib.qt.handler.operation_domain", fake_operation_domain_module
    )
    monkeypatch.setitem(sys.modules, "snappy.core.snap", fake_snap_module)
    monkeypatch.setitem(sys.modules, "snappy.domain.data", fake_data_module)
    monkeypatch.setitem(sys.modules, "snappy.model.snappy_update", fake_update_module)
    monkeypatch.setitem(sys.modules, "snappy.view.dashboard", fake_view_module)
    monkeypatch.setitem(sys.modules, "snappy.application.app", fake_app_module)
    monkeypatch.setitem(
        sys.modules, "snappy.model.catalogue.configuration", fake_catalogue_config_module
    )
    monkeypatch.setitem(sys.modules, "snappy.application.i18n", fake_i18n_module)
    monkeypatch.setitem(sys.modules, "pylizlib.qt.domain.view", fake_ui_mode_module)
    monkeypatch.setitem(sys.modules, "loguru", fake_logger_module)

    fake_catalogue_task_module = types.ModuleType("snappy.model.catalogue.tasks")
    fake_catalogue_task_module.CatalogueTask = FakeCatalogueTask
    monkeypatch.setitem(sys.modules, "snappy.model.catalogue.tasks", fake_catalogue_task_module)

    for name in ("snappy.model.catalogue.operations", "snappy.model.dashboard"):
        spec = importlib.util.find_spec(name)
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, name, module)
        spec.loader.exec_module(module)

    return sys.modules["snappy.model.dashboard"], logs


def test_update_builds_operation_and_starts_runner(monkeypatch):
    dashboard_model_module, _logs = _import_dashboard_model_module(monkeypatch)
    model = dashboard_model_module.DashboardModel()

    model.update()
    assert model.operation_active
    assert not model.update()
    assert not model.run_heavy_operation("delete", "Deleting", lambda: None)

    assert model.runner.clear_count == 1
    assert len(model.runner.added_ops) == 1
    assert model.runner.start_count == 1

    operation = model.runner.added_ops[0]
    assert operation.tasks == [model.task_snap]
    assert operation.operation_info is model.operation_info


def test_on_runner_started_emits_signal(monkeypatch):
    dashboard_model_module, _logs = _import_dashboard_model_module(monkeypatch)
    model = dashboard_model_module.DashboardModel()

    calls = []
    model.signal_on_update_started.connect(calls.append)

    model.on_runner_started()
    assert calls == ["Updating dashboard data..."]


def test_on_runner_finished_success_emits_data_and_caches(monkeypatch):
    dashboard_model_module, _logs = _import_dashboard_model_module(monkeypatch)
    model = dashboard_model_module.DashboardModel()

    overview = types.SimpleNamespace(
        snapshots=["s1"], statistics=object(), backup_count=2, backups=["archive"]
    )
    fake_operation = types.SimpleNamespace(
        get_task_result_by_id={model.task_snap.id: (overview, {}, {})}.__getitem__,
    )
    stats = dashboard_model_module.RunnerStatistics(operations=[fake_operation], failed=False)

    received = []
    model.signal_on_updated_data_available.connect(lambda data: received.append(data))

    model.update()
    states = []
    model.signal_on_updated_data_available.connect(
        lambda _data: states.append(model.operation_active)
    )
    model.signal_on_update_complete.connect(lambda: states.append(model.operation_active))
    model.on_runner_finished(stats)
    assert states == [True, False]

    assert len(received) == 1
    assert received[0].snapshots == ["s1"]
    assert received[0].monitored_software == []
    assert received[0].home_statistics is overview.statistics
    assert received[0].backups is overview.backups
    assert received[0].backup_count == 2
    assert model.get_cached_data() is received[0]


def test_on_runner_finished_failure_logs_and_does_not_emit_data(monkeypatch):
    dashboard_model_module, logs = _import_dashboard_model_module(monkeypatch)
    model = dashboard_model_module.DashboardModel()

    stats = dashboard_model_module.RunnerStatistics(operations=[], failed=True, first_error="fatal")

    received = []
    model.signal_on_updated_data_available.connect(lambda data: received.append(data))
    errors = []
    events = []
    model.signal_on_update_complete.connect(lambda: events.append("complete"))
    model.signal_on_heavy_operation_error.connect(
        lambda title, message: (errors.append((title, message)), events.append("error"))
    )

    model.update()
    model.on_runner_finished(stats)

    assert received == []
    assert model.get_cached_data() is None
    assert any("fatal" in msg for msg in logs["error"])
    assert errors == [
        (
            "Update error",
            "Dashboard refresh failed. The displayed data may be outdated. Error: fatal",
        )
    ]
    assert events == ["complete", "error"]
    assert not model.operation_active


def test_update_logs_error_if_runner_add_raises(monkeypatch):
    dashboard_model_module, logs = _import_dashboard_model_module(monkeypatch)
    model = dashboard_model_module.DashboardModel()

    def raise_on_add(_op):
        raise RuntimeError("cannot add")

    model.runner.add = raise_on_add
    errors = []
    model.signal_on_heavy_operation_error.connect(
        lambda title, message: errors.append((title, message))
    )

    model.update()

    assert model.runner.start_count == 0
    assert any("cannot add" in msg for msg in logs["error"])
    assert "cannot add" in errors[-1][1]
    assert not model.operation_active


def test_failed_reload_after_catalogue_change_blocks_operations_until_retry(monkeypatch):
    dashboard_model_module, _logs = _import_dashboard_model_module(monkeypatch)
    model = dashboard_model_module.DashboardModel()
    model.cached_data = object()
    invalidations = []
    model.signal_on_catalogue_invalidated.connect(lambda: invalidations.append(True))

    model.invalidate_catalogue_data()
    model.update()
    model.on_runner_finished(dashboard_model_module.RunnerStatistics(failed=True))
    assert invalidations == [True]
    assert model.get_cached_data() is None
    assert not model.run_heavy_operation("Delete", "Deleting", lambda: None)

    overview = types.SimpleNamespace(snapshots=["new"], statistics=None, backup_count=0, backups=[])
    operation = types.SimpleNamespace(get_task_result_by_id=lambda _task_id: (overview, {}, {}))
    assert model.update()
    model.on_runner_finished(dashboard_model_module.RunnerStatistics(operations=[operation]))
    assert model.get_cached_data().snapshots == ["new"]
    assert model.run_heavy_operation("Delete", "Deleting", lambda: None)


def test_dashboard_model_on_runner_stopped(monkeypatch):
    """
    Test on_runner_stopped logs info.
    """
    dashboard_model_module, logs = _import_dashboard_model_module(monkeypatch)
    model = dashboard_model_module.DashboardModel()
    model.update()
    model.on_runner_stopped()
    assert model.operation_active
    assert any("Dashboard update stopped." in msg for msg in logs["info"])


def test_dashboard_model_run_heavy_operation_success_update(monkeypatch):
    module, _ = _import_dashboard_model_module(monkeypatch)
    model = module.DashboardModel()
    completed = []
    success_messages = []
    model.signal_on_update_complete.connect(lambda: completed.append(True))
    model.signal_on_heavy_operation_success.connect(
        lambda title, message: success_messages.append((title, message))
    )

    assert model.run_heavy_operation("op", "desc", lambda: None, "Success", "Did it")
    runner = module.OperationRunner.instances[-1]
    assert runner is not model.runner
    runner.runner_finish.emit(module.RunnerStatistics())

    assert success_messages == [("Success", "Did it")]
    assert model.runner.start_count == 1
    assert model.operation_active
    assert completed == []


def test_dashboard_model_run_heavy_operation_fail(monkeypatch):
    module, _ = _import_dashboard_model_module(monkeypatch)
    model = module.DashboardModel()
    error_messages = []
    model.signal_on_heavy_operation_error.connect(
        lambda title, message: error_messages.append((title, message))
    )

    assert model.run_heavy_operation("op", "desc", lambda: None, update_dashboard=False)
    runner = module.OperationRunner.instances[-1]
    runner.runner_finish.emit(module.RunnerStatistics(failed=True, first_error="Big Error"))

    assert error_messages == [("Error", "An error occurred: Big Error")]
    assert not model.operation_active


def test_dashboard_model_run_heavy_operation_success_no_update(monkeypatch):
    module, _ = _import_dashboard_model_module(monkeypatch)
    model = module.DashboardModel()
    completed = []
    model.signal_on_update_complete.connect(lambda: completed.append(True))

    assert model.run_heavy_operation("op", "desc", lambda: None, update_dashboard=False)
    runner = module.OperationRunner.instances[-1]
    runner.runner_finish.emit(module.RunnerStatistics())

    assert completed == [True]
    assert not model.operation_active


def test_heavy_operation_blocks_refresh_and_recovers_from_launch_error(monkeypatch):
    module, _ = _import_dashboard_model_module(monkeypatch)
    model = module.DashboardModel()
    results = []
    assert model.run_heavy_operation(
        "install", "Installing", lambda: None, on_result=results.append
    )
    assert model.operation_active
    assert not model.update()
    assert not model.run_heavy_operation("delete", "Deleting", lambda: None)
    action_runner = module.OperationRunner.instances[-1]
    action_runner.runner_finish.emit(module.RunnerStatistics(failed=True))
    assert model.operation_active
    assert model.runner.start_count == 1
    refresh = model.runner.added_ops[0]
    refresh._results[model.task_snap.id] = (
        types.SimpleNamespace(
            snapshots=[], statistics=None, backup_count=0, backups=[], unreadable_snapshots=()
        ),
        {},
        {},
    )
    model.runner.runner_finish.emit(module.RunnerStatistics(operations=[refresh]))
    assert not model.operation_active

    def fail_start():
        raise RuntimeError("cannot launch")

    notifications = []
    model.signal_on_heavy_operation_error.connect(
        lambda title, message: notifications.append(
            ("error", model.operation_active, title, message)
        )
    )
    model.signal_on_update_complete.connect(
        lambda: notifications.append(("complete", model.operation_active))
    )
    monkeypatch.setattr(module.OperationRunner, "start", lambda self: fail_start())
    assert not model.run_heavy_operation(
        "delete",
        "Deleting",
        lambda: None,
        error_msg_title="Delete error",
        error_msg_template="Delete failed: {error}",
        on_result=results.append,
    )
    assert notifications == [
        ("error", True, "Delete error", "Delete failed: cannot launch"),
        ("complete", False),
    ]
    assert results == []
    assert not model.operation_active
    assert model._operations._action_runners == []


@pytest.mark.parametrize("configured_path", ["", "  ", "catalogue"])
def test_dashboard_rejects_non_absolute_catalogue_before_construction(monkeypatch, configured_path):
    _module, _logs = _import_dashboard_model_module(monkeypatch)
    catalogue_config = sys.modules["snappy.model.catalogue.configuration"]
    monkeypatch.setattr(catalogue_config.app_settings, "get", lambda _key: configured_path)

    with pytest.raises(ValueError, match="absolute catalogue path"):
        _module.DashboardModel()
