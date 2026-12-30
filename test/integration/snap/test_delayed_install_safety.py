from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest

from snappy.core.scripts import domain as d
from snappy.core.scripts.execution.preparation import PreparedExecution
from snappy.core.scripts.history.store import ExecutionHistory
from snappy.core.snap import SnapshotCatalogue, SnapshotSettings
from snappy.core.snap.operations.backup.service import SnapshotArchiveService


def setup_catalogue(w):
    p = w / "live"
    p.mkdir()
    (p / "data").write_text("v1")
    c = SnapshotCatalogue(
        w / "catalogue",
        SnapshotSettings(
            backup_path=w / "backups", backup_pre_install=True, backup_pre_delete=True
        ),
    )
    s = c.create_snapshot(snap_id="sample", name="Sample", directory_paths=[p])
    return c, s, p


@pytest.mark.parametrize("scenario", ["unchanged", "renamed", "removed", "conflict"])
def test_delayed_install_event(snapshot_workspace, monkeypatch, scenario):
    from snappy.core.scripts.events.capture import verify_event_snapshot
    from snappy.core.scripts.events.producers import produce_catalogue_event
    from snappy.core.scripts.events.request import catalogue_identity

    c, s, p = setup_catalogue(snapshot_workspace)
    fid = s.directories[0].folder_id
    if scenario == "conflict":
        c = SnapshotCatalogue(
            c.path_catalogue,
            SnapshotSettings(
                client_state_directory=snapshot_workspace / "profile",
                backup_path=snapshot_workspace / "backups",
            ),
        )
        c.set_client_paths(s.id, {fid: p})
    events = []
    plan = c.get_installation_plan(s.id, clear_destination=True)
    produce_catalogue_event(
        c,
        catalogue_identity(c),
        d.EventType.SNAPSHOT_INSTALLED,
        s.id,
        lambda: c.install_with_result(s.id, expected_plan=plan),
        events.append,
        is_cancelled=lambda: False,
        associations_from_result=lambda _: plan.associations,
    )
    assert len(events) == 1 and events[0].associations[0].installation_id
    if scenario == "renamed":
        p.rename(p.parent / "former")
    if scenario == "removed":
        c.remove_associated_paths(s.id, expected_paths=c.get_associated_paths_for_removal(s.id))
    if scenario == "conflict":

        def fail(*a, **kw):
            p.mkdir()
            (p / "data").write_text("v1-other")
            raise OSError("simulated I/O failure")

        monkeypatch.setattr(SnapshotArchiveService, "create_backup_for_associations", fail)
        with pytest.raises(ValueError, match="Both versions"):
            c.remove_installed_copies_with_result(s.id, expected_paths=c.get_removable_paths(s.id))
    if scenario in ("renamed", "removed"):
        p.mkdir()
        (p / "data").write_text("v1-other")
    target = d.FileTarget(
        d.FileLocation.SNAPSHOT_FOLDER,
        "data",
        d.AssociationSource.INSTALLATION,
        folder_id=fid,
    )

    from snappy.core.scripts.execution.dispatch import ActionDispatcher

    history = ExecutionHistory(snapshot_workspace / "history.db")
    now = datetime.now(UTC)
    edit = d.ReplaceText("edit", "Edit", target=target, find="v1", replacement="v2")
    script = d.Script(
        "job",
        "Job",
        "Ada",
        now,
        now,
        (
            d.AutomaticTrigger("auto", "Auto", event=d.EventType.SNAPSHOT_INSTALLED),
            edit,
        ),
    )
    e = d.Execution(uuid4().hex, script, "auto", now, context=events[0])
    lease = history.begin(e)
    dispatcher = SimpleNamespace(
        history=history,
        run_id=e.id,
        protected=lambda: (),
        resolve_catalogue=lambda _: c,
        prepared=PreparedExecution(e, (), ()),
        association_scope=None,
        directory=SimpleNamespace(path=snapshot_workspace),
        confirmed_targets={},
        verify_event_snapshot=verify_event_snapshot,
        observer=SimpleNamespace(catalogue_update=lambda *_: None),
    )
    try:
        ActionDispatcher._edit_file(dispatcher, edit, SimpleNamespace(is_cancelled=False))
    except ValueError:
        if scenario == "unchanged":
            raise
    finally:
        lease.close()
    assert (p / "data").read_text() == ("v2" if scenario == "unchanged" else "v1-other")


def test_remote_conflict_retry(snapshot_workspace, monkeypatch):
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
    plan = c.get_removable_paths(s.id)

    def fail(*a, **kw):
        p.mkdir()
        (p / "new").write_text("unrelated")
        raise OSError("simulated I/O failure")

    monkeypatch.setattr(SnapshotArchiveService, "create_backup_for_associations", fail)
    with pytest.raises(Exception):
        c.remove_installed_copies_with_result(s.id, expected_paths=plan)
    reopened = SnapshotCatalogue(c.path_catalogue, c.settings)
    assert any(
        (r.retained_path / "data").read_text() == "v1" for r in reopened.list_retained_originals()
    )
    assert p not in (reopened.get_removable_paths(s.id) or [])
