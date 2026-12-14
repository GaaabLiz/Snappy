from pathlib import Path
from threading import Thread
from types import SimpleNamespace

import pytest
from pylizlib.core.os.snap import BackupType
from pylizlib.core.os.snap.storage.coordination import catalogue_access

from snappy.domain import script_definitions as d
from snappy.model.script_management import catalogue_backup
from snappy.model.script_management.catalogue_backup import CatalogueBackupHandler


def test_backup_uses_latest_snapshot_under_catalogue_lock(tmp_path, monkeypatch):
    root = tmp_path / "catalogue"
    root.mkdir()
    backups = tmp_path / "backups"
    backups.mkdir()
    latest = SimpleNamespace(id="snap", directories=[])
    settings = SimpleNamespace(
        backup_path=backups,
        client_state_directory=None,
        local_source_excluded_directory_prefixes=(),
    )
    catalogue = SimpleNamespace(
        path_catalogue=root, remote_identity=None, settings=settings, get_by_id=lambda value: latest
    )
    event = d.EventContext(d.EventType.SNAPSHOT_CREATED, "cat", d.SnapshotContext("snap", "Old"))
    verified = []
    competitor = []

    def verify(actual_catalogue, snapshot, actual_event):
        assert (actual_catalogue, snapshot, actual_event) == (catalogue, latest, event)
        verified.append(True)

    class Manager:
        def __init__(self, snapshot, path, received_settings):
            assert snapshot is latest and path == root and received_settings is settings

        def create_backup(self, destination, prefix, backup_type):
            def attempt():
                try:
                    with catalogue_access(root):
                        competitor.append("entered")
                except Exception:
                    competitor.append("busy")

            thread = Thread(target=attempt)
            thread.start()
            thread.join(5)
            assert competitor == ["busy"]
            assert destination == backups and prefix == "script"
            assert backup_type is BackupType.SNAPSHOT_DIRECTORY
            return backups / "script.zip"

    monkeypatch.setattr(catalogue_backup, "SnapshotManager", Manager)
    handler = CatalogueBackupHandler(
        lambda identity: catalogue if identity == "cat" else None,
        event,
        verify_event_snapshot=verify,
    )
    action = d.CreateBackup("node", "Backup", source=d.TargetSource.EVENT)
    result = handler(action, SimpleNamespace(is_cancelled=False))
    assert verified == [True]
    assert result.archive == backups / "script.zip"
    assert result.snapshot_id == "snap"


def test_event_backup_rejects_missing_incarnation_verifier():
    event = d.EventContext(d.EventType.SNAPSHOT_CREATED, "cat", d.SnapshotContext("snap", "Name"))
    handler = CatalogueBackupHandler(lambda _: None, event)
    with pytest.raises(ValueError, match="identity"):
        handler(
            d.CreateBackup("node", "Backup", source=d.TargetSource.EVENT),
            SimpleNamespace(is_cancelled=False),
        )


def test_backup_rejects_unknown_catalogue():
    action = d.CreateBackup("node", "Backup", catalogue_id="cat", snapshot_id="snap")
    with pytest.raises(ValueError, match="unavailable"):
        CatalogueBackupHandler(lambda _: None, None)(action, SimpleNamespace(is_cancelled=False))
