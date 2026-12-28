"""Regression tests for the Snappy-only storage namespace."""

import pytest

from snappy.core.snap import SnapshotCatalogue
from snappy.core.snap.storage.coordination import catalogue_access


@pytest.mark.parametrize(
    "marker",
    [
        ".pyliz_catalogue_id",
        ".pyliz_snapshot.lock",
        ".pyliz_catalogue.lock",
        ".pyliz_transactions",
        ".pyliz_client_id",
        ".pyliz_installed_copies.json",
        ".pyliz_retained_originals.json",
    ],
)
def test_old_root_is_rejected_before_lock_creation(tmp_path, marker):
    previous = tmp_path / marker
    previous.write_bytes(b"untouched")
    with pytest.raises(ValueError, match="Unsupported Pyliz"):
        SnapshotCatalogue(tmp_path)
    with pytest.raises(ValueError, match="Unsupported Pyliz"):
        with catalogue_access(tmp_path):
            pytest.fail("incompatible catalogue opened")
    assert list(tmp_path.iterdir()) == [previous]
    assert previous.read_bytes() == b"untouched"


def test_new_catalogue_only_uses_snappy_locks(tmp_path):
    SnapshotCatalogue(tmp_path).get_all()
    assert {p.name for p in tmp_path.glob("*.lock")} == {
        ".snappy_snapshot.lock",
        ".snappy_catalogue.lock",
    }


@pytest.mark.parametrize("old_name", [".pyliz_backup_manifest.json", ".pyliz_ad_manifest.json"])
def test_previous_backup_cannot_be_restored_or_imported(tmp_path, old_name):
    from zipfile import ZipFile

    from snappy.core.snap import Snapshot, SnapshotSerializer

    catalogue = SnapshotCatalogue(tmp_path / "catalogue")
    metadata = tmp_path / "snapshot.json"
    SnapshotSerializer.to_json(Snapshot("example", "Sample", ""), metadata)
    archive = tmp_path / "old.zip"
    with ZipFile(archive, "w") as output:
        output.write(metadata, "snapshot.json")
        output.writestr(old_name, "{}")
    for action in (catalogue.restore_backup, catalogue.import_snapshot):
        with pytest.raises(ValueError, match="Unsupported Pyliz"):
            action(archive)
        assert not (catalogue.path_catalogue / "example").exists()
