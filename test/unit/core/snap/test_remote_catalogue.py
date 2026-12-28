from uuid import uuid4

import pytest
from pylizlib.core.os.filesystem.mounts import MountIdentity

from snappy.core.snap import (
    RemoteCatalogueIdentity,
    RemoteCatalogueMismatch,
    RemoteCatalogueUnavailable,
    RemoteShareMismatch,
    SnapshotCatalogue,
    SnapshotSettings,
)


def test_remote_catalogue_never_creates_missing_directory(tmp_path):
    root = tmp_path / "disconnected"
    with pytest.raises(RemoteCatalogueUnavailable):
        SnapshotCatalogue(
            root, remote_identity=RemoteCatalogueIdentity("smb", "//host/share", uuid4())
        )
    assert not root.exists()


def test_remote_catalogue_rechecks_mount_and_catalogue_identity(monkeypatch, tmp_path):
    from snappy.core.snap.storage import remote

    observed = MountIdentity("smbfs", "//user@HOST/share")
    monkeypatch.setattr(remote, "get_mount_identity", lambda _: observed)
    identity = RemoteCatalogueIdentity("smb", "//host/share", uuid4())
    marker = tmp_path / ".snappy_catalogue_id"
    with pytest.raises(RemoteCatalogueMismatch):
        SnapshotCatalogue(tmp_path, remote_identity=identity)
    assert not marker.exists()
    marker.write_text(identity.catalogue_id.hex)
    catalogue = SnapshotCatalogue(
        tmp_path,
        SnapshotSettings(client_state_directory=tmp_path.with_name(tmp_path.name + "-client")),
        remote_identity=identity,
    )
    observed = MountIdentity("apfs", "/dev/disk1")
    with pytest.raises(RemoteShareMismatch):
        catalogue.get_all()
    assert not (tmp_path / ".snappy_catalogue.lock").exists()


def test_remote_provision_is_explicit_and_never_recreates_missing_lock(monkeypatch, tmp_path):
    from snappy.core.snap.storage import remote
    from snappy.core.snap.storage.coordination import CATALOGUE_RANGE_LOCK_FILENAME

    monkeypatch.setattr(
        remote, "get_mount_identity", lambda _: MountIdentity("cifs", "//host/share")
    )
    identity = RemoteCatalogueIdentity.provision(tmp_path, filesystem="smb", source="//host/share")
    catalogue = SnapshotCatalogue(
        tmp_path,
        SnapshotSettings(client_state_directory=tmp_path.with_name(tmp_path.name + "-client")),
        remote_identity=identity,
    )
    assert catalogue.get_all() == []
    path = tmp_path / CATALOGUE_RANGE_LOCK_FILENAME
    path.unlink()
    with pytest.raises(FileNotFoundError):
        catalogue.get_all()
    assert not path.exists()


def test_mount_is_rechecked_before_snapshot_metadata_publication(monkeypatch, tmp_path):
    from snappy.core.snap.serializer import SnapshotSerializer
    from snappy.core.snap.storage import remote
    from snappy.core.snap.storage.coordination import catalogue_access

    observed = MountIdentity("cifs", "//host/share")
    monkeypatch.setattr(remote, "get_mount_identity", lambda _: observed)
    identity = RemoteCatalogueIdentity.provision(tmp_path, filesystem="smb", source="//host/share")
    target = tmp_path / "test.json"
    with catalogue_access(tmp_path, verify_root=identity.verify):
        observed = MountIdentity("apfs", "/dev/disk1")
        with pytest.raises(RemoteShareMismatch):
            SnapshotSerializer.write_text(target, "{}")
    assert not target.exists()
