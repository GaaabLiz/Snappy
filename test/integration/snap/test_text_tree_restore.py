from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4
from zipfile import ZipFile

from snappy.core.scripts import domain as d
from snappy.core.scripts.actions.local_copy import run_local_replacement
from snappy.core.scripts.history.store import ExecutionHistory
from snappy.core.scripts.recovery.tree_versions import retained_tree_versions


def test_restore_then_backup(snapshot_workspace):
    from snappy.core.scripts.actions.files import FileActionHandler
    from snappy.core.scripts.actions.local_copy import run_local_backup
    from snappy.core.scripts.recovery.publication import ExecutionPublications

    w = snapshot_workspace
    source = w / "source"
    source.mkdir()
    (source / "file.txt").write_text("obsolete")
    dest = w / "archives"
    dest.mkdir()
    now = datetime.now(UTC)
    e = d.Execution(
        uuid4().hex,
        d.Script("job", "Job", "Ada", now, now, (d.ManualTrigger("play", "Play"),)),
        "play",
        now,
    )
    h = ExecutionHistory(w / "history.db")
    lease = h.begin(e)
    task = SimpleNamespace(is_cancelled=False)
    try:
        edit = d.ReplaceText(
            "edit",
            "Edit",
            target=d.FileTarget(d.FileLocation.WORKING_DIRECTORY, "file.txt"),
            find="obsolete",
            replacement="current",
        )
        FileActionHandler(ExecutionPublications(h), e.id, source)(edit, task)

        incoming = w / "fresh"
        incoming.mkdir()
        (incoming / "data").write_text("fresh")
        run_local_replacement(
            d.ReplaceLocalEntry(
                "copy",
                "Copy",
                source_directory=str(w),
                relative_path="fresh",
                destination=str(source),
            ),
            task,
            protected=(),
            locks=h.locks,
            publications=ExecutionPublications(h),
        )
        version = retained_tree_versions(h.locks)[0]
        assert any(
            f.read_bytes() == b"obsolete" for f in version.recovery_path.rglob("*") if f.is_file()
        )
        from snappy.core.scripts.actions.local_copy import restore_retained_tree_version

        restore_retained_tree_version(
            version.id, task, protected=(), locks=h.locks, publications=ExecutionPublications(h)
        )
        assert (source / "file.txt").read_text() == "current"
        backup = d.CreateBackup(
            "backup",
            "Backup",
            source=d.TargetSource.LOCAL_FOLDER,
            local_folder=str(source),
            backup_directory=str(dest),
            include_previous_versions=False,
        )
        archive = run_local_backup(
            backup,
            task,
            protected=(),
            locks=h.locks,
            publications=ExecutionPublications(h),
        ).archive
        with ZipFile(archive) as z:
            assert not [n for n in z.namelist() if z.read(n) == b"obsolete"]
    finally:
        lease.close()


def test_history_after_replace(snapshot_workspace):
    from snappy.core.scripts.actions.files import FileActionHandler
    from snappy.core.scripts.recovery.publication import ExecutionPublications

    w = snapshot_workspace
    source = w / "source"
    source.mkdir()
    (source / "file.txt").write_text("obsolete")
    dest = w / "archives"
    dest.mkdir()
    now = datetime.now(UTC)
    e = d.Execution(
        uuid4().hex,
        d.Script("job", "Job", "Ada", now, now, (d.ManualTrigger("play", "Play"),)),
        "play",
        now,
    )
    h = ExecutionHistory(w / "history.db")
    lease = h.begin(e)
    task = SimpleNamespace(is_cancelled=False)
    try:
        edit = d.ReplaceText(
            "edit",
            "Edit",
            target=d.FileTarget(d.FileLocation.WORKING_DIRECTORY, "file.txt"),
            find="obsolete",
            replacement="current",
        )
        FileActionHandler(ExecutionPublications(h), e.id, source)(edit, task)

        incoming = w / "fresh"
        incoming.mkdir()
        (incoming / "data").write_text("fresh")
        run_local_replacement(
            d.ReplaceLocalEntry(
                "copy",
                "Copy",
                source_directory=str(w),
                relative_path="fresh",
                destination=str(source),
            ),
            task,
            protected=(),
            locks=h.locks,
            publications=ExecutionPublications(h),
        )
        version = retained_tree_versions(h.locks)[0]
        assert any(
            f.read_bytes() == b"obsolete" for f in version.recovery_path.rglob("*") if f.is_file()
        )
        record = ExecutionPublications(h).records(e.id)[0]
        assert record.recovery_path.is_file()
        assert record.recovery_path.read_text() == "obsolete"
    finally:
        lease.close()
