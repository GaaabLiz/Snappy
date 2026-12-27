from queue import Queue
from threading import Event, Thread
from types import SimpleNamespace

from pylizlib.core.os.snap import SnapshotOperationPhase
from pylizlib.core.os.snap.storage.coordination import catalogue_access

from snappy.model.script_management.catalogue_access import (
    CatalogueActionCancelled,
    run_catalogue_action,
)


def _read_subprocess_line(stream):
    """Wait for a subprocess pipe on POSIX and Windows."""
    lines = Queue()
    Thread(target=lambda: lines.put(stream.readline()), daemon=True).start()
    return lines.get(timeout=10).strip()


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


def test_catalogue_lock_is_shared_between_processes(tmp_path):
    import os
    import subprocess
    import sys
    import textwrap

    program = textwrap.dedent("""
        import sys
        from pathlib import Path
        from pylizlib.core.os.snap.storage.coordination import catalogue_access
        with catalogue_access(Path(sys.argv[1])):
            print("LOCK_ACQUIRED", flush=True)
            sys.stdin.readline()
    """)
    process = subprocess.Popen(
        [sys.executable, "-u", "-c", program, str(tmp_path)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=os.environ.copy(),
    )
    try:
        assert _read_subprocess_line(process.stdout) == "LOCK_ACQUIRED"
        catalogue = SimpleNamespace(path_catalogue=tmp_path, remote_identity=None)
        cancellation = Event()
        updates = []

        def observe(update):
            updates.append(update)
            if update.phase == SnapshotOperationPhase.WAITING_FOR_CATALOGUE:
                cancellation.set()

        import pytest

        with pytest.raises(CatalogueActionCancelled):
            run_catalogue_action(
                catalogue, lambda: None, is_cancelled=cancellation.is_set, on_update=observe
            )
        assert any(
            update.phase == SnapshotOperationPhase.WAITING_FOR_CATALOGUE for update in updates
        )
    finally:
        process.communicate(input="release\n", timeout=10)
    assert process.returncode == 0
    assert (
        run_catalogue_action(catalogue, lambda: "available", is_cancelled=lambda: False)
        == "available"
    )


def test_event_capture_happens_under_lock_and_delivery_after_release(tmp_path):
    from snappy.domain import script_definitions as d
    from snappy.model.script_management.catalogue_events import execute_catalogue_event

    catalogue = SimpleNamespace(path_catalogue=tmp_path, remote_identity=None)
    observed = []

    def another_thread_can_lock():
        outcome = []

        def attempt():
            try:
                with catalogue_access(tmp_path):
                    outcome.append(True)
            except Exception:
                outcome.append(False)

        thread = Thread(target=attempt)
        thread.start()
        thread.join(5)
        assert not thread.is_alive()
        return outcome[0]

    def capture(result):
        observed.append(("capture", another_thread_can_lock()))
        return d.EventContext(
            d.EventType.SNAPSHOT_DELETED,
            "cat",
            d.SnapshotContext("id", "Deleted", ("original-tag",)),
        )

    def publish(context):
        observed.append(("publish", another_thread_can_lock()))
        assert context.snapshot.tags == ("original-tag",)

    result = execute_catalogue_event(
        catalogue, lambda: "removed", capture, publish, is_cancelled=lambda: False
    )
    assert result == "removed"
    assert observed == [("capture", False), ("publish", True)]


def test_event_capture_failure_does_not_reverse_source_result(tmp_path):
    from snappy.model.script_management.catalogue_events import execute_catalogue_event

    catalogue = SimpleNamespace(path_catalogue=tmp_path, remote_identity=None)
    errors, delivered = [], []

    def fail(_result):
        raise ValueError("missing event metadata")

    assert (
        execute_catalogue_event(
            catalogue,
            lambda: "saved",
            fail,
            delivered.append,
            is_cancelled=lambda: False,
            on_delivery_error=errors.append,
        )
        == "saved"
    )
    assert not delivered
    assert str(errors[0]) == "missing event metadata"


def test_deletion_event_uses_metadata_captured_before_removal(tmp_path):
    from snappy.domain import script_definitions as d
    from snappy.model.script_management.catalogue_events import execute_catalogue_event

    catalogue = SimpleNamespace(path_catalogue=tmp_path, remote_identity=None)
    item = tmp_path / "snapshot.txt"
    item.write_text("original-tag")
    delivered = []

    def before():
        return item.read_text()

    def delete():
        item.unlink()
        return "deleted"

    def capture(result, tag):
        assert result == "deleted"
        assert not item.exists()
        return d.EventContext(
            d.EventType.SNAPSHOT_DELETED, "cat", d.SnapshotContext("id", "Deleted", (tag,))
        )

    assert (
        execute_catalogue_event(
            catalogue, delete, capture, delivered.append, before=before, is_cancelled=lambda: False
        )
        == "deleted"
    )
    assert delivered[0].snapshot.tags == ("original-tag",)


def test_catalogue_action_rejects_changed_remote_identity(tmp_path):
    import pytest

    catalogue = SimpleNamespace(path_catalogue=tmp_path, remote_identity=None)

    def changed(update):
        if update.phase == SnapshotOperationPhase.PREPARING:
            catalogue.remote_identity = object()

    with pytest.raises(ValueError, match="changed"):
        run_catalogue_action(catalogue, lambda: None, is_cancelled=lambda: False, on_update=changed)


def test_other_process_waits_for_script_catalogue_operation(tmp_path):
    import os
    import subprocess
    import sys
    import textwrap

    program = textwrap.dedent("""
        import sys
        from pathlib import Path
        from pylizlib.core.os.snap import run_snapshot_operation, SnapshotOperationPhase
        from pylizlib.core.os.snap.storage.coordination import catalogue_access
        def update(item):
            if item.phase == SnapshotOperationPhase.WAITING_FOR_CATALOGUE:
                print("WAITING", flush=True)
        def operation():
            with catalogue_access(Path(sys.argv[1])):
                print("ENTERED", flush=True)
        run_snapshot_operation(operation, on_update=update)
    """)
    child = None

    def script_action():
        nonlocal child
        child = subprocess.Popen(
            [sys.executable, "-u", "-c", program, str(tmp_path)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=os.environ.copy(),
        )
        assert _read_subprocess_line(child.stdout) == "WAITING"
        assert child.poll() is None
        return "released"

    catalogue = SimpleNamespace(path_catalogue=tmp_path, remote_identity=None)
    try:
        assert (
            run_catalogue_action(catalogue, script_action, is_cancelled=lambda: False) == "released"
        )
        stdout, stderr = child.communicate(timeout=10)
        assert child.returncode == 0, stderr
        assert "ENTERED" in stdout
    finally:
        if child is not None and child.poll() is None:
            child.kill()
            child.communicate(timeout=10)


def test_real_snapshot_deletion_captures_tags_before_removal():
    from pathlib import Path
    from tempfile import TemporaryDirectory

    from pylizlib.core.os.snap import SnapshotCatalogue

    from snappy.domain import script_definitions as d
    from snappy.model.script_management.catalogue_events import execute_catalogue_event
    from snappy.model.script_management.event_capture import build_event, capture_snapshot

    project = Path(__file__).resolve().parents[2]
    with TemporaryDirectory(prefix=".script-event-test-", dir=project) as temp:
        catalogue = SnapshotCatalogue(Path(temp) / "catalogue")
        snapshot = catalogue.create_snapshot(
            snap_id="snapshot", name="Original", tags=["important"], directory_paths=[]
        )
        events = []
        execute_catalogue_event(
            catalogue,
            lambda: catalogue.delete(snapshot),
            lambda result, before: build_event(
                d.EventType.SNAPSHOT_DELETED, "cat", snapshot=before
            ),
            events.append,
            before=lambda: capture_snapshot(catalogue.get_by_id(snapshot.id)),
            is_cancelled=lambda: False,
        )
        assert catalogue.get_by_id(snapshot.id) is None
        assert events[0].snapshot.tags == ("important",)
        assert events[0].snapshot.id == "snapshot"


def test_source_action_history_is_written_after_catalogue_unlock(tmp_path, monkeypatch):
    from contextlib import closing

    from snappy.domain import script_definitions as d
    from snappy.model import history as history_module
    from snappy.model.script_management.catalogue_events import execute_catalogue_event

    catalogue = SimpleNamespace(path_catalogue=tmp_path, remote_identity=None)
    database = tmp_path / "actions.sqlite"
    monkeypatch.setattr(history_module, "PATH_ACTION_HISTORY_DB", database)
    assert history_module.init_action_history_db()
    checks = []
    original_connection = history_module._get_connection

    def checked_connection():
        acquired = []

        def competitor():
            try:
                with catalogue_access(tmp_path):
                    acquired.append(True)
            except Exception:
                acquired.append(False)

        worker = Thread(target=competitor)
        worker.start()
        worker.join(5)
        checks.extend(acquired)
        return original_connection()

    monkeypatch.setattr(history_module, "_get_connection", checked_connection)

    def operation():
        history_module.log_action("Catalogue", "test", "done")
        return "ok"

    def capture(_):
        return d.EventContext(d.EventType.SNAPSHOT_CREATED, "cat", d.SnapshotContext("id", "Name"))

    execute_catalogue_event(
        catalogue, operation, capture, lambda _: None, is_cancelled=lambda: False
    )
    assert checks == [True]
    with closing(original_connection()) as connection:
        assert connection.execute("SELECT details FROM action_history").fetchone()[0] == "done"
