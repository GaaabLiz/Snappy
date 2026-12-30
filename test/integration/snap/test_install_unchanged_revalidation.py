import pytest

from .test_delayed_install_safety import setup_catalogue


@pytest.mark.parametrize("clear", [True, False])
def test_changed_during_backup(snapshot_workspace, monkeypatch, clear):
    from snappy.core.snap.operations.backup.service import SnapshotArchiveService

    c, s, p = setup_catalogue(snapshot_workspace)
    q = p.parent / "second"
    q.mkdir()
    (q / "data").write_text("captured")
    c.update_snapshot_with_result(s.id, directory_paths=[p, q])
    (q / "data").write_text("newer")
    real = SnapshotArchiveService.create_backup_for_existing_associations

    def after(*a, **kw):
        archive = real(*a, **kw)
        (p / "data").write_text("written-during-backup")
        return archive

    monkeypatch.setattr(SnapshotArchiveService, "create_backup_for_existing_associations", after)
    plan = c.get_installation_plan(s.id, clear_destination=clear)
    with pytest.raises(ValueError, match="modified during installation"):
        c.install_with_result(s.id, clear_destination=clear, expected_plan=plan)
    assert (p / "data").read_text() == "written-during-backup"
    assert (q / "data").read_text() == "newer"
