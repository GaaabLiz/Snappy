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
        associations=(d.Association("folder", str(installed)),),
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
