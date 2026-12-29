import importlib.util
import sys
import types
from pathlib import Path

from snappy.core.snap.domain import BackupType


def test_setting_controller(monkeypatch, tmp_path):
    actions = []

    def fake_log(category, action_type, details):
        actions.append((category, action_type, details))

    # Mock QDesktopServices and QProcess
    import PySide6.QtCore
    import PySide6.QtGui

    opened = []
    processes = []

    class FakeQDS:
        @classmethod
        def openUrl(cls, u):
            opened.append(str(u))

    class FakeProcess:
        @classmethod
        def startDetached(cls, cmd, args):
            processes.append((cmd, args))
            return True, 123

    monkeypatch.setattr(PySide6.QtGui, "QDesktopServices", FakeQDS)
    monkeypatch.setattr(PySide6.QtCore, "QProcess", FakeProcess)

    # Mock QApplication
    import PySide6.QtWidgets

    quits = []

    class FakeAppInst:
        def quit(self):
            quits.append(1)

        def processEvents(self, *args, **kwargs):
            pass

    class FakeQApp:
        @classmethod
        def instance(cls):
            return FakeAppInst()

    monkeypatch.setattr(PySide6.QtWidgets, "QApplication", FakeQApp)

    # Mock MessageBox
    import qfluentwidgets

    class FakeMessageBox:
        res = True

        def __init__(self, t, d, parent=None):
            pass

        def exec_(self):
            return self.res

    monkeypatch.setattr(qfluentwidgets, "MessageBox", FakeMessageBox)

    # Mock QFileDialog
    backup_dir = tmp_path / "custom-backups"
    backup_dir.mkdir()
    default_backup_dir = tmp_path / "default-backups"
    default_backup_dir.mkdir()
    managed_backup = backup_dir / "backup_beforeDelete_id_sd_20260831_120000.zip"
    exported_backup = backup_dir / "export_id_sd_20260831_120001.zip"
    unknown_backup = backup_dir / "backup_unknown.zip"
    unrelated_file = backup_dir / "notes.txt"
    default_backup = default_backup_dir / "backup_default_id_sd_20260831_120002.zip"
    for path in (
        managed_backup,
        exported_backup,
        unknown_backup,
        unrelated_file,
        default_backup,
    ):
        path.touch()

    class FakeQFileDialog:
        ret = str(backup_dir)

        @classmethod
        def getExistingDirectory(cls, *args):
            return cls.ret

    monkeypatch.setattr("PySide6.QtWidgets.QFileDialog", FakeQFileDialog)

    msgs = []

    # Mock AboutMessageBox
    about_mod = types.ModuleType("pylizlib.qtfw.widgets.dialog.about")

    class FakeAbout:
        def __init__(self, *args):
            pass

        def exec_(self):
            return True

    about_mod.AboutMessageBox = FakeAbout
    monkeypatch.setitem(sys.modules, "pylizlib.qtfw.widgets.dialog.about", about_mod)

    class FakeSignal:
        def __init__(self):
            self.c = None

        def connect(self, f):
            self.c = f

        def emit(self, *args):
            self.c(*args) if self.c else None

    # Mock app_settings
    app_mod = types.ModuleType("snappy.application.app")

    class FakeConfigItem:
        def __init__(self, key):
            self.key = key
            self.valueChanged = FakeSignal()

    class ASK:
        catalogue_path = FakeConfigItem("c")
        catalogue_remote_enabled = FakeConfigItem("catalogue-remote-enabled")
        catalogue_remote_filesystem = FakeConfigItem("catalogue-remote-filesystem")
        catalogue_remote_source = FakeConfigItem("catalogue-remote-source")
        catalogue_remote_id = FakeConfigItem("catalogue-remote-id")
        backup_path = FakeConfigItem("b")
        backup_before_install = FakeConfigItem("bi")
        backup_before_edit = FakeConfigItem("be")
        backup_before_delete = FakeConfigItem("bd")
        clear_snap_attached_folders_before_install = FakeConfigItem("cb")
        start_with_system = FakeConfigItem("sws")
        app_log_compression = FakeConfigItem("log-compression")
        app_log_retention_days = FakeConfigItem("log-retention")
        ui_scale = FakeConfigItem("ui-scale")

    class AS:
        def __init__(self):
            self.values = {
                "b": str(backup_dir),
                "c": str(tmp_path / "catalogue"),
                "catalogue-remote-enabled": False,
            }

        def set(self, k, v):
            key = k.key if hasattr(k, "key") else k
            self.values[key] = v

        def get(self, k):
            key = k.key if hasattr(k, "key") else k
            return self.values.get(key)

    settings = AS()
    app_mod.AppSettings = ASK
    app_mod.app_settings = settings
    app_mod.snap_settings = types.SimpleNamespace(backup_path=None)
    app_mod.PATH_BACKUPS = default_backup_dir
    app_mod.RESOURCE_ID_LOGO = "logo.png"

    class FakeApp:
        path = "/app_path"
        name = "app"
        version = "1.0"

    app_mod.app = FakeApp()
    monkeypatch.setitem(sys.modules, "snappy.application.app", app_mod)

    catalogue_config_mod = types.ModuleType("snappy.model.catalogue.configuration")
    catalogue_config_mod.PreparedCatalogueConfiguration = type(
        "PreparedCatalogueConfiguration", (), {}
    )
    catalogue_config_mod.prepare_catalogue_configuration = lambda *_args, **_kwargs: None
    catalogue_config_mod.save_catalogue_configuration = lambda _configuration: None
    monkeypatch.setitem(sys.modules, "snappy.model.catalogue.configuration", catalogue_config_mod)

    # Mock View & Model
    view_mod = types.ModuleType("snappy.view.settings.page")

    class FakeCard:
        def setContent(self, c):
            pass

    class FakeView:
        def __init__(self):
            self.signal_request_update = FakeSignal()
            self.signal_configure_custom_fields = FakeSignal()
            self.signal_ask_catalogue_path = FakeSignal()
            self.signal_ask_backup_path = FakeSignal()
            self.signal_open_dir_request = FakeSignal()
            self.signal_clear_backups_request = FakeSignal()
            self.signal_clear_history_request = FakeSignal()
            self.signal_clear_mcp_history_request = FakeSignal()
            self.signal_open_about_dialog_request = FakeSignal()
            self.signal_language_changed = FakeSignal()
            self.signal_theme_changed = FakeSignal()
            self.card_general_catalogue = FakeCard()
            self.card_backup_path = FakeCard()

        def update_catalogue_path(self, path):
            pass

        def update_backup_path(self, path):
            pass

    view_mod.WidgetSettings = FakeView
    monkeypatch.setitem(sys.modules, "snappy.view.settings.page", view_mod)

    dash_mod = types.ModuleType("snappy.model.dashboard")

    class FakeCat:
        def __init__(self):
            self.path_catalogue = tmp_path / "catalogue"
            self.remote_identity = None
            self.settings = app_mod.snap_settings
            self.list_calls = []
            self.deleted_paths = []
            self.list_error = None
            self.cleanup_plan = None
            self.applied_cleanup_plan = None
            self.backups = [
                types.SimpleNamespace(
                    file_name=managed_backup.name,
                    path=managed_backup,
                    is_export=False,
                    backup_type=BackupType.SNAPSHOT_DIRECTORY,
                ),
                types.SimpleNamespace(
                    file_name=exported_backup.name,
                    path=exported_backup,
                    is_export=True,
                    backup_type=BackupType.SNAPSHOT_DIRECTORY,
                ),
                types.SimpleNamespace(
                    file_name=unknown_backup.name,
                    path=unknown_backup,
                    is_export=False,
                    backup_type=None,
                ),
            ]

        def set_catalogue_path(self, p):
            pass

        def get_backup_cleanup_plan(self):
            path = self.settings.backup_path
            paths = (managed_backup,) if path.exists() and self.list_backups(path) else ()
            self.cleanup_plan = types.SimpleNamespace(directory=path, paths=paths)
            return self.cleanup_plan

        def clear_managed_backups(self, *, expected_plan):
            self.applied_cleanup_plan = expected_plan
            for path in expected_plan.paths:
                self.delete_backup(path)
            return len(expected_plan.paths)

        def list_backups(self, path):
            self.list_calls.append(path)
            if self.list_error:
                raise self.list_error
            return self.backups

        def delete_backup(self, path):
            self.deleted_paths.append(path)
            path.unlink()

    class FakeDash:
        def __init__(self):
            self.snap_catalogue = FakeCat()
            self.operation_active = False
            self.pending = []
            self.rejected = 0
            self.catalogue_invalidations = 0

        def invalidate_catalogue_data(self):
            self.catalogue_invalidations += 1

        def run_heavy_operation(self, name, description, action, **options):
            if self.operation_active:
                self.rejected += 1
                return False
            self.operation_active = True
            self.pending.append((action, options))
            return True

        def run_next_operation(self):
            action, options = self.pending.pop(0)
            try:
                result = action()
            except Exception as error:
                msgs.append(options["error_msg_template"].format(error=str(error)))
                return
            finally:
                self.operation_active = False
            if on_result := options.get("on_result"):
                on_result(result)

        def update(self):
            pass

    dash_mod.DashboardModel = FakeDash
    monkeypatch.setitem(sys.modules, "snappy.model.dashboard", dash_mod)

    for name in ("snappy.model.setting", "snappy.controller.setting"):
        spec = importlib.util.find_spec(name)
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, name, module)
        spec.loader.exec_module(module)
    model_module = sys.modules["snappy.model.setting"]
    controller_module = sys.modules["snappy.controller.setting"]

    def translate(text, **kwargs):
        return text.format(**kwargs) if kwargs else text

    monkeypatch.setattr(controller_module, "tr", translate)
    monkeypatch.setattr(
        controller_module,
        "InfoBar",
        types.SimpleNamespace(success=lambda **_kwargs: None, info=lambda **_kwargs: None),
    )
    monkeypatch.setattr(model_module, "log_action", fake_log)
    monkeypatch.setattr(model_module.backup_commands, "log_action", fake_log)
    confirmations = []

    def confirm_operation(_parent, _title, _description, _action, sections):
        confirmations.append(sections)
        return FakeMessageBox.res

    monkeypatch.setattr(controller_module, "confirm_operation", confirm_operation)

    class FakeCatalogueStorageDialog:
        catalogue_path = str(tmp_path / "new-catalogue")
        is_remote = False

        def __init__(self, *_args):
            pass

        def exec(self):
            return True

    prepared_catalogue = types.SimpleNamespace(
        configuration=types.SimpleNamespace(
            path=Path(FakeCatalogueStorageDialog.catalogue_path), remote_identity=None
        ),
        catalogue=types.SimpleNamespace(
            path_catalogue=Path(FakeCatalogueStorageDialog.catalogue_path), remote_identity=None
        ),
        settings=types.SimpleNamespace(client_state_directory=None),
    )
    monkeypatch.setattr(controller_module, "CatalogueStorageDialog", FakeCatalogueStorageDialog)
    monkeypatch.setattr(
        model_module,
        "prepare_catalogue_configuration",
        lambda *_args, **_kwargs: prepared_catalogue,
    )
    monkeypatch.setattr(model_module, "save_catalogue_configuration", lambda _config: None)
    dash = FakeDash()
    ctrl = controller_module.SettingController(dash)

    from snappy.model.history import ActionType

    # theme/lang changed
    ctrl.view.signal_language_changed.emit()
    assert actions[-1][1] == ActionType.SETTINGS_RESTART_CONFIRMED
    assert len(processes) == 1
    assert len(quits) == 1

    class FrozenProcess:
        def setProcessEnvironment(self, environment):
            self.environment = environment

        def setProgram(self, program):
            self.program = program

        def setArguments(self, args):
            self.args = args

        def startDetached(self):
            processes.append(
                (self.program, self.args, self.environment.value("PYINSTALLER_RESET_ENVIRONMENT"))
            )
            return True

    with monkeypatch.context() as bundled:
        bundled.setattr(sys, "frozen", True, raising=False)
        bundled.setattr(sys, "executable", "/app/Snappy")
        bundled.setattr(sys, "argv", ["/app/Snappy", "--example"])
        bundled.setattr(controller_module, "QProcess", FrozenProcess)
        ctrl.view.signal_language_changed.emit()
        assert processes[-1] == ("/app/Snappy", ["--example"], "1")
        assert len(quits) == 2

    # ask cat
    ctrl.view.signal_ask_catalogue_path.emit()
    dash.run_next_operation()
    assert actions[-1][1] == ActionType.SETTINGS_CATALOGUE_PATH_CHANGED
    assert dash.catalogue_invalidations == 1

    # ask backup
    ctrl.view.signal_ask_backup_path.emit()
    assert actions[-1][1] == ActionType.SETTINGS_BACKUP_PATH_CHANGED
    assert settings.values["b"] == backup_dir
    assert app_mod.snap_settings.backup_path == backup_dir

    # Shared paths and cleanup must not change while another operation is running.
    dash.operation_active = True
    previous_settings = dict(settings.values)
    assert ctrl.model.set_catalogue_path("/busy-catalogue") is False
    assert ctrl.model.set_backup_path("/busy-backups") is False
    ctrl.view.signal_clear_backups_request.emit()
    assert dash.rejected == 1
    assert dash.pending == []
    assert settings.values == previous_settings
    assert dash.snap_catalogue.deleted_paths == []
    dash.operation_active = False

    # clear backups
    ctrl.view.signal_clear_backups_request.emit()
    assert dash.snap_catalogue.list_calls == []
    assert dash.snap_catalogue.deleted_paths == []
    assert dash.pending[0][1]["update_dashboard"] is False
    dash.run_next_operation()
    confirmed_plan = dash.snap_catalogue.cleanup_plan
    assert confirmations[-1][0].title == "Archives to delete"
    assert tuple(confirmations[-1][0].entries) == (managed_backup,)
    assert managed_backup.exists()
    assert dash.pending[0][1].get("update_dashboard", True)
    dash.run_next_operation()
    assert dash.snap_catalogue.applied_cleanup_plan is confirmed_plan
    assert actions[-1][1] == ActionType.SETTINGS_BACKUP_CLEANED
    assert actions[-1][2] == f"path={backup_dir}; deleted=1"
    assert dash.snap_catalogue.list_calls == [backup_dir]
    assert dash.snap_catalogue.deleted_paths == [managed_backup]
    assert not managed_backup.exists()
    assert exported_backup.exists()
    assert unknown_backup.exists()
    assert unrelated_file.exists()
    assert default_backup.exists()

    # open info dialog
    ctrl.view.signal_open_about_dialog_request.emit()

    # open directory
    old_exists = Path.exists
    Path.exists = lambda self: True
    ctrl.view.signal_open_dir_request.emit()
    assert len(opened) == 1
    Path.exists = old_exists

    # test cancel / None / errors
    FakeQFileDialog.ret = None
    FakeMessageBox.res = False

    list_calls_before_cancel = len(dash.snap_catalogue.list_calls)
    ctrl.view.signal_language_changed.emit()
    ctrl.view.signal_ask_catalogue_path.emit()
    ctrl.view.signal_ask_backup_path.emit()
    ctrl.view.signal_clear_backups_request.emit()
    dash.run_next_operation()
    assert len(dash.snap_catalogue.list_calls) == list_calls_before_cancel + 1
    assert dash.pending == []

    # info dialog fail
    FakeAbout.exec_ = lambda self: False
    ctrl.view.signal_open_about_dialog_request.emit()

    # test clear backups error
    FakeMessageBox.res = True
    dash.snap_catalogue.list_error = OSError("list fail")
    ctrl.view.signal_clear_backups_request.emit()
    dash.run_next_operation()
    assert "list fail" in msgs[-1]
    assert not dash.operation_active

    # A missing configured directory is treated as an empty backup folder.
    dash.snap_catalogue.list_error = None
    missing_dir = tmp_path / "missing-backups"
    settings.values["b"] = missing_dir
    app_mod.snap_settings.backup_path = missing_dir
    list_calls_before_missing = len(dash.snap_catalogue.list_calls)
    ctrl.view.signal_clear_backups_request.emit()
    dash.run_next_operation()
    assert len(dash.snap_catalogue.list_calls) == list_calls_before_missing
    assert dash.pending == []
