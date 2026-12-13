from datetime import UTC, datetime
from uuid import uuid4

from pylizlib.core.os.filesystem.text_replacement import replace_text_files

from snappy.domain import script_definitions as d
from snappy.model.script_management.execution_history import ExecutionHistory
from snappy.model.script_management.execution_publication import ExecutionPublications


def test_pending_publication_is_identified_from_retained_file(tmp_path):
    now = datetime.now(UTC)
    script = d.Script("job", "Job", "Ada", now, now, (d.ManualTrigger("play", "Play"),))
    execution = d.Execution(uuid4().hex, script, "play", now)
    history = ExecutionHistory(tmp_path / "history.sqlite")
    lease = history.begin(execution)
    journal = ExecutionPublications(history)
    path = tmp_path / "file.txt"
    path.write_text("old")
    observed = []

    def before(intent):
        journal.begin(execution.id, "node", intent)
        observed.append(journal.records(execution.id)[0].state)

    try:
        changes = replace_text_files([path], lambda _: "new", max_size=100, before_publish=before)
        assert observed == ["not_published"]
        record = journal.records(execution.id)[0]
        assert record.state == "published"
        assert record.recovery_path == changes[0].recovery_path
        assert record.recovery_path.read_text() == "old"
        journal.finish(execution.id, "node", "published")
        assert journal.records(execution.id)[0].state == "published"
    finally:
        lease.close()
