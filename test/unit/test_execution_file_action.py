from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest

from snappy.domain import script_definitions as d
from snappy.model.script_management.execution_file_action import (
    FileActionCancelled,
    FileActionHandler,
)
from snappy.model.script_management.execution_history import ExecutionHistory
from snappy.model.script_management.execution_publication import ExecutionPublications


def test_publish_file_action_records_recovery_copy(tmp_path):
    now = datetime.now(UTC)
    script = d.Script("job", "Job", "Ada", now, now, (d.ManualTrigger("play", "Play"),))
    execution = d.Execution(uuid4().hex, script, "play", now)
    history = ExecutionHistory(tmp_path / "history.sqlite")
    lease = history.begin(execution)
    publications = ExecutionPublications(history)
    path = tmp_path / "file.txt"
    path.write_text("old")
    action = d.ReplaceText(
        "node",
        "Text",
        target=d.FileTarget(d.FileLocation.WORKING_DIRECTORY, "file.txt"),
        find="old",
        replacement="new",
    )
    handler = FileActionHandler(publications, execution.id, tmp_path)
    try:
        result = handler(action, SimpleNamespace(is_cancelled=False))
        assert path.read_text() == "new"
        assert result.recovery_path.read_text() == "old"
        assert publications.records(execution.id)[0].state == "published"
        with pytest.raises(FileActionCancelled):
            handler(action, SimpleNamespace(is_cancelled=True))
        assert path.read_text() == "new"
    finally:
        lease.close()
