from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest

from snappy.core.scripts import domain as d
from snappy.core.scripts.execution.dispatch import ActionDispatcher
from snappy.core.scripts.execution.preparation import PreparedExecution
from snappy.core.scripts.history.store import ExecutionHistory
from snappy.core.snap.operations import install

from .test_delayed_install_safety import setup_catalogue


@pytest.mark.parametrize("clear", [True, False])
def test_swap_after_unchanged(snapshot_workspace, clear, monkeypatch):
    c, s, p = setup_catalogue(snapshot_workspace)
    plan = c.get_installation_plan(s.id, clear_destination=clear)
    real = install.filter_unchanged_install_entries

    def after(entries):
        result = real(entries)
        assert not result
        p.rename(p.parent / "former")
        p.mkdir()
        (p / "data").write_text("unrelated")
        return result

    monkeypatch.setattr(install, "filter_unchanged_install_entries", after)
    try:
        c.install_with_result(s.id, clear_destination=clear, expected_plan=plan)
    except ValueError:
        pass
    assert c.installation_identity(s.id, s.directories[0].folder_id, p) is None


@pytest.mark.parametrize("clear", [True, False])
@pytest.mark.parametrize("swap", [True, False])
def test_two_folders_event(snapshot_workspace, monkeypatch, clear, swap):
    from snappy.core.scripts.events.capture import verify_event_snapshot
    from snappy.core.scripts.events.producers import produce_catalogue_event
    from snappy.core.scripts.events.request import catalogue_identity

    c, s, p = setup_catalogue(snapshot_workspace)
    fid = s.directories[0].folder_id

    from snappy.core.snap.operations.backup.service import SnapshotArchiveService

    q = p.parent / "second"
    q.mkdir()
    (q / "data").write_text("captured")
    c.update_snapshot_with_result(s.id, directory_paths=[p, q])
    (q / "data").write_text("newer")
    real = SnapshotArchiveService.create_backup_for_existing_associations

    def after(*a, **kw):
        archive = real(*a, **kw)
        if swap:
            p.rename(p.parent / "former")
            p.mkdir()
            (p / "data").write_text("v1-other")
        return archive

    monkeypatch.setattr(SnapshotArchiveService, "create_backup_for_existing_associations", after)
    events = []
    plan = c.get_installation_plan(s.id, clear_destination=clear)

    def publish():
        produce_catalogue_event(
            c,
            catalogue_identity(c),
            d.EventType.SNAPSHOT_INSTALLED,
            s.id,
            lambda: c.install_with_result(s.id, clear_destination=clear, expected_plan=plan),
            events.append,
            is_cancelled=lambda: False,
            associations_from_result=lambda _: plan.associations,
        )

    if swap:
        with pytest.raises(ValueError, match="destination changed"):
            publish()
        assert events == []
        assert (p / "data").read_text() == "v1-other"
        assert (q / "data").read_text() == "newer"
        assert c.installation_identity(s.id, fid, p) is None
        return

    publish()
    assert len(events) == 1
    target = d.FileTarget(
        d.FileLocation.SNAPSHOT_FOLDER,
        "data",
        d.AssociationSource.INSTALLATION,
        folder_id=fid,
    )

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
    finally:
        lease.close()
    assert (p / "data").read_text() == "v2"
