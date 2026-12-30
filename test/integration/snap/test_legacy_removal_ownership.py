import pytest

from .test_delayed_install_safety import setup_catalogue


@pytest.mark.parametrize("legacy", [True, False])
def test_pre_upgrade_registry(snapshot_workspace, legacy):
    from dataclasses import replace

    from snappy.core.snap import SnapshotCatalogue, SnapshotSettings
    from snappy.core.snap.storage.install_registry import InstalledCopyRegistry

    c, s, p = setup_catalogue(snapshot_workspace)
    c = SnapshotCatalogue(
        c.path_catalogue,
        SnapshotSettings(
            client_state_directory=snapshot_workspace / "profile",
            backup_path=snapshot_workspace / "backups",
        ),
    )
    c.set_client_paths(s.id, {s.directories[0].folder_id: p})
    c.install(s)
    reg = InstalledCopyRegistry.for_catalogue(c.path_catalogue, c.settings)
    if legacy:
        reg.set(s.id, [replace(r, root_identity=None) for r in reg.get(s.id)])
    p.rename(p.parent / "former")
    p.mkdir()
    (p / "data").write_text("unrelated")
    plan = c.get_removable_paths(s.id)
    if plan:
        c.remove_installed_copies_with_result(s.id, expected_paths=plan)
    assert (p / "data").exists()


def test_mixed_install_registry_only_removes_verified_root(snapshot_workspace):
    from dataclasses import replace

    from snappy.core.snap import SnapshotCatalogue, SnapshotSettings
    from snappy.core.snap.storage.install_registry import InstalledCopyRegistry

    catalogue, snapshot, first = setup_catalogue(snapshot_workspace)
    second = first.with_name("second")
    second.mkdir()
    (second / "data").write_text("second")
    catalogue = SnapshotCatalogue(
        catalogue.path_catalogue,
        SnapshotSettings(
            client_state_directory=snapshot_workspace / "profile",
            backup_path=snapshot_workspace / "backups",
        ),
    )
    catalogue.set_client_paths(snapshot.id, {snapshot.directories[0].folder_id: first})
    snapshot = catalogue.update_snapshot_with_result(
        snapshot.id,
        directory_paths=[first, second],
        folder_ids=(snapshot.directories[0].folder_id, None),
    ).snapshot
    catalogue.install(snapshot)
    registry = InstalledCopyRegistry.for_catalogue(catalogue.path_catalogue, catalogue.settings)
    registry.set(
        snapshot.id,
        [
            replace(record, root_identity=None) if record.path == first else record
            for record in registry.get(snapshot.id)
        ],
    )
    removable = catalogue.get_removable_paths(snapshot.id)
    assert removable == [second]
    catalogue.remove_installed_copies_with_result(snapshot.id, expected_paths=removable)
    assert (first / "data").read_text() == "v1"
    assert not second.exists()
