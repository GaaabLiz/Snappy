import importlib.util
import sys
import types
from pathlib import Path

from pylizlib.core.os.snap import BackupType, SnapshotBackupInfo


def test_backup_controller(monkeypatch):
    # Mock action history
    import snappy.model.history as hist_mod

    actions = []

    def fake_log(category, action_type, details):
        actions.append((category, action_type, details))

    msgs = []

    # Mock View & Signals
    view_mod = types.ModuleType("snappy.view.backup")

    class FakeSignal:
        def __init__(self):
            self.c = None

        def connect(self, f):
            self.c = f

        def emit(self, *args):
            self.c(*args) if self.c else None

    class FakeView:
        def __init__(self, _model=None):
            self.signal_create_requested = FakeSignal()
            self.signal_open_requested = FakeSignal()
            self.signal_restore_requested = FakeSignal()
            self.signal_recover_requested = FakeSignal()
            self.signal_delete_requested = FakeSignal()
            self.reloaded = False

        def set_snapshots(self, snapshots):
            self.snapshots = snapshots

        def reload_data(self):
            self.reloaded = True

    view_mod.BackupView = FakeView
    monkeypatch.setitem(sys.modules, "snappy.view.backup", view_mod)

    model_mod = types.ModuleType("snappy.model.backup")

    class FakeModel:
        def set_backups(self, backups):
            self.backups = backups

        def get_all_backups(self, p):
            return []

    model_mod.BackupModel = FakeModel
    monkeypatch.setitem(sys.modules, "snappy.model.backup", model_mod)

    dashboard_mod = types.ModuleType("snappy.model.dashboard")
    dashboard_mod.DashboardModel = type("DashboardModel", (), {})
    monkeypatch.setitem(sys.modules, "snappy.model.dashboard", dashboard_mod)

    # Fake catalogue
    class FakeCat:
        path_catalogue = Path("/catalogue")

        def __init__(self):
            self.settings = types.SimpleNamespace(backup_path=Path("/a/b"))
            self.restore_calls = []
            self.delete_calls = []

        def get_restore_plan(self, path, *, alternative_directory):
            target = types.SimpleNamespace(
                path=alternative_directory / "1-folder"
                if alternative_directory
                else Path("/local/folder"),
                original_path="/local/folder",
                replaces_existing=alternative_directory is None,
            )
            return types.SimpleNamespace(
                archive_path=path,
                archive_created_at=None,
                backup_type=BackupType.ASSOCIATED_DIRECTORIES,
                snapshot_id="sample",
                targets=(target,),
            )

        def restore_backup_from_plan(self, plan):
            self.restore_calls.append(plan.archive_path)
            if "error" in str(plan.archive_path):
                raise Exception("fail restore")

        def delete_backup(self, p):
            self.delete_calls.append(p)
            if "error" in str(p):
                raise Exception("fail delete")

    class FakeDash:
        def __init__(self, catalogue):
            self.snap_catalogue = catalogue
            self.operation_active = False
            self.pending = []
            self.refreshes = 0
            self.rejected = 0

        def run_heavy_operation(self, name, description, action, **options):
            if self.operation_active:
                self.rejected += 1
                return False
            self.operation_active = True
            self.pending.append((name, description, action, options))
            return True

        def finish_next(self):
            name, description, action, options = self.pending.pop(0)
            self.operation_active = False
            try:
                result = action()
            except Exception as error:
                msgs.append(options["error_msg_template"].format(error=str(error)))
            else:
                if options["update_dashboard"]:
                    self.refreshes += 1
                if callback := options.get("on_result"):
                    callback(result)
            return name, description, options

    # Mock QDesktopServices
    opened = []

    class FakeQDS:
        @classmethod
        def openUrl(cls, u):
            opened.append(u.toLocalFile())

    confirmations = []
    accepted = True

    def confirm_operation(_parent, title, _description, button, details):
        confirmations.append((title, button, details))
        return accepted

    # Import Controller
    name = "snappy.controller.backup"
    spec = importlib.util.find_spec(name)
    backup_module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, backup_module)
    spec.loader.exec_module(backup_module)

    def translate(text, **kwargs):
        return text.format(**kwargs) if kwargs else text

    monkeypatch.setattr(backup_module, "tr", translate)
    monkeypatch.setattr(backup_module, "log_action", fake_log)
    monkeypatch.setattr(backup_module, "QDesktopServices", FakeQDS)
    monkeypatch.setattr(backup_module, "confirm_operation", confirm_operation)
    monkeypatch.setattr(
        backup_module,
        "QFileDialog",
        types.SimpleNamespace(getExistingDirectory=lambda *_: "/recovery"),
    )
    monkeypatch.setattr(backup_module.backup_commands, "tr", translate)
    monkeypatch.setattr(backup_module.backup_commands, "log_action", fake_log)

    cat = FakeCat()
    dash = FakeDash(cat)
    ctrl = backup_module.BackupController(dash, lambda *_: None)

    events = []

    def perform(catalogue, event, operation):
        result = operation()
        events.append(event)
        return result

    ctrl.scripts = types.SimpleNamespace(perform=perform)

    # update_data
    ctrl.update_data([])
    assert ctrl.model.backups == []
    assert ctrl.view.reloaded

    # test __handle_open
    b1 = SnapshotBackupInfo(
        file_name="f1",
        path=Path("/a/b/f1"),
        snapshot_id=None,
        backup_type=None,
        created_at=None,
        prefix="",
        is_export=False,
    )
    ctrl.view.signal_open_requested.emit(b1)
    assert opened == ["/a/b"]
    assert actions[-1][1] == hist_mod.ActionType.BACKUP_OPENED_IN_FINDER

    # test __handle_restore
    ctrl.view.signal_restore_requested.emit(b1)
    assert cat.restore_calls == []
    _, _, preview_options = dash.finish_next()
    assert preview_options["update_dashboard"] is False
    sections = confirmations[-1][2]
    assert sections[0].title == "Source archive"
    assert sections[0].entries == [b1.path]
    assert sections[1].title == "Destinations to replace"
    assert sections[1].entries == [str(Path("/local/folder"))]
    assert cat.restore_calls == []
    name, _, options = dash.finish_next()
    assert name == "Restore backup"
    assert options["update_dashboard"] is True
    assert cat.restore_calls == [b1.path]
    assert actions[-1][1] == hist_mod.ActionType.BACKUP_RESTORED

    # test __handle_delete
    ctrl.view.signal_delete_requested.emit(b1)
    assert cat.delete_calls == []
    name, _, options = dash.finish_next()
    assert name == "Delete backup"
    assert options["update_dashboard"] is True
    assert cat.delete_calls == [b1.path]
    assert actions[-1][1] == hist_mod.ActionType.BACKUP_DELETED
    assert len(events) == 1
    assert events[0].trigger.value == "backup_deleted"
    assert events[0].archive == b1.path
    assert dash.refreshes == 2

    ctrl.view.signal_recover_requested.emit(b1)
    dash.finish_next()
    assert confirmations[-1][1] == "Recover"
    assert confirmations[-1][2][1].title == "Destinations to create"
    assert confirmations[-1][2][1].entries == [
        f"{Path('/local/folder')} → {Path('/recovery/1-folder')}"
    ]
    dash.finish_next()
    assert cat.restore_calls == [b1.path, b1.path]

    # test MessageBox cancel
    accepted = False
    ctrl.view.signal_restore_requested.emit(b1)
    dash.finish_next()
    ctrl.view.signal_delete_requested.emit(b1)
    assert dash.pending == []

    dash.operation_active = True
    accepted = True
    ctrl.view.signal_restore_requested.emit(b1)
    ctrl.view.signal_delete_requested.emit(b1)
    assert dash.rejected == 2
    assert dash.pending == []
    dash.operation_active = False

    # test exceptions
    accepted = True
    b_err = SnapshotBackupInfo(
        file_name="error",
        path=Path("/a/b/error"),
        snapshot_id=None,
        backup_type=None,
        created_at=None,
        prefix="",
        is_export=False,
    )
    ctrl.view.signal_restore_requested.emit(b_err)
    dash.finish_next()
    dash.finish_next()
    assert "fail restore" in msgs[-1]

    ctrl.view.signal_delete_requested.emit(b_err)
    dash.finish_next()
    assert "fail delete" in msgs[-1]
    assert not dash.operation_active

    # A queued action must still use the backup folder configured at execution.
    restores = list(cat.restore_calls)
    deletes = list(cat.delete_calls)
    recorded_actions = list(actions)
    opened_folders = list(opened)
    ctrl.view.signal_restore_requested.emit(b1)
    dash.finish_next()
    cat.settings.backup_path = Path("/new/backups")
    dash.finish_next()
    cat.settings.backup_path = b1.path.parent
    ctrl.view.signal_delete_requested.emit(b1)
    cat.settings.backup_path = Path("/new/backups")
    dash.finish_next()
    ctrl.view.signal_open_requested.emit(b1)
    assert cat.restore_calls == restores
    assert cat.delete_calls == deletes
    assert actions == recorded_actions
    assert opened == opened_folders
    assert "The backup folder changed" in msgs[-1]
    cat.settings.backup_path = b1.path.parent

    # open exception
    def fake_openUrl_err(u):
        raise Exception("open error")

    FakeQDS.openUrl = fake_openUrl_err
    ctrl.view.signal_open_requested.emit(b_err)
    # just asserts it doesn't crash
