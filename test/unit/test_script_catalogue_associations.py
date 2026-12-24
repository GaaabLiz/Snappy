import platform
from threading import Thread
from types import SimpleNamespace

import pytest
from pylizlib.core.os.snap.storage.coordination import catalogue_access

from snappy.domain import script_definitions as d
from snappy.model.script_management.catalogue_associations import run_associated_action


def test_configured_association_uses_client_mapping_under_lock(tmp_path):
    root = tmp_path / "catalogue"
    root.mkdir()
    folder = tmp_path / "local"
    folder.mkdir()
    snapshot = SimpleNamespace(
        id="snap",
        os_created=platform.system(),
        directories=[SimpleNamespace(folder_id="folder", original_path="/other-client/path")],
    )
    catalogue = SimpleNamespace(
        path_catalogue=root,
        remote_identity=None,
        settings=SimpleNamespace(client_state_directory=tmp_path),
        get_by_id=lambda _: snapshot,
        get_client_paths=lambda _: {"folder": folder},
    )
    target = d.FileTarget(
        d.FileLocation.SNAPSHOT_FOLDER,
        "config.txt",
        catalogue_id="cat",
        snapshot_id="snap",
        folder_id="folder",
    )
    outcomes = []

    def use(selected):
        def competitor():
            try:
                with catalogue_access(root):
                    outcomes.append("entered")
            except Exception:
                outcomes.append("busy")

        thread = Thread(target=competitor)
        thread.start()
        thread.join(5)
        assert selected == folder and outcomes == ["busy"]
        return "ok"

    assert (
        run_associated_action(target, None, lambda _: catalogue, use, is_cancelled=lambda: False)
        == "ok"
    )


def test_event_association_fails_closed_without_verifier(tmp_path):
    target = d.FileTarget(
        d.FileLocation.SNAPSHOT_FOLDER,
        "config.txt",
        association_source=d.AssociationSource.EVENT_SNAPSHOT,
        folder_id="folder",
    )
    context = d.EventContext(d.EventType.SNAPSHOT_CREATED, "cat", d.SnapshotContext("snap", "Snap"))
    with pytest.raises(ValueError, match="identity"):
        run_associated_action(
            target, context, lambda _: None, lambda _: None, is_cancelled=lambda: False
        )


def test_installation_uses_event_path_and_checks_snapshot_identity(tmp_path):
    root = tmp_path / "catalogue"
    root.mkdir()
    installed = tmp_path / "installed"
    installed.mkdir()
    snapshot = SimpleNamespace(
        id="snap",
        os_created=platform.system(),
        directories=[SimpleNamespace(folder_id="folder", original_path="/other-client/path")],
    )
    catalogue = SimpleNamespace(
        path_catalogue=root,
        remote_identity=None,
        settings=SimpleNamespace(client_state_directory=None),
        get_by_id=lambda _: snapshot,
        installation_identity=lambda *_: "generation",
    )
    target = d.FileTarget(
        d.FileLocation.SNAPSHOT_FOLDER,
        "config.txt",
        association_source=d.AssociationSource.INSTALLATION,
        folder_id="folder",
    )
    context = d.EventContext(
        d.EventType.SNAPSHOT_INSTALLED,
        "cat",
        d.SnapshotContext("snap", "S"),
        associations=(d.Association("folder", str(installed), "generation"),),
    )
    kwargs = dict(is_cancelled=lambda: False, verify_event_snapshot=lambda *_: True)
    assert (
        run_associated_action(target, context, lambda _: catalogue, lambda path: path, **kwargs)
        == installed
    )
    kwargs["verify_event_snapshot"] = lambda *_: False
    with pytest.raises(ValueError, match="identity"):
        run_associated_action(target, context, lambda _: catalogue, lambda path: path, **kwargs)


def test_remote_association_does_not_use_other_clients_path(tmp_path):
    root = tmp_path / "catalogue"
    root.mkdir()
    folder = tmp_path / "foreign"
    folder.mkdir()
    snapshot = SimpleNamespace(
        id="snap",
        os_created=platform.system(),
        directories=[SimpleNamespace(folder_id="folder", original_path=str(folder))],
    )

    with catalogue_access(root):
        pass

    class Remote:
        def verify(self, path):
            assert path == root

    catalogue = SimpleNamespace(
        path_catalogue=root,
        remote_identity=Remote(),
        settings=SimpleNamespace(client_state_directory=None),
        get_by_id=lambda _: snapshot,
    )
    target = d.FileTarget(
        d.FileLocation.SNAPSHOT_FOLDER,
        "config.txt",
        catalogue_id="cat",
        snapshot_id="snap",
        folder_id="folder",
    )
    with pytest.raises(ValueError, match="mapping"):
        run_associated_action(
            target, None, lambda _: catalogue, lambda _: None, is_cancelled=lambda: False
        )


def test_association_uses_mapping_updated_while_waiting(tmp_path):
    from threading import Event

    from pylizlib.core.os.snap import SnapshotOperationPhase

    root = tmp_path / "catalogue"
    root.mkdir()
    first, latest = tmp_path / "first", tmp_path / "latest"
    first.mkdir()
    latest.mkdir()
    snapshot = SimpleNamespace(
        id="snap",
        os_created=platform.system(),
        directories=[SimpleNamespace(folder_id="folder", original_path=str(first))],
    )
    paths = {"folder": first}
    catalogue = SimpleNamespace(
        path_catalogue=root,
        remote_identity=None,
        settings=SimpleNamespace(client_state_directory=tmp_path),
        get_by_id=lambda _: snapshot,
        get_client_paths=lambda _: dict(paths),
    )
    target = d.FileTarget(
        d.FileLocation.SNAPSHOT_FOLDER,
        "config.txt",
        catalogue_id="cat",
        snapshot_id="snap",
        folder_id="folder",
    )
    acquired, release, waiting = Event(), Event(), Event()
    results = []

    def hold():
        with catalogue_access(root):
            acquired.set()
            release.wait(5)

    def update_status(status):
        if status.phase is SnapshotOperationPhase.WAITING_FOR_CATALOGUE:
            waiting.set()

    def worker():
        results.append(
            run_associated_action(
                target,
                None,
                lambda _: catalogue,
                lambda path: path,
                is_cancelled=lambda: False,
                on_update=update_status,
            )
        )

    owner = Thread(target=hold)
    owner.start()
    assert acquired.wait(5)
    thread = Thread(target=worker)
    thread.start()
    try:
        assert waiting.wait(5)
        paths["folder"] = latest
    finally:
        release.set()
        thread.join(5)
        owner.join(5)
    assert not thread.is_alive()
    assert results == [latest]


def test_execution_edits_real_association_without_history_under_catalogue_lock(qtbot):
    from contextlib import contextmanager
    from datetime import UTC, datetime
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from uuid import uuid4

    from pylizlib.core.os.snap import SnapshotCatalogue

    from snappy.model.script_management.execution_history import ExecutionHistory
    from snappy.model.script_management.execution_service import ExecutionService
    from snappy.model.script_management.execution_snapshot import PreparedExecution

    project = Path(__file__).resolve().parents[2]
    with TemporaryDirectory(prefix=".script-association-test-", dir=project) as temp:
        root = Path(temp)
        folder = root / "source"
        folder.mkdir()
        path = folder / "config.ini"
        path.write_text("[main]\nkey = old\n")
        catalogue = SnapshotCatalogue(root / "catalogue")
        snapshot = catalogue.create_snapshot(
            snap_id="snap", name="Original", directory_paths=[folder]
        )
        target = d.FileTarget(
            d.FileLocation.SNAPSHOT_FOLDER,
            "config.ini",
            catalogue_id="cat",
            snapshot_id="snap",
            folder_id=snapshot.directories[0].folder_id,
        )
        action = d.SetIni("node", "Edit", target=target, section="main", key="key", value="new")
        now = datetime.now(UTC)
        script = d.Script("job", "Job", "Ada", now, now, (d.ManualTrigger("play", "Play"), action))
        run = d.Execution(
            uuid4().hex,
            script,
            "play",
            now,
            results=(d.ActionResult("node", "Edit", d.ActionStatus.WAITING),),
        )
        history = ExecutionHistory(root / "history.sqlite")
        execution_root = root / "execution"
        execution_root.mkdir()
        original_connect = history._connect
        observed = []

        @contextmanager
        def checked_connect():
            outcome = []

            def try_lock():
                try:
                    with catalogue_access(catalogue.path_catalogue):
                        outcome.append("free")
                except Exception:
                    outcome.append("busy")

            competitor = Thread(target=try_lock)
            competitor.start()
            competitor.join(5)
            assert outcome == ["free"]
            observed.append(True)
            with original_connect() as connection:
                yield connection

        history._connect = checked_connect
        service = ExecutionService(history, execution_root, resolve_catalogue=lambda _: catalogue)
        results = []
        service.finished.connect(lambda run_id, result: results.append(result))
        service.start(PreparedExecution(run, (), ()))
        qtbot.waitUntil(lambda: bool(results), timeout=8000)
        assert results[0].status == d.ExecutionStatus.SUCCEEDED
        assert path.read_text() == "[main]\nkey = new\n"
        assert observed
        assert "recovery copy:" in results[0].results[0].detail


def test_event_association_rejects_recreated_snapshot(qtbot):
    from datetime import UTC, datetime
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from uuid import uuid4

    from pylizlib.core.os.snap import SnapshotCatalogue

    from snappy.model.script_management.event_capture import capture_catalogue_snapshot
    from snappy.model.script_management.execution_history import ExecutionHistory
    from snappy.model.script_management.execution_service import ExecutionService
    from snappy.model.script_management.execution_snapshot import PreparedExecution

    project = Path(__file__).resolve().parents[2]
    with TemporaryDirectory(prefix=".script-association-event-", dir=project) as temp:
        root = Path(temp)
        folder = root / "source"
        folder.mkdir()
        path = folder / "file.txt"
        path.write_text("old")
        catalogue = SnapshotCatalogue(root / "catalogue")
        original = catalogue.create_snapshot(
            snap_id="snap", name="Original", directory_paths=[folder]
        )
        context = d.EventContext(
            d.EventType.SNAPSHOT_CREATED, "cat", capture_catalogue_snapshot(catalogue, original)
        )
        target = d.FileTarget(
            d.FileLocation.SNAPSHOT_FOLDER,
            "file.txt",
            association_source=d.AssociationSource.EVENT_SNAPSHOT,
            folder_id=original.directories[0].folder_id,
        )
        action = d.ReplaceText("node", "Edit", target=target, find="old", replacement="new")
        now = datetime.now(UTC)
        script = d.Script("job", "Job", "Ada", now, now, (d.ManualTrigger("play", "Play"), action))
        execution_root = root / "execution"
        execution_root.mkdir()
        history = ExecutionHistory(root / "history.sqlite")
        service = ExecutionService(history, execution_root, resolve_catalogue=lambda _: catalogue)
        results = []
        service.finished.connect(lambda run_id, result: results.append(result))

        def execute():
            run = d.Execution(
                uuid4().hex,
                script,
                "play",
                now,
                context=context,
                results=(d.ActionResult("node", "Edit", d.ActionStatus.WAITING),),
            )
            service.start(PreparedExecution(run, (), ()))
            expected = len(results) + 1
            qtbot.waitUntil(lambda: len(results) == expected, timeout=8000)
            return results[-1]

        assert execute().status == d.ExecutionStatus.SUCCEEDED
        assert path.read_text() == "new"
        catalogue.delete(catalogue.get_by_id("snap"))
        catalogue.create_snapshot(snap_id="snap", name="Replacement", directory_paths=[folder])
        path.write_text("old")
        result = execute()
        assert result.status == d.ExecutionStatus.FAILED
        assert "identity" in result.results[0].detail.lower()
        assert path.read_text() == "old"


def test_catalogue_selection_change_prevents_association_access(tmp_path):
    from pylizlib.core.os.snap import SnapshotOperationPhase

    root = tmp_path / "catalogue"
    root.mkdir()
    catalogue = SimpleNamespace(path_catalogue=root, remote_identity=None)
    selected = [catalogue]
    target = d.FileTarget(
        d.FileLocation.SNAPSHOT_FOLDER,
        "config.txt",
        catalogue_id="cat",
        snapshot_id="snap",
        folder_id="folder",
    )

    def update_status(status):
        if status.phase is SnapshotOperationPhase.PREPARING:
            selected[0] = None

    with pytest.raises(ValueError, match="changed"):
        run_associated_action(
            target,
            None,
            lambda _: selected[0],
            lambda _: None,
            is_cancelled=lambda: False,
            on_update=update_status,
        )
