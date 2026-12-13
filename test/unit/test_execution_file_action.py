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


def test_stop_after_record_before_exchange_leaves_original(qtbot, tmp_path, monkeypatch):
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
    task = SimpleNamespace(is_cancelled=False)
    original_begin = publications.begin

    def begin(*args):
        original_begin(*args)
        task.is_cancelled = True

    monkeypatch.setattr(publications, "begin", begin)
    handler = FileActionHandler(publications, execution.id, tmp_path)
    try:
        with pytest.raises(FileActionCancelled):
            handler(action, task)
        assert path.read_text() == "old"
        assert publications.records(execution.id)[0].state == "not_published"
    finally:
        lease.close()


def test_stop_after_exchange_keeps_published_action_result(tmp_path, monkeypatch):
    from pylizlib.core.os.filesystem import text_replacement

    from snappy.model.script_management.execution_operation import (
        build_operation,
        summarize_operation,
    )
    from snappy.model.script_management.execution_snapshot import PreparedExecution

    now = datetime.now(UTC)
    action = d.ReplaceText(
        "node",
        "Text",
        target=d.FileTarget(d.FileLocation.WORKING_DIRECTORY, "file.txt"),
        find="old",
        replacement="new",
    )
    script = d.Script("job", "Job", "Ada", now, now, (d.ManualTrigger("play", "Play"), action))
    execution = d.Execution(uuid4().hex, script, "play", now)
    history = ExecutionHistory(tmp_path / "history.sqlite")
    lease = history.begin(execution)
    path = tmp_path / "file.txt"
    path.write_text("old")
    handler = FileActionHandler(ExecutionPublications(history), execution.id, tmp_path)
    prepared = PreparedExecution(execution, (), ())
    operation = build_operation(prepared, handler)
    exchange = text_replacement.exchange_file

    def stop_after_exchange(*args):
        exchange(*args)
        operation.stop()

    monkeypatch.setattr(text_replacement, "exchange_file", stop_after_exchange)
    try:
        operation.execute()
        result = summarize_operation(prepared, operation)
        assert result.status == d.ExecutionStatus.CANCELLED
        assert result.results[0].status == d.ActionStatus.COMPLETED
        assert path.read_text() == "new"
        assert operation.tasks[0].result.recovery_path.read_text() == "old"
    finally:
        lease.close()


def test_changed_confirmed_target_is_not_overwritten(tmp_path):
    from pylizlib.core.os.filesystem.text_replacement import plan_replacement

    now = datetime.now(UTC)
    script = d.Script("job", "Job", "Ada", now, now, (d.ManualTrigger("play", "Play"),))
    execution = d.Execution(uuid4().hex, script, "play", now)
    history = ExecutionHistory(tmp_path / "history.sqlite")
    lease = history.begin(execution)
    path = tmp_path / "file.txt"
    path.write_text("old")
    [confirmed] = plan_replacement([path])
    path.write_text("old changed externally")
    action = d.ReplaceText(
        "node",
        "Text",
        target=d.FileTarget(d.FileLocation.LOCAL, str(path)),
        find="old",
        replacement="new",
    )
    handler = FileActionHandler(
        ExecutionPublications(history),
        execution.id,
        tmp_path,
        confirmed_targets={"node": confirmed},
    )
    try:
        with pytest.raises(ValueError, match="changed"):
            handler(action, SimpleNamespace(is_cancelled=False))
        assert path.read_text() == "old changed externally"
    finally:
        lease.close()


@pytest.mark.parametrize("source", list(d.AssociationSource))
def test_association_scope_is_held_during_publication(tmp_path, source, monkeypatch):
    from contextlib import contextmanager

    from pylizlib.core.os.filesystem import text_replacement

    now = datetime.now(UTC)
    script = d.Script("job", "Job", "Ada", now, now, (d.ManualTrigger("play", "Play"),))
    execution = d.Execution(uuid4().hex, script, "play", now)
    history = ExecutionHistory(tmp_path / "history.sqlite")
    lease = history.begin(execution)
    path = tmp_path / "file.txt"
    path.write_text("old")
    target = d.FileTarget(
        d.FileLocation.SNAPSHOT_FOLDER,
        "file.txt",
        association_source=source,
        catalogue_id="cat" if source is d.AssociationSource.CONFIGURED_SNAPSHOT else "",
        snapshot_id="snap" if source is d.AssociationSource.CONFIGURED_SNAPSHOT else "",
        folder_id="folder",
    )
    action = d.ReplaceText("node", "Text", target=target, find="old", replacement="new")
    held = []

    @contextmanager
    def scope(received):
        assert received == target
        held.append(True)
        try:
            yield tmp_path
        finally:
            held.clear()

    exchange = text_replacement.exchange_file

    def checked_exchange(*args):
        assert held
        return exchange(*args)

    monkeypatch.setattr(text_replacement, "exchange_file", checked_exchange)
    handler = FileActionHandler(
        ExecutionPublications(history), execution.id, tmp_path, association_scope=scope
    )
    try:
        result = handler(action, SimpleNamespace(is_cancelled=False))
        assert result.changed and path.read_text() == "new"
        assert not held
    finally:
        lease.close()


def test_protected_file_is_not_modified(tmp_path):
    now = datetime.now(UTC)
    script = d.Script("job", "Job", "Ada", now, now, (d.ManualTrigger("play", "Play"),))
    execution = d.Execution(uuid4().hex, script, "play", now)
    history = ExecutionHistory(tmp_path / "history.sqlite")
    lease = history.begin(execution)
    protected = tmp_path / "protected"
    protected.mkdir()
    path = protected / "file.txt"
    path.write_text("old")
    action = d.ReplaceText(
        "node",
        "Text",
        target=d.FileTarget(d.FileLocation.LOCAL, str(path)),
        find="old",
        replacement="new",
    )
    handler = FileActionHandler(
        ExecutionPublications(history), execution.id, tmp_path, protected=(protected,)
    )
    try:
        with pytest.raises(ValueError, match="protected"):
            handler(action, SimpleNamespace(is_cancelled=False))
        assert path.read_text() == "old"
    finally:
        lease.close()
