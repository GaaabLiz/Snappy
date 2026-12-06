from datetime import datetime
from types import SimpleNamespace

from pylizlib.core.os.snap import (
    SnapDirAssociation,
    Snapshot,
    SnapshotCatalogueStatistics,
    SnapshotFileInfo,
)

from snappy.controller.home import HomeController
from snappy.domain.data import SnappySnapshotData


def test_home_displays_catalogue_statistics(qtbot, monkeypatch, tmp_path):
    monkeypatch.setattr("snappy.view.home.get_language", lambda: "en")
    controller = HomeController()
    view = controller.view
    qtbot.addWidget(view)
    catalogue_path = tmp_path / "catalogue"
    stats = SnapshotCatalogueStatistics(
        catalogue_path=catalogue_path,
        snapshot_count=2,
        total_size_bytes=6 * 1024 * 1024,
        file_count=1234,
        directory_count=24,
        largest_file=SnapshotFileInfo("s1", "folder", "nested/large.dat", 4 * 1024 * 1024),
        oldest_snapshot_date=datetime(2026, 1, 2),
        newest_snapshot_date=datetime(2026, 2, 3),
        backup_count=3,
    )

    snapshot = Snapshot(
        "s1",
        "Configuration",
        "",
        directories=[SnapDirAssociation(1, str(tmp_path), "folder")],
        date_last_used=datetime(2026, 2, 4, 12, 30),
    )
    controller.update_data(SnappySnapshotData([snapshot], home_statistics=stats))

    assert view.catalogue_metrics[3].metric_content.value_label.text() == "1"
    assert view.last_installation.text() == "4 Feb 2026 · 12:30"
    assert "Configuration" in view.storage.file_name.toolTip()
    assert "nested/large.dat" in view.storage.file_name.toolTip()

    assert view.catalogue_metrics[0].metric_content.value_label.text() == "2"
    assert view.catalogue_metrics[1].metric_content.value_label.text() == "6.00 MB"
    assert view.content_metrics[2].value_label.text() == "3.00 MB"
    assert view.content_metrics[0].value_label.text() == "1,234"
    assert view.content_metrics[1].value_label.text() == "24"
    assert view.storage.largest_value.text() == "4.00 MB  ·  67%"
    assert view.storage.file_name.text() == "large.dat"
    assert view.timeline.first.text() == "2 Jan 2026"
    assert view.timeline.latest.text() == "3 Feb 2026"
    assert view.catalogue_metrics[2].metric_content.value_label.text() == "3"
    assert view.catalogue.path_label.text() == str(catalogue_path)


def test_home_distinguishes_empty_and_unavailable_statistics(qtbot, monkeypatch, tmp_path):
    controller = HomeController()
    view = controller.view
    qtbot.addWidget(view)
    catalogue_path = tmp_path / "catalogue"
    stats = SnapshotCatalogueStatistics(
        catalogue_path=catalogue_path,
        snapshot_count=0,
        total_size_bytes=0,
        file_count=0,
        directory_count=0,
        largest_file=None,
        oldest_snapshot_date=None,
        newest_snapshot_date=None,
        backup_count=None,
    )

    controller.update_data(SnappySnapshotData([], home_statistics=stats, backup_count=0))
    assert view.catalogue_metrics[3].metric_content.value_label.text() == "0"
    assert view.last_installation.text() == "No installation recorded"
    assert view.content_metrics[0].value_label.text() == "0"
    assert view.catalogue_metrics[0].metric_content.value_label.text() == "0"
    assert view.storage.largest_value.text() == "—"
    assert view.timeline.latest.text() == "—"
    assert view.catalogue_metrics[2].metric_content.value_label.text() == "0"

    monkeypatch.setattr(
        "snappy.model.home.app_settings", SimpleNamespace(get=lambda _: str(catalogue_path))
    )
    controller.update_data(SnappySnapshotData([]))

    assert view.catalogue_metrics[3].metric_content.value_label.text() == "—"
    assert view.content_metrics[0].value_label.text() == "—"
    assert view.catalogue_metrics[0].metric_content.value_label.text() == "—"
    assert view.catalogue_metrics[1].metric_content.value_label.text() == "—"
    assert view.catalogue_metrics[2].metric_content.value_label.text() == "—"
    assert view.catalogue.path_label.text() == str(catalogue_path)


def test_home_reflows_cards_without_horizontal_scrolling(qtbot):
    controller = HomeController()
    view = controller.view
    qtbot.addWidget(view)
    view.show()
    for width, columns in ((1100, 4), (700, 2), (400, 1), (1100, 4)):
        view.resize(width, 720)
        cards = view.catalogue_metrics
        qtbot.waitUntil(lambda: sum(card.y() == cards[0].y() for card in cards) == columns)
        assert view.width() == width
        assert all(card.width() < width for card in cards)


def test_home_shows_enabled_automations_and_running_scripts(qtbot):
    from snappy.domain.scripts import CreateBackup, Script, ScriptConfiguration, Trigger

    controller = HomeController()
    qtbot.addWidget(controller.view)
    automatic = Script("auto", "Automatic", CreateBackup(), Trigger.SNAPSHOT_INSTALLED)
    disabled = Script("disabled", "Disabled", CreateBackup(), Trigger.SNAPSHOT_INSTALLED, False)
    manual = Script("manual", "Manual", CreateBackup("id"))
    controller.update_scripts(ScriptConfiguration(scripts=(automatic, disabled, manual)))
    controller.view.set_running_scripts(2)
    assert [metric.value_label.text() for metric in controller.view.script_metrics] == [
        "1",
        "1",
        "2",
    ]


def test_home_latest_backup_uses_loaded_inventory(qtbot, monkeypatch, tmp_path):
    from pylizlib.core.os.snap import BackupType, SnapshotBackupInfo

    monkeypatch.setattr("snappy.view.home.get_language", lambda: "en")
    controller = HomeController()
    view = controller.view
    qtbot.addWidget(view)

    def backup(name, day, *, is_export=False):
        return SnapshotBackupInfo(
            tmp_path / name,
            name,
            "id",
            BackupType.SNAPSHOT_DIRECTORY,
            "",
            datetime(2026, 2, day, 10, 30),
            is_export,
        )

    controller.update_data(
        SnappySnapshotData(
            [],
            backups=[
                backup("older.zip", 3),
                backup("export.zip", 8, is_export=True),
                backup("latest.zip", 7),
            ],
        )
    )
    assert view.latest_backup_date.text() == "7 Feb 2026 · 10:30"
    assert view.latest_backup_name.text() == "latest.zip"
    controller.update_data(SnappySnapshotData([], backups=[]))
    assert view.latest_backup_date.text() == "No backups available"
    assert view.latest_backup_name.isHidden()
    controller.update_data(SnappySnapshotData([]))
    assert view.latest_backup_date.text() == "Unavailable"
