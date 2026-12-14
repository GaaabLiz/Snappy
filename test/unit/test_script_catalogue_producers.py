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
        if event is not d.EventType.SNAPSHOT_CREATED:
            catalogue.create_snapshot(
                snap_id="snap", name="Original", tags=["tag"], directory_paths=[]
            )
        events, errors = [], []
        if event is d.EventType.SNAPSHOT_CREATED:
            operation = lambda: catalogue.create_snapshot(
                snap_id="snap", name="Original", tags=["tag"], directory_paths=[]
            )
        elif event is d.EventType.SNAPSHOT_DELETED:
            operation = lambda: catalogue.delete(catalogue.get_by_id("snap"))
        elif event is d.EventType.SNAPSHOT_DUPLICATED:
            operation = lambda: catalogue.duplicate_by_id("snap")
        elif event is d.EventType.SNAPSHOT_EDITED:
            operation = lambda: catalogue.update_snapshot_with_result("snap", name="Edited")
        elif event is d.EventType.SNAPSHOT_INSTALLED:
            operation = lambda: (("folder", root),)
        elif event is d.EventType.BACKUP_CREATED:
            operation = lambda: root / "backup.zip"
        else:
            operation = lambda: None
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
            assert events[0].associations[0].path == str(root)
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
