import importlib.util
import sys
import types
from pathlib import Path
from unittest.mock import Mock

from snappy.core.snap import SnapDirAssociation, Snapshot, SnapshotOperationResult


def test_catalogue_controller(monkeypatch, tmp_path):
    # Mock MessageBox
    import qfluentwidgets

    confirmations = []

    class FakeMessageBox:
        res = True

        def __init__(self, t, d, parent=None):
            confirmations.append(d)

        def exec_(self):
            return self.res

    monkeypatch.setattr(qfluentwidgets, "MessageBox", FakeMessageBox)

    # Mock QFileDialog
    class FakeQFileDialog:
        ret = "/some/dir"
        zip_file = "/some/example.zip"
        export_file = "/some/catalogue.zip"

        @classmethod
        def getExistingDirectory(cls, *args):
            return cls.ret

        @classmethod
        def getOpenFileName(cls, *args):
            return cls.zip_file, ""

        @classmethod
        def getSaveFileName(cls, *args):
            return cls.export_file, ""

    monkeypatch.setattr("PySide6.QtWidgets.QFileDialog", FakeQFileDialog)

    class FakeQInputDialog:
        source_index = 0
        accepted = True

        @classmethod
        def getItem(cls, parent, title, text, labels, current, editable):
            return labels[cls.source_index], cls.accepted

    # Mock UiUtils
    import pylizlib.qtfw.util.ui

    msgs = []

    class FakeUiUtils:
        @classmethod
        def show_message(cls, t, text, parent=None):
            msgs.append(text)

    monkeypatch.setattr(pylizlib.qtfw.util.ui, "UiUtils", FakeUiUtils)

    # Mock DialogConfig
    dl_mod = types.ModuleType("snappy.view.catalogue.editing.dialog")

    class FakeSnapshot:
        def __init__(self, id, name):
            self.id = id
            self.name = name

    form_data = {
        "id": "d1",
        "name": "D1",
        "desc": "Description",
        "tags": ["test"],
        "custom_data": {"visible": "value"},
        "directories": ["/source/one"],
        "directories_changed": False,
    }

    class FakeDialogConfig:
        res = True
        duplicate_seed = None

        def __init__(self, _data, edit_mode, snapshot, parent=None, *, catalogue_path):
            self.output_data = form_data
            if snapshot is not None and not edit_mode:
                FakeDialogConfig.duplicate_seed = snapshot
                self.output_data = {
                    **form_data,
                    "id": snapshot.id,
                    "name": "Manual copy",
                    "custom_data": {"visible": "changed"},
                    "custom_data_remove": ("discard",),
                }

        def exec(self):
            return self.res

    dl_mod.DialogConfig = FakeDialogConfig
    monkeypatch.setitem(sys.modules, "snappy.view.catalogue.editing.dialog", dl_mod)

    # Mock log_action
    actions = []

    def fake_log(c, t, n):
        actions.append((c, t, n))

    # App Settings mock
    import snappy.application.app

    class AS:
        def get(self, k):
            return True

    monkeypatch.setattr(snappy.application.app, "app_settings", AS())

    class FakeApp:
        path = Path("/app")

    monkeypatch.setattr(snappy.application.app, "app", FakeApp())

    opened = []

    import PySide6.QtGui

    class FakeQDS:
        @classmethod
        def openUrl(cls, u):
            opened.append(str(u))

    monkeypatch.setattr(PySide6.QtGui, "QDesktopServices", FakeQDS)

    # Mock View & Model
    view_mod = types.ModuleType("snappy.view.catalogue.catalogue")

    class FakeSignal:
        def __init__(self):
            self.c = None

        def connect(self, f):
            self.c = f

        def emit(self, *args):
            self.c(*args) if self.c else None

    class FakeView:
        def __init__(self, m):
            self.m = m
            self.signal_create_requested = FakeSignal()
            self.signal_import_requested = FakeSignal()
            self.signal_export_catalogue_requested = FakeSignal()
            self.signal_open_catalogue_folder_requested = FakeSignal()
            self.signal_install_requested = FakeSignal()
            self.signal_edit_requested = FakeSignal()
            self.signal_delete_requested = FakeSignal()
            self.signal_open_folder_requested = FakeSignal()
            self.signal_duplicate_requested = FakeSignal()
            self.signal_review_local_requested = FakeSignal()
            self.signal_sort_requested = FakeSignal()
            self.signal_search_internal_content_all = FakeSignal()
            self.signal_search_internal_content_single = FakeSignal()
            self.signal_export_request_snapshot = FakeSignal()
            self.signal_export_request_assoc_folders = FakeSignal()
            self.signal_manual_backup_requested = FakeSignal()
            self.signal_verify_integrity_requested = FakeSignal()
            self.signal_retained_originals_requested = FakeSignal()
            self.signal_delete_installed_folders_requested = FakeSignal()
            self.signal_open_assoc_folder_requested = FakeSignal()
            self.sort_calls = 0

        def sort(self):
            self.sort_calls += 1

        def set_unreadable_snapshots(self, issues):
            self.unreadable_snapshots = issues

        def reload_data(self):
            pass

    view_mod.SnapshotCatalogueWidget = FakeView
    view_mod.RetainedOriginalsDialog = object
    monkeypatch.setitem(sys.modules, "snappy.view.catalogue.catalogue", view_mod)
    monkeypatch.setitem(sys.modules, "snappy.view.catalogue.dialogs", view_mod)

    model_mod = types.ModuleType("snappy.model.catalogue.model")

    class FakeTM:
        def update_headers(self):
            pass

    class FakeModel:
        def __init__(self):
            self.table_model = FakeTM()

        def set_snapshots(
            self,
            snapshots,
            statistics,
            backups=None,
            associated_folder_availability=None,
            installed_copy_paths=None,
            unreadable_snapshots=(),
        ):
            pass

    model_mod.CatalogueModel = FakeModel
    monkeypatch.setitem(sys.modules, "snappy.model.catalogue.model", model_mod)

    # Mock DashboardModel
    dash_mod = types.ModuleType("snappy.model.dashboard")

    class FakeCat:
        def __init__(self):
            self.path_catalogue = tmp_path / "catalogue"
            self.settings = types.SimpleNamespace(
                backup_path=Path("/backups"),
                client_state_directory=None,
                bck_before_modify_enabled=True,
                bck_before_install_enabled=True,
                snap_id_length=20,
                bck_before_delete_enabled=True,
            )
            self.get_all = Mock()
            self.get_by_id = Mock()
            self.create_snapshot = Mock(return_value=FakeSnapshot("d1", "D1"))
            self.import_snapshot = Mock()
            self.import_catalogue_with_report = Mock(
                return_value=types.SimpleNamespace(imported=["s2"], skipped=[], failed={})
            )
            self.get_installation_plan = Mock()
            self.update_snapshot_with_result = Mock(
                return_value=types.SimpleNamespace(
                    snapshot=FakeSnapshot("s1", "Edited"),
                    backup_path=Path("/backups/edit.zip"),
                )
            )
            self.install_with_result = Mock(return_value=SnapshotOperationResult(None))
            self.verify_snapshot_integrity = Mock()
            self.delete_with_result = Mock(
                return_value=SnapshotOperationResult(Path("/backups/delete.zip"))
            )
            self.export_assoc_dirs = Mock()
            self.export_captured_assoc_dirs = Mock()
            self.get_sync_plan = Mock()
            self.sync_with_result = Mock(
                return_value=SnapshotOperationResult(Path("/backups/sync.zip"))
            )

        def get_snap_directory_path(self, s):
            return Path("/snap/dir")

        def duplicate_by_id(self, id, progress_callback=None, message_callback=None):
            pass

        def export_snapshot(self, id, d, progress_callback=None, message_callback=None):
            pass

    class FakeDash:
        def __init__(self):
            self.cached_data = None
            self.snap_catalogue = FakeCat()
            self.result_messages = []
            self.refresh_requests = []
            self.signal_on_update_complete = Mock()

        def run_heavy_operation(
            self,
            n,
            d,
            func,
            success_msg_title="",
            success_msg="",
            update_dashboard=True,
            *,
            show_result_message=False,
            on_result=None,
            on_incomplete=None,
            is_cancelled=None,
            error_msg_title="",
            error_msg_template="",
        ):
            self.refresh_requests.append(update_dashboard)
            try:
                result = func()
            except Exception as error:
                if not error_msg_title:
                    raise
                msgs.append(
                    error_msg_template.format(error=error) if error_msg_template else str(error)
                )
                if on_incomplete:
                    on_incomplete(error)
                return
            if show_result_message:
                self.result_messages.append(result)
            if on_result is not None:
                on_result(result)

    dash_mod.DashboardModel = FakeDash
    monkeypatch.setitem(sys.modules, "snappy.model.dashboard", dash_mod)

    name = "snappy.controller.catalogue"
    for feature in (
        "editing",
        "installation",
        "associations",
        "comparison",
        "transfers",
        "backups",
        "recovery",
    ):
        monkeypatch.delitem(sys.modules, f"{name}.{feature}", raising=False)
    spec = importlib.util.find_spec(name)
    catalogue_module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, catalogue_module)
    spec.loader.exec_module(catalogue_module)
    monkeypatch.setattr(
        catalogue_module.transfers,
        "choose_item",
        lambda parent, title, labels: (
            labels[FakeQInputDialog.source_index] if FakeQInputDialog.accepted else None
        ),
    )
    from snappy.core.catalogue import DuplicateMode
    from snappy.model.catalogue.data import SnappySnapshotData

    monkeypatch.setattr(
        catalogue_module, "tr", lambda text, **kwargs: text.format(**kwargs) if kwargs else text
    )
    monkeypatch.setattr(catalogue_module.comparison, "log_action", fake_log)
    monkeypatch.setattr(catalogue_module.editing.catalogue_commands, "log_action", fake_log)

    def confirm_operation(_parent, title, description, action, sections):
        confirmations.append((title, description, action, sections))
        return FakeMessageBox.res

    monkeypatch.setattr(catalogue_module, "confirm_operation", confirm_operation)
    monkeypatch.setattr(catalogue_module.transfers.catalogue_transfer, "log_action", fake_log)
    monkeypatch.setattr(catalogue_module.transfers.catalogue_transfer, "tr", catalogue_module.tr)
    monkeypatch.setattr(
        catalogue_module.editing.catalogue_commands, "get_system_username", lambda: "Author"
    )

    search_page_calls = []
    ctrl = catalogue_module.CatalogueController(FakeDash(), lambda s: search_page_calls.append(s))
    events = []

    def perform(catalogue, event, operation):
        result = operation()
        events.append(event)
        return result

    ctrl.scripts = types.SimpleNamespace(perform=perform)
    ctrl.init()
    catalogue = ctrl.dash_model.snap_catalogue
    folder_paths = [tmp_path / "local folder", tmp_path / "other folder"]
    list_associated_folders = Mock(return_value=folder_paths)
    remove_associated_folders = Mock(return_value=Path("/backups/remove.zip"))
    monkeypatch.setattr(
        catalogue_module.associations, "get_associated_folders_to_delete", list_associated_folders
    )
    monkeypatch.setattr(
        catalogue_module.editing.catalogue_commands,
        "delete_associated_folders",
        remove_associated_folders,
    )

    ctrl.update_data(SnappySnapshotData([]))

    snap = Snapshot("s1", "Snap1", "Original", tags=["test"], data={"visible": "old"})
    catalogue.get_by_id.return_value = snap

    from snappy.core.history import ActionType

    # The create form captures local folders.
    ctrl.view.signal_create_requested.emit()
    catalogue.create_snapshot.assert_called_once_with(
        snap_id="d1",
        name="D1",
        desc="Description",
        author="Author",
        tags=["test"],
        directory_paths=["/source/one"],
        data={"visible": "value"},
    )
    assert confirmations[-1][3][0].title == "Folders to capture"
    assert confirmations[-1][3][0].entries == ["/source/one"]
    assert actions[-1][1] == ActionType.CATALOGUE_SNAPSHOT_CREATED
    assert (events[-1].trigger.value, events[-1].snapshot_id) == ("snapshot_created", "d1")

    # ZIP import goes through the corresponding library entry points.
    ctrl.view.signal_import_requested.emit(True)
    catalogue.import_snapshot.assert_called_once_with(Path(FakeQFileDialog.zip_file))
    assert actions[-1][1:] == (ActionType.CATALOGUE_SNAPSHOTS_IMPORTED, "example.zip (1)")
    assert ctrl.dash_model.result_messages[-1][0] == "Import complete"
    ctrl.view.signal_import_requested.emit(False)
    catalogue.import_catalogue_with_report.assert_called_once_with(Path(FakeQFileDialog.zip_file))
    assert actions[-1][1:] == (ActionType.CATALOGUE_SNAPSHOTS_IMPORTED, "example.zip (1)")
    assert ctrl.dash_model.result_messages[-1][0] == "Import complete"

    catalogue.import_catalogue_with_report = Mock(
        return_value=types.SimpleNamespace(
            imported=["s2"],
            skipped=["s1"],
            failed={"s3": "Missing capture."},
        )
    )
    ctrl.view.signal_import_requested.emit(False)
    catalogue.import_catalogue_with_report.assert_called_once_with(Path(FakeQFileDialog.zip_file))
    title, description = ctrl.dash_model.result_messages[-1]
    assert title == "Import incomplete"
    assert "Imported: 1. Already present: 1. Failed: 1." in description
    assert "s3: Missing capture." in description

    action_count = len(actions)
    catalogue.import_catalogue_with_report.return_value = types.SimpleNamespace(
        imported=[],
        skipped=["s1"],
        failed={"s3": "Missing capture.", "s4": "Invalid metadata."},
    )
    ctrl.view.signal_import_requested.emit(False)
    assert ctrl.dash_model.result_messages[-1] == (
        "Import incomplete",
        "Imported: 0. Already present: 1. Failed: 2.\n\n"
        "First failure in s3: Missing capture.\nSee the log for the other failures.",
    )
    assert len(actions) == action_count
    assert ctrl.dash_model.refresh_requests[-1] is True

    filename = FakeQFileDialog.zip_file
    FakeQFileDialog.zip_file = ""
    ctrl.view.signal_import_requested.emit(True)
    assert catalogue.import_snapshot.call_count == 1
    FakeQFileDialog.zip_file = filename

    # __open_config_dialog (edit_mode=True) -> signal_edit_requested
    ctrl.view.signal_edit_requested.emit(snap)
    catalogue.update_snapshot_with_result.assert_called_once_with(
        "s1",
        name="D1",
        desc="Description",
        tags=None,
        directory_paths=None,
        data_updates={"visible": "value"},
        expected_snapshot=snap,
    )
    assert actions[-1][1:] == (ActionType.CATALOGUE_SNAPSHOT_UPDATED, "Edited")
    assert (events[-1].trigger.value, events[-1].snapshot_id) == ("snapshot_edited", "s1")

    retained_form = dict(form_data)
    form_data.update(name=snap.name, custom_data={"visible": "old", "unset": ""})
    ctrl.view.signal_edit_requested.emit(snap)
    assert "name" not in catalogue.update_snapshot_with_result.call_args.kwargs
    assert catalogue.update_snapshot_with_result.call_args.kwargs["data_updates"] is None
    assert catalogue.update_snapshot_with_result.call_args.kwargs["expected_snapshot"] is snap
    form_data.update(retained_form)

    form_data["directories_changed"] = True
    ctrl.view.signal_edit_requested.emit(snap)
    assert catalogue.update_snapshot_with_result.call_args.kwargs["directory_paths"] == [
        "/source/one"
    ]

    # __install_snapshot
    confirmed_target = tmp_path / "install target"
    snap.directories = [SnapDirAssociation(0, str(confirmed_target), "folder")]
    plan = types.SimpleNamespace(
        paths=[confirmed_target],
        clear_destination=True,
        snapshot_id=snap.id,
        associations=(("folder", confirmed_target),),
    )
    child_target = confirmed_target / "nested"
    catalogue.get_installation_plan.side_effect = ValueError(
        "Install destinations cannot be coincident or nested: "
        f"{confirmed_target} and {child_target}"
    )
    confirmation_count = len(confirmations)
    ctrl.view.signal_install_requested.emit(snap)
    assert len(confirmations) == confirmation_count
    catalogue.install_with_result.assert_not_called()
    assert "Check the installation destinations" in msgs[-1]
    assert str(confirmed_target) in msgs[-1]
    assert str(child_target) in msgs[-1]
    catalogue.get_installation_plan.reset_mock(side_effect=True)

    catalogue.get_installation_plan.return_value = plan
    prior_actions = len(actions)
    ctrl.view.signal_install_requested.emit(snap)
    catalogue.get_installation_plan.assert_called_once_with(snap.id, clear_destination=True)
    title, description, _, sections = confirmations[-1]
    assert title == "Install snapshot"
    assert snap.name in description
    assert [section.title for section in sections] == ["Backup", "Replace folders"]
    assert sections[0].entries == [Path("/backups")]
    assert sections[1].entries == [confirmed_target]
    catalogue.install_with_result.assert_called_once_with(
        snap.id,
        clear_destination=True,
        expected_plan=plan,
        progress_callback=None,
        message_callback=None,
    )
    assert [action[1] for action in actions[prior_actions:]] == [
        ActionType.CATALOGUE_SNAPSHOT_INSTALLED
    ]

    catalogue.install_with_result.return_value = SnapshotOperationResult(
        Path("/backups/install.zip")
    )
    completed = Mock()
    ctrl.install_snapshot(snap, on_done=completed)
    completed.assert_called_once_with(None)
    assert ctrl.dash_model.refresh_requests[-2:] == [False, True]
    assert actions[-2][1:] == (
        ActionType.BACKUP_CREATED,
        "snapshot=Snap1; before=install; archive=install.zip",
    )
    assert actions[-1][1] == ActionType.CATALOGUE_SNAPSHOT_INSTALLED
    assert events[-1].trigger.value == "snapshot_installed"
    assert events[-1].associations == (("folder", confirmed_target),)

    FakeMessageBox.res = False
    plan.clear_destination = False
    catalogue.settings.bck_before_install_enabled = False
    cancelled = Mock()
    ctrl.install_snapshot(snap, on_done=cancelled)
    cancelled.assert_called_once_with(None, cancelled=True)
    sections = confirmations[-1][3]
    assert sections[0].description == (
        "No backup of existing local destination folders will be created before installation."
    )
    assert sections[1].title == "Merge folders"
    assert "top level" in sections[1].description
    assert catalogue.install_with_result.call_count == 2
    FakeMessageBox.res = True
    plan.clear_destination = True
    catalogue.settings.bck_before_install_enabled = True

    # __delete_snapshot
    ctrl.view.signal_delete_requested.emit(snap)
    catalogue.delete_with_result.assert_called_once_with(snap, require_unchanged=True)
    assert actions[-1][1] == ActionType.CATALOGUE_SNAPSHOT_DELETED
    assert (events[-1].trigger.value, events[-1].snapshot_id) == ("snapshot_deleted", "s1")

    archive = Path("/backups/manual.zip")
    worker = Mock(return_value=archive)
    monkeypatch.setattr(catalogue_module.editing.catalogue_commands, "create_manual_backup", worker)
    after_backup = Mock()
    from snappy.core.snap import BackupType

    ctrl.create_manual_backup(snap, BackupType.SNAPSHOT_DIRECTORY, after_backup)
    assert (events[-1].trigger.value, events[-1].snapshot_id) == ("backup_created", "s1")
    after_backup.assert_called_once_with(archive)

    # __open_snap_directory (exists mock)
    old_exists = Path.exists
    Path.exists = lambda self: True
    ctrl.view.signal_open_folder_requested.emit(snap)
    assert "/snap/dir" in opened[-1]

    # __open_snap_directory (not exists mock)
    Path.exists = lambda self: False
    ctrl.view.signal_open_folder_requested.emit(snap)
    assert "no longer exists" in msgs[-1]
    Path.exists = old_exists

    lookup = catalogue.get_snap_directory_path
    catalogue.get_snap_directory_path = Mock(return_value=None)
    ctrl.dash_model.update = Mock()
    opened_before = list(opened)
    ctrl.view.signal_open_folder_requested.emit(snap)
    assert "no longer in the catalogue" in msgs[-1]
    assert opened == opened_before
    ctrl.dash_model.update.assert_called_once_with()
    catalogue.get_snap_directory_path = lookup

    report = object()
    catalogue.compare_snapshot_with_local = Mock(return_value=report)
    comparison_dialog = Mock()
    comparison_dialog.return_value.exec.return_value = 0
    monkeypatch.setattr(catalogue_module.comparison, "SnapshotComparisonDialog", comparison_dialog)
    ctrl.view.signal_review_local_requested.emit(snap)
    catalogue.compare_snapshot_with_local.assert_called_once_with(
        snap.id, include_text_previews=False
    )
    comparison_dialog.assert_called_once_with(report, ctrl.view, snapshot_path=Path("/snap/dir"))
    comparison_dialog.return_value.exec.assert_called_once_with()
    catalogue.get_sync_plan.assert_not_called()
    assert ctrl.dash_model.refresh_requests[-1] is False

    entry = types.SimpleNamespace(relative_path="nested/file.txt")
    file_diff = object()
    catalogue.compare_snapshot_file_with_local = Mock(return_value=file_diff)
    review = comparison_dialog.return_value

    def request_file_diff():
        review.file_diff_requested.connect.call_args.args[0]("folder", entry)
        return 0

    review.exec.side_effect = request_file_diff
    ctrl.view.signal_review_local_requested.emit(snap)
    catalogue.compare_snapshot_with_local.assert_called_with(snap.id, include_text_previews=False)
    catalogue.compare_snapshot_file_with_local.assert_called_once_with(
        snap.id, "folder", "nested/file.txt"
    )
    review.show_file_diff.assert_called_once_with(file_diff)
    review.exec.side_effect = None

    # __duplicate_snapshot
    ctrl.view.signal_duplicate_requested.emit(snap, DuplicateMode.CAPTURED)
    assert actions[-1][1] == ActionType.CATALOGUE_SNAPSHOT_DUPLICATED
    assert events[-1].trigger == catalogue_module.editing.Trigger.SNAPSHOT_DUPLICATED

    ctrl.view.signal_duplicate_requested.emit(snap, DuplicateMode.LOCAL)
    captured = catalogue.create_snapshot.call_args.kwargs
    assert captured["snap_id"] != snap.id
    assert [Path(path) for path in captured["directory_paths"]] == [
        Path(association.original_path) for association in snap.directories
    ]
    assert captured["data"] == snap.data
    assert actions[-1][1] == ActionType.CATALOGUE_SNAPSHOT_DUPLICATED

    snap.data.update({"hidden": "keep", "discard": "remove"})
    ctrl.view.signal_duplicate_requested.emit(snap, DuplicateMode.LOCAL_MANUAL)
    seed = FakeDialogConfig.duplicate_seed
    assert seed is not None
    assert seed.id != snap.id
    assert [
        (item.index, item.folder_id, Path(item.original_path)) for item in seed.directories
    ] == [(item.index, item.folder_id, Path(item.original_path)) for item in snap.directories]
    manual = catalogue.create_snapshot.call_args.kwargs
    assert manual["snap_id"] == seed.id
    assert manual["name"] == "Manual copy"
    assert manual["data"] == {"visible": "changed", "hidden": "keep"}
    assert snap.data["discard"] == "remove"

    FakeDialogConfig.res = False
    count = catalogue.create_snapshot.call_count
    ctrl.view.signal_duplicate_requested.emit(snap, DuplicateMode.LOCAL_MANUAL)
    assert catalogue.create_snapshot.call_count == count
    FakeDialogConfig.res = True

    # sort
    ctrl.view.signal_sort_requested.emit()
    assert ctrl.view.sort_calls == 1

    # searcher all
    ctrl.view.signal_search_internal_content_all.emit()
    assert search_page_calls[-1] is None

    # searcher single
    ctrl.view.signal_search_internal_content_single.emit(snap)
    assert search_page_calls[-1] == snap

    catalogue.export_catalogue = Mock(return_value=Path(FakeQFileDialog.export_file))
    ctrl.view.signal_export_catalogue_requested.emit()
    catalogue.export_catalogue.assert_called_once_with(Path("/some"), "catalogue.zip")
    assert ctrl.dash_model.result_messages[-1] == (
        "Export complete",
        f"Catalogue exported to {Path('/some/catalogue.zip')}.",
    )
    assert ctrl.dash_model.refresh_requests[-1] is False

    FakeQFileDialog.export_file = ""
    ctrl.view.signal_export_catalogue_requested.emit()
    assert catalogue.export_catalogue.call_count == 1

    # __export_snapshot
    FakeQFileDialog.ret = "/some/dir/"
    ctrl.view.signal_export_request_snapshot.emit(snap)
    assert actions[-1][1:] == (ActionType.CATALOGUE_SNAPSHOT_EXPORTED, "Snap1 -> /some/dir/")
    assert ctrl.dash_model.refresh_requests[-1] is False
    FakeQFileDialog.ret = "/some/dir"

    # __export_snapshot_folders
    ctrl.view.signal_export_request_assoc_folders.emit(snap)
    assert actions[-1][1] == ActionType.CATALOGUE_ASSOCIATED_FOLDERS_EXPORTED
    catalogue.export_captured_assoc_dirs.assert_called_once_with(
        "s1",
        Path("/some/dir"),
    )
    catalogue.export_assoc_dirs.assert_not_called()
    FakeQInputDialog.source_index = 1
    ctrl.view.signal_export_request_assoc_folders.emit(snap)
    catalogue.export_assoc_dirs.assert_called_once_with(
        "s1",
        Path("/some/dir"),
    )
    FakeQInputDialog.accepted = False
    ctrl.view.signal_export_request_assoc_folders.emit(snap)
    assert catalogue.export_assoc_dirs.call_count == 1
    FakeQInputDialog.accepted = True

    # __delete_snap_installed_dirs
    original_catalogue_path = catalogue.path_catalogue

    def preview_while_catalogue_path_changes(_catalogue, _snapshot_id):
        catalogue.path_catalogue = tmp_path / "new catalogue"
        return folder_paths

    list_associated_folders.side_effect = preview_while_catalogue_path_changes
    ctrl.view.signal_delete_installed_folders_requested.emit(snap)
    sections = confirmations[-1][3]
    assert [section.title for section in sections] == ["Backup", "Local folders to delete"]
    assert sections[1].entries == folder_paths
    list_associated_folders.assert_called_once_with(catalogue, "s1")
    remove_associated_folders.assert_called_once_with(
        catalogue,
        "s1",
        expected_catalogue_path=original_catalogue_path,
        expected_paths=frozenset(folder_paths),
    )
    catalogue.path_catalogue = original_catalogue_path
    list_associated_folders.side_effect = None
    assert actions[-1][1] == ActionType.CATALOGUE_INSTALLED_FOLDERS_DELETED

    list_associated_folders.return_value = []
    confirmation_count = len(confirmations)
    ctrl.view.signal_delete_installed_folders_requested.emit(snap)
    assert "No associated folders" in msgs[-1]
    assert len(confirmations) == confirmation_count
    assert remove_associated_folders.call_count == 1
    list_associated_folders.return_value = folder_paths

    # Update is available from the comparison dialog, with a freshly checked plan.
    comparison_dialog.return_value.exec.return_value = 1
    retained_entries = ((tmp_path / "local folder" / ".snappy-copy-test", 4, 17),)
    locks = tmp_path / "script-history-locks"
    ctrl.retained_tree_locks = locks
    monkeypatch.setattr(
        catalogue_module.comparison,
        "retained_tree_exclusion_entries",
        lambda actual_locks: retained_entries if actual_locks == locks else (),
    )
    monkeypatch.setattr(
        catalogue_module.editing.catalogue_commands,
        "retained_tree_exclusion_entries",
        lambda actual_locks: retained_entries if actual_locks == locks else (),
    )
    # Missing local paths stop the update before the confirmation.
    catalogue.get_sync_plan.side_effect = FileNotFoundError("Original path does not exist")
    ctrl.view.signal_review_local_requested.emit(snap)
    assert "does not exist" in msgs[-1]
    assert len(confirmations) == confirmation_count
    catalogue.sync_with_result.assert_not_called()

    plan = types.SimpleNamespace(paths=tuple(folder_paths), emptying_paths=(folder_paths[0],))
    catalogue.get_sync_plan.side_effect = None
    catalogue.get_sync_plan.return_value = plan
    FakeMessageBox.res = False
    ctrl.view.signal_review_local_requested.emit(snap)
    _, description, action, sections = confirmations[-1]
    assert "lose all their files" in description
    assert action == "Update anyway"
    assert sections[3].entries == plan.emptying_paths
    assert sections[4].entries == folder_paths[1:]
    catalogue.sync_with_result.assert_not_called()

    FakeMessageBox.res = True
    ctrl.view.signal_review_local_requested.emit(snap)
    catalogue.sync_with_result.assert_called_once_with(
        "s1",
        expected_plan=plan,
        backup_before_update=True,
        additional_excluded_source_entries=retained_entries,
    )
    assert catalogue.get_sync_plan.call_args_list[-1].kwargs == {
        "additional_excluded_source_entries": retained_entries
    }
    assert events[-1].trigger == catalogue_module.editing.Trigger.LOCAL_FOLDERS_UPDATED
    assert catalogue.get_sync_plan.call_count == 3
    assert actions[-1][1] == ActionType.CATALOGUE_ASSOCIATED_FOLDERS_UPDATED
    automatic_backups = {
        (action_type, details)
        for _, action_type, details in actions
        if action_type == ActionType.BACKUP_CREATED
    }
    assert automatic_backups == {
        (ActionType.BACKUP_CREATED, "snapshot=Snap1; before=edit; archive=edit.zip"),
        (ActionType.BACKUP_CREATED, "snapshot=Snap1; before=install; archive=install.zip"),
        (ActionType.BACKUP_CREATED, "snapshot=Snap1; before=delete; archive=delete.zip"),
        (
            ActionType.BACKUP_CREATED,
            "snapshot=Snap1; before=remove installed folders; archive=remove.zip",
        ),
        (ActionType.BACKUP_CREATED, "snapshot=Snap1; before=update with local; archive=sync.zip"),
    }

    # test cancel modal / dialogs
    FakeDialogConfig.res = False
    ctrl.view.signal_create_requested.emit()  # does nothing

    FakeMessageBox.res = False
    ctrl.view.signal_install_requested.emit(snap)
    ctrl.view.signal_delete_requested.emit(snap)
    ctrl.view.signal_export_request_snapshot.emit(snap)
    ctrl.view.signal_export_request_assoc_folders.emit(snap)
    ctrl.view.signal_delete_installed_folders_requested.emit(snap)
    assert remove_associated_folders.call_count == 1
    ctrl.view.signal_review_local_requested.emit(snap)

    FakeMessageBox.res = True
    FakeQFileDialog.ret = ""
    ctrl.view.signal_export_request_snapshot.emit(snap)
    ctrl.view.signal_export_request_assoc_folders.emit(snap)

    # test exceptions
    def error_action(*args, **kw):
        raise Exception("fail")

    with monkeypatch.context() as patched:
        patched.setattr(catalogue_module.editing, "DialogConfig", error_action)
        ctrl.view.signal_edit_requested.emit(snap)  # emits show_message

    old_exec = FakeDialogConfig.exec
    FakeDialogConfig.exec = error_action
    ctrl.view.signal_create_requested.emit()  # caught, no assert
    FakeDialogConfig.exec = old_exec

    FakeMessageBox.exec_ = lambda self: False
    FakeMessageBox.res = False
    ctrl.view.signal_install_requested.emit(snap)
    ctrl.view.signal_delete_requested.emit(snap)
    ctrl.view.signal_export_request_snapshot.emit(snap)
    ctrl.view.signal_export_request_assoc_folders.emit(snap)
    ctrl.view.signal_delete_installed_folders_requested.emit(snap)
    ctrl.view.signal_review_local_requested.emit(snap)

    ctrl.search_page_opener = None
    ctrl.view.signal_search_internal_content_all.emit()
    ctrl.view.signal_search_internal_content_single.emit(snap)

    # Cancelling duplication must not schedule an operation.
    ctrl.view.signal_duplicate_requested.emit(snap, DuplicateMode.CAPTURED)

    # Integrity verification runs through the heavy-operation flow and uses an info bar on success.
    integrity_bars = []

    class FakeInfoBar:
        @staticmethod
        def success(**kwargs):
            integrity_bars.append(kwargs)

    monkeypatch.setattr(catalogue_module.comparison, "InfoBar", FakeInfoBar)
    ctrl.view.signal_verify_integrity_requested.emit(snap)
    catalogue.verify_snapshot_integrity.assert_called_once_with(snap.id)
    assert integrity_bars[-1]["title"] == "Snapshot integrity verified"
    assert "Snap1" in integrity_bars[-1]["content"]
    assert integrity_bars[-1]["position"] == catalogue_module.comparison.InfoBarPosition.TOP_RIGHT
    assert ctrl.dash_model.refresh_requests[-1] is False

    catalogue.verify_snapshot_integrity.side_effect = RuntimeError("payload hash mismatch")
    ctrl.view.signal_verify_integrity_requested.emit(snap)
    assert "Snap1" in msgs[-1]
    assert "payload hash mismatch" in msgs[-1]


def test_retained_originals_open_and_delete_refreshes_the_dialog(monkeypatch, tmp_path):
    from snappy.controller import catalogue as catalogue_module

    class Signal:
        def __init__(self):
            self.callback = None

        def connect(self, callback):
            self.callback = callback

        def emit(self, *values):
            self.callback(*values)

    record = types.SimpleNamespace(
        record_id="retained-1",
        snapshot_id="snapshot-1",
        operation="install",
        original_path=tmp_path / "game",
        retained_path=tmp_path / "game_bck_ABC123",
        created_at="2026-12-27T10:00:00+00:00",
    )
    catalogue = types.SimpleNamespace(
        inspect_retained_originals=Mock(side_effect=[(record,), (), ()]),
    )
    opened = []
    dialogs = []
    operations = []

    class Dialog:
        def __init__(self, records, parent):
            self.records = records
            self.parent = parent
            self.signal_open_requested = Signal()
            self.signal_delete_requested = Signal()
            self.signal_forget_requested = Signal()
            self.signal_refresh_requested = Signal()
            dialogs.append(self)

        def set_records(self, records):
            self.records = records

        def exec(self):
            return 0

    class Dashboard:
        snap_catalogue = catalogue

        def run_heavy_operation(self, title, description, func, *, on_result, **kwargs):
            operations.append((title, description, func, kwargs))
            on_result(func())

    controller = catalogue_module.CatalogueController.__new__(catalogue_module.CatalogueController)
    controller.view = object()
    controller.dash_model = Dashboard()
    controller.retained_tree_locks = tmp_path / "locks"
    controller.script_history = None
    delete_original = Mock()
    monkeypatch.setattr(
        catalogue_module.recovery, "delete_catalogue_retained_original", delete_original
    )
    controller.open_directory = opened.append
    monkeypatch.setattr(catalogue_module.recovery, "RetainedOriginalsDialog", Dialog)
    monkeypatch.setattr(catalogue_module, "confirm_operation", lambda *args: True)

    catalogue_module.recovery.RecoveryController(controller).manage_retained_originals()

    [dialog] = dialogs
    assert dialog.records == (record,)
    assert operations[0][3]["update_dashboard"] is False
    dialog.signal_open_requested.emit(record)
    assert opened == [record.retained_path.parent]
    dialog.signal_delete_requested.emit(record)

    delete_original.assert_called_once_with(catalogue, record.record_id, locks=tmp_path / "locks")
    assert catalogue.inspect_retained_originals.call_count == 2
    assert dialog.records == ()
    assert operations[1][3]["update_dashboard"] is False
    dialog.signal_refresh_requested.emit()
    assert catalogue.inspect_retained_originals.call_count == 3
    assert operations[2][3]["update_dashboard"] is False


def test_stale_retained_original_reference_is_forgotten_without_deleting_files(
    monkeypatch, tmp_path
):
    from snappy.controller import catalogue as catalogue_module

    class Signal:
        def __init__(self):
            self.callback = None

        def connect(self, callback):
            self.callback = callback

        def emit(self, *values):
            self.callback(*values)

    record = types.SimpleNamespace(
        record_id="stale-retained-1",
        snapshot_id="snapshot-1",
        operation="install",
        original_path=tmp_path / "game",
        retained_path=tmp_path / "game_bck_ABC123",
        created_at="2026-12-27T10:00:00+00:00",
        status="identity_changed",
    )
    catalogue = types.SimpleNamespace(
        inspect_retained_originals=Mock(side_effect=[(record,), ()]),
        forget_retained_original_reference=Mock(),
    )
    dialogs = []
    operations = []

    class Dialog:
        def __init__(self, records, parent):
            self.records = records
            self.signal_open_requested = Signal()
            self.signal_delete_requested = Signal()
            self.signal_forget_requested = Signal()
            self.signal_refresh_requested = Signal()
            dialogs.append(self)

        def set_records(self, records):
            self.records = records

        def exec(self):
            return 0

    class Dashboard:
        snap_catalogue = catalogue

        def run_heavy_operation(self, title, description, func, *, on_result, **kwargs):
            operations.append((title, description, func, kwargs))
            on_result(func())

    controller = catalogue_module.CatalogueController.__new__(catalogue_module.CatalogueController)
    controller.view = object()
    controller.dash_model = Dashboard()
    monkeypatch.setattr(catalogue_module.recovery, "RetainedOriginalsDialog", Dialog)
    monkeypatch.setattr(catalogue_module, "confirm_operation", lambda *args: True)

    catalogue_module.recovery.RecoveryController(controller).manage_retained_originals()

    [dialog] = dialogs
    dialog.signal_forget_requested.emit(record)

    catalogue.forget_retained_original_reference.assert_called_once_with(record.record_id)
    assert catalogue.inspect_retained_originals.call_count == 2
    assert dialog.records == ()
    assert operations[1][3]["update_dashboard"] is False
