from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4
from zipfile import ZipFile

import pytest

from snappy.core.scripts import domain as d
from snappy.core.scripts.actions.files import FileActionHandler
from snappy.core.scripts.actions.local_copy import run_local_replacement
from snappy.core.scripts.execution.dispatch import ActionDispatcher
from snappy.core.scripts.history.store import ExecutionHistory
from snappy.core.scripts.recovery.publication import ExecutionPublications


@pytest.mark.parametrize("op", ["zip", "copy"])
def test_ambiguous_recovery_failure(snapshot_workspace, op):
    w = snapshot_workspace
    source = w / "source"
    source.mkdir()
    (source / "file.txt").write_text("old")
    h = ExecutionHistory(w / "history.db")
    now = datetime.now(UTC)
    edit = d.ReplaceText(
        "edit",
        "Edit",
        target=d.FileTarget(d.FileLocation.WORKING_DIRECTORY, "file.txt"),
        find="old",
        replacement="edited",
    )
    e = d.Execution(
        uuid4().hex,
        d.Script("job", "Job", "Ada", now, now, (d.ManualTrigger("play", "Play"), edit)),
        "play",
        now,
    )
    lease = h.begin(e)
    task = SimpleNamespace(is_cancelled=False)
    pub = ExecutionPublications(h)
    try:
        result = FileActionHandler(pub, e.id, source)(edit, task)
        result.recovery_path.parent.rename(source / "renamed")
        fresh = w / "fresh"
        fresh.mkdir()
        (fresh / "file.txt").write_text("new")
        try:
            if op == "copy":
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
                    publications=pub,
                )
            else:
                with ZipFile(w / "new.zip", "w") as archive:
                    archive.writestr("source/file.txt", "new")
                dispatcher = SimpleNamespace(
                    history=h, protected=lambda: (), directory=SimpleNamespace(path=w)
                )
                ActionDispatcher._archive(
                    dispatcher,
                    d.ExtractZip("zip", "Extract", archive="new.zip", replace_contents=True),
                    task,
                )
        except ValueError as err:
            assert (source / "file.txt").read_text() == "edited", str(err)
        else:
            pytest.fail("Ambiguous recovery must be rejected before publication")
    finally:
        lease.close()


def test_sqlite_failure_after_publication_keeps_success_and_recovery_path(snapshot_workspace):
    from sqlite3 import OperationalError

    root = snapshot_workspace
    source = root / "incoming"
    source.mkdir()
    (source / "data").write_text("new")
    destination = root / "destination"
    destination.mkdir()
    (destination / "data").write_text("old")
    history = ExecutionHistory(root / "history.sqlite")

    def reconcile(path, *, reconcile=False):
        if reconcile and path.name == "previous":
            raise OperationalError("simulated SQLite failure")
        return ()

    result = run_local_replacement(
        d.ReplaceLocalEntry(
            "copy",
            "Copy",
            source_directory=str(root),
            relative_path=source.name,
            destination=str(destination),
        ),
        SimpleNamespace(is_cancelled=False),
        protected=(),
        locks=history.locks,
        publications=SimpleNamespace(retained_source_entries=reconcile),
    )
    assert (destination / "data").read_text() == "new"
    assert (result.recovery_path / "data").read_text() == "old"
    assert "simulated SQLite failure" in result.recovery_warning
