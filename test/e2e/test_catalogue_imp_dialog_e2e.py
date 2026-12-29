import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog

from snappy.model.dashboard import SnappyData
from snappy.view.catalogue.editing.dialog import DialogConfig


def test_catalogue_import_dialog_e2e(qtbot, monkeypatch, tmp_path):
    """
    Test E2E for the Catalogue Import Dialog.
    Navigates to the details tab, inputs text, tests validation, and clicks create.
    """

    from qfluentwidgets import MessageBox

    monkeypatch.setattr(MessageBox, "exec", lambda self: True)
    monkeypatch.setattr(MessageBox, "exec_", lambda self: True)

    # Empty data
    data = SnappyData(monitored_software=[], monitored_services=None, snapshots=[])

    dialog = DialogConfig(snappy_data=data, edit_mode=False, catalogue_path=tmp_path / "catalogue")
    qtbot.addWidget(dialog)

    # Show the dialog but don't block the event loop with exec()
    dialog.show()
    qtbot.waitForWindowShown(dialog)

    # The create button is enabled by default, but validation will fail if empty
    assert dialog.btn_create.isEnabled()

    # Mock UiUtils to track messages
    import snappy.view.catalogue.editing.dialog

    messages = []

    class FakeUiUtils:
        @classmethod
        def show_message(cls, title, text, parent=None):
            messages.append(text)

    monkeypatch.setattr(snappy.view.catalogue.editing.dialog, "UiUtils", FakeUiUtils)

    # Click create while empty
    qtbot.mouseClick(dialog.btn_create, Qt.LeftButton)

    # Validation message should be shown
    assert len(messages) > 0

    # Get the details tab
    details_tab = dialog._DialogConfig__tabs.tab_details

    # Type name and description
    qtbot.keyClicks(details_tab.form_name_input, "Test Config")
    qtbot.keyClicks(details_tab.form_desc_input, "Test Description")

    # Ensure UI reflects input
    assert details_tab.form_name_input.text() == "Test Config"

    # Click tags input to trigger the no-tags MessageBox
    qtbot.mouseClick(details_tab.form_tags_input, Qt.LeftButton)

    # pytest uses a system temporary directory. Exercise the destination checks
    # with their normal overlap logic and a local test root.
    monkeypatch.setattr(
        "snappy.core.snap.operations.destinations.is_critical_system_path", lambda _: False
    )
    directories_tab = dialog._DialogConfig__tabs.tab_directories
    source = tmp_path / "source"
    child = source / "child"
    child.mkdir(parents=True)
    directories_tab.add_directory(source)
    directories_tab.add_directory(child)
    qtbot.mouseClick(dialog.btn_create, Qt.LeftButton)
    assert dialog.output_data is None
    assert "cannot be coincident or nested" in messages[-1]

    directories_tab._TabDirectories__delete_selected_item(directories_tab.listWidget.item(1))

    # Click the create button again
    qtbot.mouseClick(dialog.btn_create, Qt.LeftButton)

    # Check that output data is formed properly
    assert getattr(dialog, "output_data", None) is not None
    assert dialog.output_data["name"] == "Test Config"
    assert dialog.output_data["desc"] == "Test Description"


@pytest.mark.parametrize("batch", [False, True])
def test_import_zip_action_loads_verified_snapshot(qtbot, monkeypatch, tmp_path, batch):
    from snappy.application.app import AppSettings, app_settings
    from snappy.controller import catalogue as catalogue_controller
    from snappy.model.dashboard import DashboardModel

    monkeypatch.setattr(catalogue_controller, "confirm_operation", lambda *_: True)
    previous_path = app_settings.get(AppSettings.catalogue_path)
    app_settings.set(AppSettings.catalogue_path, str(tmp_path / "catalogue"))
    try:
        dashboard = DashboardModel()
        controller = catalogue_controller.CatalogueController(dashboard)
        qtbot.addWidget(controller.view)
        controller.init()

        from snappy.core.snap import SnapshotCatalogue, SnapshotSettings

        source = tmp_path / "source"
        source.mkdir()
        (source / "settings.txt").write_bytes(b"verified content")
        producer = SnapshotCatalogue(tmp_path / "producer", SnapshotSettings())
        snapshot = producer.create_snapshot(
            snap_id="verified", name="Verified", directory_paths=[source]
        )
        exports = tmp_path / "exports"
        exports.mkdir()
        if batch:
            producer.export_catalogue(exports)
        else:
            producer.export_snapshot(snapshot.id, exports)
        (zip_path,) = exports.glob("*.zip")

        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(zip_path), ""))
        errors = []
        dashboard.signal_on_heavy_operation_error.connect(
            lambda _title, error: errors.append(error)
        )
        with qtbot.waitSignal(dashboard.signal_on_update_complete, timeout=5000):
            (
                controller.view.action_import_catalogue
                if batch
                else controller.view.action_import_snapshot
            ).trigger()

        assert errors == []
        (snapshot,) = dashboard.cached_data.snapshots
        assert snapshot.id == "verified"
        assert snapshot.directories[0].integrity_manifest["settings.txt"]["size"] == len(
            b"verified content"
        )
        dashboard.runner.thread_pool.waitForDone()
    finally:
        app_settings.set(AppSettings.catalogue_path, previous_path)
