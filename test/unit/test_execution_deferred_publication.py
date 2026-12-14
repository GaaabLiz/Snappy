from datetime import UTC, datetime
from uuid import uuid4

from pylizlib.core.os.filesystem.text_replacement import replace_text_files

from snappy.domain import script_definitions as d
from snappy.model.script_management.execution_deferred_publication import DeferredPublication
from snappy.model.script_management.execution_history import ExecutionHistory
from snappy.model.script_management.execution_publication import ExecutionPublications


def test_deferred_publication_records_then_imports_after_exchange(tmp_path):
    now = datetime.now(UTC)
    script = d.Script("job", "Job", "Ada", now, now, (d.ManualTrigger("play", "Play"),))
    execution = d.Execution(uuid4().hex, script, "play", now)
    history = ExecutionHistory(tmp_path / "history.sqlite")
    lease = history.begin(execution)
    publications = ExecutionPublications(history)
    deferred = DeferredPublication(history, execution.id, "node")
    path = tmp_path / "file.txt"
    path.write_text("old")

    def before(intent):
        deferred.begin(execution.id, "node", intent)
        assert publications.records(execution.id) == ()

    try:
        [change] = replace_text_files([path], lambda _: "new", max_size=100, before_publish=before)
        deferred.finish(execution.id, "node", "published")
        assert publications.records(execution.id) == ()
        deferred.flush()
        record = publications.records(execution.id)[0]
        assert record.state == "published"
        assert record.recovery_path == change.recovery_path
        assert record.recovery_path.read_text() == "old"
        assert not deferred.path.exists()
        deferred.flush()
    finally:
        lease.close()


def test_maintenance_imports_unfinished_intent_after_process_exit(tmp_path):
    from snappy.model.script_management.execution_deferred_publication import (
        recover_deferred_publications,
    )

    now = datetime.now(UTC)
    script = d.Script("job", "Job", "Ada", now, now, (d.ManualTrigger("play", "Play"),))
    execution = d.Execution(uuid4().hex, script, "play", now)
    history = ExecutionHistory(tmp_path / "history.sqlite")
    lease = history.begin(execution)
    publications = ExecutionPublications(history)
    deferred = DeferredPublication(history, execution.id, "node")
    path = tmp_path / "file.txt"
    path.write_text("old")
    replace_text_files(
        [path],
        lambda _: "new",
        max_size=100,
        before_publish=lambda intent: deferred.begin(execution.id, "node", intent),
    )
    assert publications.has_unresolved(execution.id)
    assert recover_deferred_publications(history) == ()
    assert deferred.path.exists()  # The active run still owns its lock.
    lease.close()
    assert history.recover_interrupted() == ()
    assert recover_deferred_publications(history) == ()
    assert publications.records(execution.id)[0].state == "published"
    assert publications.has_unresolved(execution.id)
    assert not deferred.path.exists()


def test_forced_exit_during_associated_exchange_retains_recovery():
    import os
    import subprocess
    import sys
    import textwrap
    from pathlib import Path
    from tempfile import TemporaryDirectory

    from snappy.model.script_management.execution_deferred_publication import (
        recover_deferred_publications,
    )

    program = textwrap.dedent("""
        import os, sys
        from datetime import UTC, datetime
        from pathlib import Path
        from uuid import uuid4
        from PySide6.QtWidgets import QApplication
        from pylizlib.core.os.snap import SnapshotCatalogue
        from pylizlib.core.os.filesystem import text_replacement
        from snappy.domain import script_definitions as d
        from snappy.model.script_management.execution_history import ExecutionHistory
        from snappy.model.script_management.execution_service import ExecutionService
        from snappy.model.script_management.execution_snapshot import PreparedExecution

        app = QApplication([])
        root = Path(sys.argv[1])
        folder = root / "source"
        folder.mkdir()
        (folder / "file.txt").write_text("old")
        catalogue = SnapshotCatalogue(root / "catalogue")
        snapshot = catalogue.create_snapshot(
            snap_id="snap", name="Original", directory_paths=[folder]
        )
        target = d.FileTarget(d.FileLocation.SNAPSHOT_FOLDER, "file.txt", catalogue_id="cat",
                              snapshot_id="snap", folder_id=snapshot.directories[0].folder_id)
        action = d.ReplaceText("node", "Edit", target=target, find="old", replacement="new")
        now = datetime.now(UTC)
        script = d.Script("job", "Job", "Ada", now, now, (d.ManualTrigger("play", "Play"), action))
        run = d.Execution(uuid4().hex, script, "play", now,
                          results=(d.ActionResult("node", "Edit", d.ActionStatus.WAITING),))
        history = ExecutionHistory(root / "history.sqlite")
        execution = root / "execution"
        execution.mkdir()
        service = ExecutionService(history, execution, resolve_catalogue=lambda _: catalogue)
        exchange = text_replacement.exchange_file
        def exit_after_exchange(*args):
            exchange(*args)
            os._exit(73)
        text_replacement.exchange_file = exit_after_exchange
        service.start(PreparedExecution(run, (), ()))
        app.exec()
    """)
    project = Path(__file__).resolve().parents[2]
    with TemporaryDirectory(prefix=".script-crash-test-", dir=project) as temp:
        root = Path(temp)
        result = subprocess.run(
            [sys.executable, "-c", program, str(root)],
            timeout=15,
            env=dict(os.environ, QT_QPA_PLATFORM="offscreen"),
        )
        assert result.returncode == 73
        history = ExecutionHistory(root / "history.sqlite")
        assert history.recover_interrupted() == ()
        assert recover_deferred_publications(history) == ()
        run = history.entries()[0]
        records = ExecutionPublications(history).records(run.id)
        assert run.status == "interrupted"
        assert records[0].state == "published"
        assert records[0].recovery_path.read_text() == "old"
        assert (root / "source" / "file.txt").read_text() == "new"
