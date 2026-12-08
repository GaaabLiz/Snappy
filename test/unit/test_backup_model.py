import datetime
from pathlib import Path

from pylizlib.core.os.snap.domain import BackupType, SnapshotBackupInfo
from PySide6.QtCore import Qt

from snappy.model.backup import BackupModel, BackupTableModel


def test_backup_table_model_empty():
    model = BackupTableModel()
    assert model.rowCount() == 0
    assert model.columnCount() == 4

    # Test valid parent in rowCount and columnCount
    assert model.rowCount(model.createIndex(0, 0)) == 0
    assert model.columnCount(model.createIndex(0, 0)) == 0

    # Test invalid index in data
    assert model.data(model.createIndex(0, 0)) is None

    # Test invalid role in data
    assert model.data(model.createIndex(0, 0), role=Qt.ItemDataRole.EditRole) is None

    # Test valid role and orientation in headerData
    assert model.headerData(0, Qt.Orientation.Horizontal) == "File Name"
    assert model.headerData(10, Qt.Orientation.Horizontal) is None

    # Test invalid role in headerData
    assert model.headerData(0, Qt.Orientation.Horizontal, role=Qt.ItemDataRole.EditRole) is None

    # Test invalid orientation in headerData
    assert model.headerData(0, Qt.Orientation.Vertical) is None


def test_backup_table_model_with_data():
    model = BackupTableModel()

    dt = datetime.datetime(2023, 5, 12, 10, 30, 0)
    info1 = SnapshotBackupInfo(
        file_name="test1.zip",
        snapshot_id="snap-123",
        backup_type=BackupType.ASSOCIATED_DIRECTORIES,
        created_at=dt,
        path=Path("test1.zip"),
        prefix="",
        is_export=False,
    )
    info2 = SnapshotBackupInfo(
        file_name="test2.zip",
        snapshot_id=None,
        backup_type=BackupType.SNAPSHOT_DIRECTORY,
        created_at=None,
        path=Path("test2.zip"),
        prefix="",
        is_export=False,
    )

    # Cast an unknown type to hit the fallback
    info3 = SnapshotBackupInfo(
        file_name="test3.zip",
        snapshot_id=None,
        backup_type="UNKNOWN",
        created_at=None,
        path=Path("test3.zip"),
        prefix="",
        is_export=False,
    )

    model.set_backups([info1, info2, info3])

    assert model.rowCount() == 3
    assert model.columnCount() == 4

    # Row 0
    assert model.data(model.createIndex(0, 0)) == "test1.zip"
    assert model.data(model.createIndex(0, 1)) == "snap-123"
    assert model.data(model.createIndex(0, 2)) == "Associated Directories"
    assert model.data(model.createIndex(0, 3)) == "2023-05-12 10:30:00"

    # Row 1
    assert model.data(model.createIndex(1, 0)) == "test2.zip"
    assert model.data(model.createIndex(1, 1)) == "-"
    assert model.data(model.createIndex(1, 2)) == "Snapshot Directory"
    assert model.data(model.createIndex(1, 3)) == "-"

    # Row 2 (unknown backup type)
    assert model.data(model.createIndex(2, 2)) == "-"

    # Invalid index
    assert model.data(model.createIndex(3, 0)) is None
    assert model.data(model.createIndex(0, 5)) is None

    assert model.get_backup(0) == info1
    assert model.get_backup(1) == info2
    assert model.get_backup(2) == info3
    assert model.get_backup(3) is None


def test_backup_model_load():
    backups = [
        SnapshotBackupInfo(
            file_name="fake.zip",
            snapshot_id="1",
            backup_type=BackupType.ASSOCIATED_DIRECTORIES,
            created_at=None,
            path=Path("fake.zip"),
            prefix="",
            is_export=False,
        )
    ]

    model = BackupModel()
    assert model.count() == 0

    model.set_backups(backups)
    assert model.count() == 1
    assert model.get_backup_at(0).file_name == "fake.zip"
    assert model.get_backup_at(1) is None


def test_backup_toolbar_filters_and_keeps_new_archives_visible(qtbot, monkeypatch):
    from pylizlib.core.os.snap import Snapshot
    from qfluentwidgets import RoundMenu

    from snappy.view.backup import BackupView

    snapshots = [Snapshot(str(i), "Snapshot", "") for i in range(5000)]
    model = BackupModel()
    view = BackupView(model)
    qtbot.addWidget(view)
    view.set_snapshots(snapshots)
    assert len(view.create_backup.menu().actions()) == 5000
    filter_menu = view.filter_button.menu()
    assert filter_menu.view.count() == 2
    assert [filter_menu.view.item(i).text().strip() for i in range(2)] == [
        "Filter by snapshot",
        "Filter by type",
    ]
    assert len(view._snapshot_filter_actions) == 5001
    assert len(view._type_filter_actions) == 3

    menus = []
    monkeypatch.setattr(RoundMenu, "exec", lambda menu, _: menus.append(menu))
    view.create_backup.menu().actions()[0].trigger()
    qtbot.waitUntil(lambda: bool(menus))
    with qtbot.waitSignal(view.signal_create_requested) as emitted:
        menus[-1].menuActions()[0].trigger()
    assert emitted.args == [snapshots[0], BackupType.ASSOCIATED_DIRECTORIES]
    assert view.create_backup.isEnabled()

    def archive(snapshot_id, filename):
        return SnapshotBackupInfo(
            Path(filename), filename, snapshot_id, BackupType.SNAPSHOT_DIRECTORY, "", None, False
        )

    old = archive("0", "old.zip")
    other = archive("1", "other.zip")
    model.set_backups([old, other])
    view._snapshot_filter_actions["0"].trigger()
    assert model.count() == 1
    new = archive("0", "new.zip")
    model.set_backups([new, old, other])
    view.set_snapshots(snapshots)
    assert model.count() == 2
    assert model.get_backup_at(0) == new
    view._snapshot_filter_actions["1"].trigger()
    view.reveal_new_backup("0")
    assert model.get_backup_at(0) == new
    view._snapshot_filter_actions[None].trigger()
    assert model.count() == 3
