from threading import Event, Thread
from types import SimpleNamespace

from pylizlib.core.os.snap import SnapshotOperationPhase
from pylizlib.core.os.snap.storage.coordination import catalogue_access

from snappy.model.script_management.catalogue_access import (
    CatalogueActionCancelled,
    run_catalogue_action,
)


def test_catalogue_action_wait_is_cancellable(tmp_path):
    catalogue = SimpleNamespace(path_catalogue=tmp_path, remote_identity=None)
    acquired, release, cancelled = Event(), Event(), Event()
    updates, result = [], []

    def hold():
        with catalogue_access(tmp_path):
            acquired.set()
            release.wait(5)

    def script():
        try:
            run_catalogue_action(
                catalogue,
                lambda: result.append("executed"),
                is_cancelled=cancelled.is_set,
                on_update=updates.append,
            )
        except CatalogueActionCancelled:
            result.append("cancelled")

    owner = Thread(target=hold)
    owner.start()
    assert acquired.wait(5)
    worker = Thread(target=script)
    worker.start()
    try:
        from time import monotonic, sleep

        deadline = monotonic() + 5
        while not any(
            update.phase == SnapshotOperationPhase.WAITING_FOR_CATALOGUE for update in updates
        ):
            assert monotonic() < deadline
            sleep(0.01)
        cancelled.set()
        worker.join(5)
        assert not worker.is_alive()
        assert result == ["cancelled"]
    finally:
        release.set()
        worker.join(5)
        owner.join(5)


def test_catalogue_action_rejects_changed_selection(tmp_path):
    import pytest

    second = tmp_path / "other"
    second.mkdir()
    catalogue = SimpleNamespace(path_catalogue=tmp_path, remote_identity=None)

    def changed(update):
        if update.phase == SnapshotOperationPhase.PREPARING:
            catalogue.path_catalogue = second

    with pytest.raises(ValueError, match="changed"):
        run_catalogue_action(catalogue, lambda: None, is_cancelled=lambda: False, on_update=changed)
