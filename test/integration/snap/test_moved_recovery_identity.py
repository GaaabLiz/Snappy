from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest

from snappy.core.scripts import domain as d
from snappy.core.scripts.execution.directory import select_working_directory
from snappy.core.scripts.execution.preparation import PreparedExecution
from snappy.core.scripts.history.store import ExecutionHistory
from snappy.core.scripts.recovery.maintenance import run_maintenance


@pytest.mark.parametrize("rename", [False, True])
def test_recovery_dir_rename(snapshot_workspace, rename):
    from snappy.core.scripts.actions.files import FileActionHandler
    from snappy.core.scripts.recovery.publication import ExecutionPublications

    w = snapshot_workspace
    root = w / "execution"
    root.mkdir()
    h = ExecutionHistory(w / "history.db")
    now = datetime.now(UTC) - timedelta(days=45)
    edit = d.ReplaceText(
        "edit",
        "Edit",
        target=d.FileTarget(d.FileLocation.WORKING_DIRECTORY, "nested/file.txt"),
        find="obsolete",
        replacement="current",
    )
    script = d.Script("job", "Job", "Ada", now, now, (d.ManualTrigger("play", "Play"), edit))
    e = d.Execution(uuid4().hex, script, "play", now)
    work = select_working_directory(PreparedExecution(e, (), ()), root).path
    e = replace(e, working_directory=str(work))
    lease = h.begin(e, managed_directory=True)
    (work / "nested").mkdir()
    (work / "nested" / "file.txt").write_text("obsolete")
    pub = ExecutionPublications(h)
    result = FileActionHandler(pub, e.id, work)(edit, SimpleNamespace(is_cancelled=False))
    lease.finish(replace(e, status=d.ExecutionStatus.SUCCEEDED, finished_at=now))
    pub.acknowledge(e.id, "edit")
    if rename:
        result.recovery_path.parent.rename(work / "nested" / "renamed-originals")
    assert any(f.read_text() == "obsolete" for f in work.rglob("file.txt"))
    run_maintenance(h, root, recovery_safe=lambda *_: True)
    assert any(f.read_text() == "obsolete" for f in work.rglob("file.txt"))
