"""Regression tests for new POSIX roots created by merge installation."""

import os
import stat

import pytest

from snappy.core.snap import SnapshotCatalogue, SnapshotSettings
from snappy.core.snap.operations import install

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX mode bits")


@pytest.fixture
def missing_merge_root(snapshot_workspace):
    destination = snapshot_workspace / "live"
    destination.mkdir()
    destination.chmod(0o750)
    (destination / "data").write_text("contents")
    (destination / "data").chmod(0o644)
    catalogue = SnapshotCatalogue(snapshot_workspace / "catalogue", SnapshotSettings())
    snapshot = catalogue.create_snapshot(
        snap_id="example", name="Example", directory_paths=[destination]
    )
    destination.rename(destination.with_name("former"))
    return catalogue, snapshot, destination


@pytest.mark.parametrize("mask", [0o022, 0o077])
def test_new_merge_root_stays_private_until_commit(missing_merge_root, monkeypatch, mask):
    catalogue, snapshot, destination = missing_merge_root
    real = install.publish_replacements

    def observe(journal, **options):
        assert stat.S_IMODE(destination.stat().st_mode) == 0o700
        real(journal, **options)
        assert stat.S_IMODE(destination.stat().st_mode) == 0o700

    monkeypatch.setattr(install, "publish_replacements", observe)
    previous = os.umask(mask)
    try:
        catalogue.install(snapshot, clear_destination=False)
    finally:
        os.umask(previous)
    assert stat.S_IMODE(destination.stat().st_mode) == 0o750
    assert (destination / "data").read_text() == "contents"


def test_merge_root_permissions_complete_on_recovery(missing_merge_root, monkeypatch):
    catalogue, snapshot, destination = missing_merge_root

    def interrupt(_payload):
        raise OSError("permission finalization interrupted")

    monkeypatch.setattr(install, "finalize_installed_root_modes", interrupt)
    with pytest.raises(install.SnapshotInstallMetadataError):
        catalogue.install(snapshot, clear_destination=False)
    assert stat.S_IMODE(destination.stat().st_mode) == 0o700
    assert (destination / "data").read_text() == "contents"
    reopened = SnapshotCatalogue(catalogue.path_catalogue, catalogue.settings)
    assert reopened.get_by_id(snapshot.id) is not None
    assert stat.S_IMODE(destination.stat().st_mode) == 0o750


def test_merge_root_stays_private_when_publication_rolls_back(missing_merge_root, monkeypatch):
    catalogue, snapshot, destination = missing_merge_root
    real = install.publish_replacements

    def interrupt(journal, **options):
        real(journal, **options)
        raise ValueError("publication interrupted")

    monkeypatch.setattr(install, "publish_replacements", interrupt)
    with pytest.raises(ValueError, match="publication interrupted"):
        catalogue.install(snapshot, clear_destination=False)
    assert stat.S_IMODE(destination.stat().st_mode) == 0o700
    assert not (destination / "data").exists()
    (retained,) = catalogue.list_retained_originals()
    assert retained.retained_path.read_text() == "contents"
