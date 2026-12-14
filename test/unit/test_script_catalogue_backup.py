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
        return True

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


@pytest.mark.parametrize("backup_type", [d.BackupType.SNAPSHOT, d.BackupType.LOCAL_FOLDERS])
def test_execution_service_creates_real_script_backup(qtbot, backup_type):
    from datetime import UTC, datetime
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from uuid import uuid4

    from pylizlib.core.os.snap import SnapshotCatalogue, SnapshotSettings

    from snappy.model.script_management.execution_history import ExecutionHistory
    from snappy.model.script_management.execution_service import ExecutionService
    from snappy.model.script_management.execution_snapshot import PreparedExecution

    project = Path(__file__).resolve().parents[2]
    with TemporaryDirectory(prefix=".script-backup-test-", dir=project) as temp:
        root = Path(temp)
        backup_dir = root / "backups"
        backup_dir.mkdir()
        catalogue = SnapshotCatalogue(root / "catalogue", SnapshotSettings(backup_path=backup_dir))
        source = root / "source"
        source.mkdir()
        (source / "sample.txt").write_text("example")
        catalogue.create_snapshot(snap_id="snap", name="Original", directory_paths=[source])
        history = ExecutionHistory(root / "history.sqlite")
        execution_root = root / "execution"
        execution_root.mkdir()
        now = datetime.now(UTC)
        action = d.CreateBackup(
            "backup", "Backup", catalogue_id="cat", snapshot_id="snap", backup_type=backup_type
        )
        script = d.Script("job", "Job", "Ada", now, now, (d.ManualTrigger("play", "Play"), action))
        run = d.Execution(
            uuid4().hex,
            script,
            "play",
            now,
            results=(d.ActionResult("backup", "Backup", d.ActionStatus.WAITING),),
        )
        service = ExecutionService(history, execution_root, resolve_catalogue=lambda _: catalogue)
        results = []
        service.finished.connect(lambda run_id, result: results.append(result))
        service.start(PreparedExecution(run, (), ()))
        qtbot.waitUntil(lambda: bool(results), timeout=8000)
        assert results[0].status == d.ExecutionStatus.SUCCEEDED
        assert results[0].results[0].status == d.ActionStatus.COMPLETED
        archives = list(backup_dir.glob("*.zip"))
        assert len(archives) == 1
        from zipfile import ZipFile

        with ZipFile(archives[0]) as archive:
            assert any(name.endswith("sample.txt") for name in archive.namelist())
        assert str(archives[0]) in results[0].results[0].detail
        assert history.entries()[0].status == "succeeded"


def test_stop_cancels_backup_wait_without_starting_backup(qtbot, tmp_path):
    from datetime import UTC, datetime
    from threading import Event
    from uuid import uuid4

    from pylizlib.core.os.snap import SnapshotOperationPhase

    from snappy.model.script_management.execution_history import ExecutionHistory
    from snappy.model.script_management.execution_service import ExecutionService
    from snappy.model.script_management.execution_snapshot import PreparedExecution

    root = tmp_path / "catalogue"
    root.mkdir()
    backup_path = tmp_path / "backups"
    backup_path.mkdir()
    catalogue = SimpleNamespace(
        path_catalogue=root, remote_identity=None, settings=SimpleNamespace(backup_path=backup_path)
    )
    locked, release = Event(), Event()

    def hold():
        with catalogue_access(root):
            locked.set()
            release.wait(5)

    owner = Thread(target=hold)
    owner.start()
    assert locked.wait(5)
    now = datetime.now(UTC)
    action = d.CreateBackup("backup", "Backup", catalogue_id="cat", snapshot_id="snap")
    script = d.Script("job", "Job", "Ada", now, now, (d.ManualTrigger("play", "Play"), action))
    run = d.Execution(
        uuid4().hex,
        script,
        "play",
        now,
        results=(d.ActionResult("backup", "Backup", d.ActionStatus.WAITING),),
    )
    execution_root = tmp_path / "execution"
    execution_root.mkdir()
    history = ExecutionHistory(tmp_path / "history.sqlite")
    service = ExecutionService(history, execution_root, resolve_catalogue=lambda _: catalogue)
    updates, results = [], []
    service.catalogue_update.connect(lambda run_id, node, update: updates.append(update))
    service.finished.connect(lambda run_id, result: results.append(result))
    service.start(PreparedExecution(run, (), ()))
    try:
        qtbot.waitUntil(
            lambda: any(u.phase == SnapshotOperationPhase.WAITING_FOR_CATALOGUE for u in updates),
            timeout=5000,
        )
        assert service.stop(run.id)
        qtbot.waitUntil(lambda: bool(results), timeout=5000)
        assert results[0].status == d.ExecutionStatus.CANCELLED
        assert history.entries()[0].status == "cancelled"
        assert not list(backup_path.iterdir())
    finally:
        release.set()
        owner.join(5)
        service.pool.pool.waitForDone(5000)


def test_event_backup_rejects_recreated_or_unverified_snapshot(tmp_path, monkeypatch):
    root = tmp_path / "catalogue"
    root.mkdir()
    backups = tmp_path / "backups"
    backups.mkdir()
    settings = SimpleNamespace(
        backup_path=backups,
        client_state_directory=None,
        local_source_excluded_directory_prefixes=(),
    )
    snapshot = SimpleNamespace(id="snap", directories=[])
    catalogue = SimpleNamespace(
        path_catalogue=root, remote_identity=None, settings=settings, get_by_id=lambda _: snapshot
    )
    event = d.EventContext(d.EventType.SNAPSHOT_CREATED, "cat", d.SnapshotContext("snap", "Old"))
    action = d.CreateBackup("node", "Backup", source=d.TargetSource.EVENT)
    for verification in (False, None):
        handler = CatalogueBackupHandler(
            lambda _: catalogue, event, verify_event_snapshot=lambda *_: verification
        )
        with pytest.raises(ValueError, match="identity"):
            handler(action, SimpleNamespace(is_cancelled=False))
    assert not list(backups.iterdir())


def test_event_backup_accepts_edits_but_rejects_recreated_snapshot():
    from pathlib import Path
    from tempfile import TemporaryDirectory

    from pylizlib.core.os.snap import SnapshotCatalogue, SnapshotSettings

    from snappy.model.script_management.event_capture import (
        capture_catalogue_snapshot,
        verify_event_snapshot,
    )

    project = Path(__file__).resolve().parents[2]
    with TemporaryDirectory(prefix=".script-identity-test-", dir=project) as temp:
        root = Path(temp)
        backups = root / "backups"
        backups.mkdir()
        catalogue = SnapshotCatalogue(root / "catalogue", SnapshotSettings(backup_path=backups))
        original = catalogue.create_snapshot(snap_id="snap", name="Original", directory_paths=[])
        captured = capture_catalogue_snapshot(catalogue, original)
        event = d.EventContext(d.EventType.SNAPSHOT_CREATED, "cat", captured)
        catalogue.update_snapshot_with_result("snap", name="Updated", expected_snapshot=original)
        handler = CatalogueBackupHandler(
            lambda _: catalogue, event, verify_event_snapshot=verify_event_snapshot
        )
        action = d.CreateBackup("backup", "Backup", source=d.TargetSource.EVENT)
        result = handler(action, SimpleNamespace(is_cancelled=False))
        assert result.archive.is_file()
        current = catalogue.get_by_id("snap")
        catalogue.delete(current)
        catalogue.create_snapshot(snap_id="snap", name="Replacement", directory_paths=[])
        with pytest.raises(ValueError, match="identity"):
            handler(action, SimpleNamespace(is_cancelled=False))
        assert len(list(backups.glob("*.zip"))) == 1


def test_catalogue_wait_does_not_block_independent_command(qtbot, tmp_path):
    import shutil
    from datetime import UTC, datetime
    from threading import Event
    from uuid import uuid4

    from pylizlib.core.os.snap import SnapshotOperationPhase

    from snappy.model.script_management.execution_history import ExecutionHistory
    from snappy.model.script_management.execution_service import ExecutionService
    from snappy.model.script_management.execution_snapshot import PreparedExecution

    shell = shutil.which("sh")
    if not shell:
        pytest.skip("POSIX shell is unavailable")
    catalogue_root = tmp_path / "catalogue"
    catalogue_root.mkdir()
    backup_path = tmp_path / "backups"
    backup_path.mkdir()
    catalogue = SimpleNamespace(
        path_catalogue=catalogue_root,
        remote_identity=None,
        settings=SimpleNamespace(backup_path=backup_path),
    )
    held, release = Event(), Event()

    def lock_catalogue():
        with catalogue_access(catalogue_root):
            held.set()
            release.wait(5)

    owner = Thread(target=lock_catalogue)
    owner.start()
    assert held.wait(5)
    now = datetime.now(UTC)
    backup = d.CreateBackup("backup", "Backup", catalogue_id="cat", snapshot_id="snap")
    command = d.Command("cmd", "Echo", "Ada", now, now, "printf independent", "sh", shell)
    command_action = d.RunCommand("node", "Command", command_id="cmd")

    def prepared(action, commands=()):
        script = d.Script(
            uuid4().hex, "Job", "Ada", now, now, (d.ManualTrigger("play", "Play"), action)
        )
        run = d.Execution(
            uuid4().hex,
            script,
            "play",
            now,
            results=(d.ActionResult(action.id, action.name, d.ActionStatus.WAITING),),
        )
        return PreparedExecution(run, commands, ())

    waiting_run = prepared(backup)
    independent = prepared(command_action, (command,))
    execution_root = tmp_path / "execution"
    execution_root.mkdir()
    service = ExecutionService(
        ExecutionHistory(tmp_path / "history.sqlite"),
        execution_root,
        resolve_catalogue=lambda _: catalogue,
        max_threads=2,
    )
    updates, results = [], {}
    service.catalogue_update.connect(lambda run_id, node, update: updates.append(update))
    service.finished.connect(lambda run_id, result: results.update({run_id: result}))
    service.start(waiting_run)
    service.start(independent)
    try:
        qtbot.waitUntil(
            lambda: any(u.phase == SnapshotOperationPhase.WAITING_FOR_CATALOGUE for u in updates),
            timeout=5000,
        )
        qtbot.waitUntil(lambda: independent.execution.id in results, timeout=5000)
        assert results[independent.execution.id].status == d.ExecutionStatus.SUCCEEDED
        assert results[independent.execution.id].results[0].output == "independent"
        assert waiting_run.execution.id not in results
        assert service.stop(waiting_run.execution.id)
        qtbot.waitUntil(lambda: waiting_run.execution.id in results, timeout=5000)
        assert results[waiting_run.execution.id].status == d.ExecutionStatus.CANCELLED
    finally:
        release.set()
        owner.join(5)
        service.pool.pool.waitForDone(5000)
