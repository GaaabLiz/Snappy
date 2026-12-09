from PySide6.QtCore import QPoint


def test_backup_e2e_empty(qtbot, monkeypatch):
    """
    Test E2E for Backup view with an empty table.
    """
    from snappy.controller.dashboard import DashboardController

    dashboard = DashboardController()
    qtbot.addWidget(dashboard.view)
    dashboard.start()

    # Wait for initial load
    with qtbot.waitSignal(dashboard.model.signal_on_update_complete, timeout=5000):
        pass

    # Navigate to Backup
    dashboard.view.switchTo(dashboard.backup.view)
    qtbot.waitUntil(
        lambda: dashboard.view.stackedWidget.currentWidget() == dashboard.backup.view, timeout=2000
    )

    backup_view = dashboard.backup.view

    # Mock context menu because we don't want it to block if it does
    menu_exec_called = []

    class FakeRoundMenu:
        def __init__(self, parent):
            pass

        def addAction(self, action):
            pass

        def exec(self, pos):
            menu_exec_called.append(True)

    import snappy.view.backup

    monkeypatch.setattr(snappy.view.backup, "RoundMenu", FakeRoundMenu)

    # Click on the table (it's empty, so indexAt will be invalid)
    # This triggers the _show_context_menu
    backup_view.table.customContextMenuRequested.emit(QPoint(10, 10))

    # Wait a bit
    qtbot.wait(200)

    # Since there are no rows, it should NOT have opened the menu
    assert len(menu_exec_called) == 0

    dashboard.model.runner.thread_pool.waitForDone()


def test_backup_create_filter_sort_and_restore_e2e(
    running_dashboard, local_snapshot_workspace, monkeypatch, qtbot
):
    """Create local archives, use the backup controls, then restore real file contents."""
    from pylizlib.core.os.snap import BackupType

    import snappy.controller.backup
    import snappy.controller.catalogue
    from snappy.model.backup import BackupModel

    dashboard = running_dashboard
    workspace = local_snapshot_workspace
    view = dashboard.backup.view
    model = dashboard.backup.model
    errors = []
    monkeypatch.setattr(snappy.controller.catalogue, "confirm_operation", lambda *_args: True)
    monkeypatch.setattr(snappy.controller.backup, "confirm_operation", lambda *_args: True)
    dashboard.model.signal_on_heavy_operation_error.connect(
        lambda title, message: errors.append((title, message))
    )

    workspace.config_file.write_text("state before associated backup\n", encoding="utf-8")
    with qtbot.waitSignal(dashboard.model.signal_on_update_complete, timeout=10000):
        view.signal_create_requested.emit(workspace.snapshot, BackupType.ASSOCIATED_DIRECTORIES)
    assert model.count() == 1
    associated_backup = model.get_backup_at(0)
    assert associated_backup.backup_type == BackupType.ASSOCIATED_DIRECTORIES
    assert associated_backup.path.is_file()

    with qtbot.waitSignal(dashboard.model.signal_on_update_complete, timeout=10000):
        view.signal_create_requested.emit(workspace.snapshot, BackupType.SNAPSHOT_DIRECTORY)
    assert model.total_count() == 2

    view._type_filter_actions[BackupType.ASSOCIATED_DIRECTORIES].trigger()
    assert model.count() == 1
    view._type_filter_actions[None].trigger()
    view._snapshot_filter_actions[workspace.snapshot.id].trigger()
    assert model.count() == 2

    sort_by_name = next(
        action for action in view.sort_button.menu().actions() if action.text() == "File Name"
    )
    sort_by_name.trigger()
    assert model.sort_key == BackupModel.SORT_BY_NAME

    # Restore the captured local-folder contents through the backup page action.
    view._type_filter_actions[BackupType.ASSOCIATED_DIRECTORIES].trigger()
    associated_backup = model.get_backup_at(0)
    workspace.config_file.write_text("changed after backup\n", encoding="utf-8")
    completions = []
    dashboard.model.signal_on_update_complete.connect(lambda: completions.append(True))
    view.signal_restore_requested.emit(associated_backup)
    qtbot.waitUntil(
        lambda: (
            len(completions) >= 2
            and workspace.config_file.read_text(encoding="utf-8")
            == "state before associated backup\n"
        ),
        timeout=20000,
    )
    assert not errors
