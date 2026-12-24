from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from pylizlib.core.os.snap import SnapshotCatalogue

from snappy.domain import script_definitions as d
from snappy.model.script_management.catalogue_event_producers import produce_catalogue_event


@pytest.mark.parametrize("event", list(d.EventType))
def test_catalogue_producer_captures_successful_event(event):
    project = Path(__file__).resolve().parents[2]
    with TemporaryDirectory(prefix=".script-producer-test-", dir=project) as temp:
        root = Path(temp)
        catalogue = SnapshotCatalogue(root / "catalogue")
        installed = root / "installed"
        installed.mkdir()
        if event is not d.EventType.SNAPSHOT_CREATED:
            catalogue.create_snapshot(
                snap_id="snap",
                name="Original",
                tags=["tag"],
                directory_paths=[installed] if event is d.EventType.SNAPSHOT_INSTALLED else [],
            )
        events, errors = [], []

        def operation():
            if event is d.EventType.SNAPSHOT_CREATED:
                return catalogue.create_snapshot(
                    snap_id="snap", name="Original", tags=["tag"], directory_paths=[]
                )
            if event is d.EventType.SNAPSHOT_DELETED:
                return catalogue.delete(catalogue.get_by_id("snap"))
            if event is d.EventType.SNAPSHOT_DUPLICATED:
                return catalogue.duplicate_by_id("snap")
            if event is d.EventType.SNAPSHOT_EDITED:
                return catalogue.update_snapshot_with_result("snap", name="Edited")
            if event is d.EventType.SNAPSHOT_INSTALLED:
                snapshot = catalogue.get_by_id("snap")
                catalogue.install(snapshot)
                return ((snapshot.directories[0].folder_id, installed),)
            if event is d.EventType.BACKUP_CREATED:
                return root / "backup.zip"
            return None

        produce_catalogue_event(
            catalogue,
            "cat",
            event,
            "snap",
            operation,
            events.append,
            is_cancelled=lambda: False,
            backup_id="backup" if event is d.EventType.BACKUP_DELETED else "",
            associations_from_result=lambda result: result,
            on_delivery_error=errors.append,
        )
        assert not errors
        assert len(events) == 1 and events[0].event is event
        assert events[0].snapshot.tags == ("tag",)
        assert events[0].snapshot.incarnation_id
        if event is d.EventType.SNAPSHOT_DUPLICATED:
            assert events[0].source.id == "snap" and events[0].snapshot.id != "snap"
        if event is d.EventType.SNAPSHOT_DELETED:
            assert catalogue.get_by_id("snap") is None
        if event is d.EventType.SNAPSHOT_INSTALLED:
            assert events[0].associations[0].path == str(installed)
            assert events[0].associations[0].installation_id
        if event is d.EventType.BACKUP_DELETED:
            assert events[0].backup_id == "backup"


def test_backup_deletion_producer_keeps_id_when_snapshot_is_missing():
    project = Path(__file__).resolve().parents[2]
    with TemporaryDirectory(prefix=".script-producer-test-", dir=project) as temp:
        catalogue = SnapshotCatalogue(Path(temp) / "catalogue")
        events = []
        produce_catalogue_event(
            catalogue,
            "cat",
            d.EventType.BACKUP_DELETED,
            "missing",
            lambda: None,
            events.append,
            backup_id="backup",
            is_cancelled=lambda: False,
        )
        assert events[0].snapshot is None
        assert events[0].associated_snapshot_id == "missing"


def test_failed_source_operation_does_not_deliver_event():
    project = Path(__file__).resolve().parents[2]
    with TemporaryDirectory(prefix=".script-producer-test-", dir=project) as temp:
        catalogue = SnapshotCatalogue(Path(temp) / "catalogue")
        events = []

        def fail():
            raise ValueError("source failed")

        with pytest.raises(ValueError, match="source failed"):
            produce_catalogue_event(
                catalogue,
                "cat",
                d.EventType.SNAPSHOT_CREATED,
                "snap",
                fail,
                events.append,
                is_cancelled=lambda: False,
            )
        assert not events


def test_created_event_starts_one_real_backup_without_manual_recursion(qtbot):
    from datetime import UTC, datetime
    from threading import Thread

    from pylizlib.core.os.snap import SnapshotSettings

    from snappy.model.script_management.definition_store import (
        DefinitionChange,
        DefinitionStore,
        LocalEnvironment,
    )
    from snappy.model.script_management.event_delivery import EventDelivery
    from snappy.model.script_management.execution_history import ExecutionHistory
    from snappy.model.script_management.execution_service import ExecutionService

    project = Path(__file__).resolve().parents[2]
    with TemporaryDirectory(prefix=".script-event-run-test-", dir=project) as temp:
        root = Path(temp)
        definitions = root / "definitions"
        definitions.mkdir()
        backups = root / "backups"
        backups.mkdir()
        execution = root / "execution"
        execution.mkdir()
        catalogue = SnapshotCatalogue(root / "catalogue", SnapshotSettings(backup_path=backups))
        now = datetime.now(UTC)
        trigger = d.AutomaticTrigger("auto", "Auto", event=d.EventType.SNAPSHOT_CREATED)
        action = d.CreateBackup("backup", "Backup", source=d.TargetSource.EVENT)
        script = d.Script("job", "Job", "Ada", now, now, (trigger, action), automatic_enabled=True)
        store = DefinitionStore(definitions, environment=LocalEnvironment(frozenset(), {}))
        store.save_many((DefinitionChange(script, None),))
        history = ExecutionHistory(root / "history.sqlite")
        service = ExecutionService(history, execution, resolve_catalogue=lambda _: catalogue)
        delivery = EventDelivery(store, service)
        accepted, failed, finished = [], [], []
        delivery.accepted.connect(lambda *args: accepted.append(args))
        delivery.failed.connect(lambda *args: failed.append(args))
        service.finished.connect(lambda run_id, result: finished.append(result))
        errors = []

        def producer():
            try:
                produce_catalogue_event(
                    catalogue,
                    "cat",
                    d.EventType.SNAPSHOT_CREATED,
                    "snap",
                    lambda: catalogue.create_snapshot(
                        snap_id="snap", name="Original", directory_paths=[]
                    ),
                    delivery.publish,
                    is_cancelled=lambda: False,
                    on_delivery_error=errors.append,
                )
            except Exception as error:
                errors.append(error)

        worker = Thread(target=producer)
        worker.start()
        qtbot.waitUntil(lambda: bool(finished) or bool(failed) or bool(errors), timeout=8000)
        worker.join(5)
        try:
            assert not errors and not failed
            assert len(accepted) == len(finished) == 1
            assert finished[0].status == d.ExecutionStatus.SUCCEEDED
            assert len(list(backups.glob("*.zip"))) == 1
            assert len(history.entries()) == 1
        finally:
            delivery.pool.waitForDone(5000)
            service.pool.pool.waitForDone(5000)


@pytest.mark.parametrize("same_snapshot", [False, True])
@pytest.mark.parametrize("mapped", [False, True])
def test_installation_event_rejects_replaced_generation(same_snapshot, mapped):
    from pylizlib.core.os.snap import SnapshotSettings

    from snappy.model.script_management.catalogue_associations import run_associated_action
    from snappy.model.script_management.event_capture import verify_event_snapshot

    project = Path(__file__).resolve().parents[2]
    with TemporaryDirectory(prefix=".script-install-generation-", dir=project) as temp:
        root = Path(temp)
        installed = root / "installed"
        installed.mkdir()
        (installed / "config.txt").write_text("first")
        catalogue = SnapshotCatalogue(
            root / "catalogue",
            SnapshotSettings(client_state_directory=root / "client" if mapped else None),
        )
        first = catalogue.create_snapshot(
            snap_id="first", name="First", directory_paths=[installed]
        )
        folder_id = first.directories[0].folder_id
        events = []
        produce_catalogue_event(
            catalogue,
            "cat",
            d.EventType.SNAPSHOT_INSTALLED,
            first.id,
            lambda: catalogue.install(first),
            events.append,
            is_cancelled=lambda: False,
            associations_from_result=lambda _: ((folder_id, installed),),
        )
        (event,) = events
        captured = event.associations[0].installation_id
        assert captured
        target = d.FileTarget(
            d.FileLocation.SNAPSHOT_FOLDER,
            "config.txt",
            association_source=d.AssociationSource.INSTALLATION,
            folder_id=folder_id,
        )

        def read_event_folder():
            return run_associated_action(
                target,
                event,
                lambda _: catalogue,
                lambda directory: (directory / "config.txt").read_text(),
                is_cancelled=lambda: False,
                verify_event_snapshot=verify_event_snapshot,
            )

        assert read_event_folder() == "first"
        next_snapshot = first
        if not same_snapshot:
            (installed / "config.txt").write_text("second")
            next_snapshot = catalogue.create_snapshot(
                snap_id="second",
                name="Second",
                directory_paths=[installed],
            )
        catalogue.install(next_snapshot)
        assert catalogue.installation_identity(first.id, folder_id, installed) != captured
        with pytest.raises(ValueError, match="installation has changed"):
            read_event_folder()
