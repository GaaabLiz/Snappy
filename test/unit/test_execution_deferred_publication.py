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
