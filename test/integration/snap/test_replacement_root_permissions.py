"""Whole-directory installation must retain local POSIX access restrictions."""

import os
import stat

import pytest

from snappy.core.snap import SnapshotCatalogue, SnapshotSettings


@pytest.mark.skipif(os.name != "posix", reason="POSIX mode bits")
@pytest.mark.parametrize(("captured", "local"), [(0o755, 0o700), (0o700, 0o755), (0o705, 0o750)])
def test_install_restricts_root_permissions(snapshot_workspace, captured, local):
    destination = snapshot_workspace / "live"
    destination.mkdir()
    destination.chmod(captured)
    payload = destination / "data"
    payload.write_text("captured")
    catalogue = SnapshotCatalogue(snapshot_workspace / "catalogue", SnapshotSettings())
    snapshot = catalogue.create_snapshot(
        snap_id="example", name="Example", directory_paths=[destination]
    )
    destination.chmod(local)
    payload.write_text("local")
    catalogue.install(snapshot, clear_destination=True)
    assert payload.read_text() == "captured"
    assert stat.S_IMODE(destination.stat().st_mode) == captured & local
