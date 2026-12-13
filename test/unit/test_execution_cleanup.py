from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from snappy.domain import script_definitions as d
from snappy.model.script_management.execution_cleanup import clean_expired_directories
from snappy.model.script_management.execution_directory import select_working_directory
from snappy.model.script_management.execution_history import ExecutionHistory
from snappy.model.script_management.execution_snapshot import PreparedExecution

NOW = datetime(2026, 1, 1, tzinfo=UTC)
SCRIPT = d.Script(
    "job",
    "Job",
    "Ada",
    NOW,
    NOW,
    (d.ManualTrigger("play", "Play"), d.RunCommand("node", "Command", command_id="cmd")),
)


def test_removes_only_expired_managed_and_safe_directories(tmp_path):
    root = tmp_path / "execution"
    root.mkdir()
    history = ExecutionHistory(tmp_path / "history.sqlite")
    execution = d.Execution(uuid4().hex, SCRIPT, "play", NOW)
    prepared = PreparedExecution(execution, (), ())
    directory = select_working_directory(prepared, root)
    execution = replace(execution, working_directory=str(directory.path))
    lease = history.begin(execution, managed_directory=True)
    lease.finish(replace(execution, status=d.ExecutionStatus.SUCCEEDED, finished_at=NOW))
    denied = clean_expired_directories(
        history, root, now=NOW + timedelta(days=31), recovery_safe=lambda run_id, path: False
    )
    assert denied.skipped == ((execution.id, "recovery_required"),)
    assert directory.path.exists()
    allowed = clean_expired_directories(
        history, root, now=NOW + timedelta(days=31), recovery_safe=lambda run_id, path: True
    )
    assert allowed.removed == (execution.id,)
    assert not directory.path.exists()


def test_custom_and_active_directories_are_preserved(tmp_path):
    root = tmp_path / "execution"
    root.mkdir()
    custom = tmp_path / "custom"
    custom.mkdir()
    history = ExecutionHistory(tmp_path / "history.sqlite")
    execution = d.Execution(uuid4().hex, SCRIPT, "play", NOW, working_directory=str(custom))
    lease = history.begin(execution)
    lease.finish(replace(execution, status=d.ExecutionStatus.SUCCEEDED, finished_at=NOW))
    active = d.Execution(uuid4().hex, SCRIPT, "play", NOW)
    directory = select_working_directory(PreparedExecution(active, (), ()), root)
    active = replace(active, working_directory=str(directory.path))
    active_lease = history.begin(active, managed_directory=True)
    try:
        report = clean_expired_directories(
            history, root, now=NOW + timedelta(days=31), recovery_safe=lambda run_id, path: True
        )
        assert not report.removed
        assert custom.exists() and directory.path.exists()
    finally:
        active_lease.close()


def test_changed_marker_and_protected_paths_are_preserved(tmp_path):
    root = tmp_path / "execution"
    root.mkdir()
    history = ExecutionHistory(tmp_path / "history.sqlite")
    execution = d.Execution(uuid4().hex, SCRIPT, "play", NOW)
    directory = select_working_directory(PreparedExecution(execution, (), ()), root)
    execution = replace(execution, working_directory=str(directory.path))
    lease = history.begin(execution, managed_directory=True)
    lease.finish(replace(execution, status=d.ExecutionStatus.SUCCEEDED, finished_at=NOW))
    marker = directory.path / ".snappy-execution"
    marker.write_text("wrong")
    report = clean_expired_directories(
        history, root, now=NOW + timedelta(days=31), recovery_safe=lambda run_id, path: True
    )
    assert report.skipped == ((execution.id, "ValueError"),)
    assert directory.path.exists()
    marker.write_text(execution.id + "\n")
    report = clean_expired_directories(
        history,
        root,
        now=NOW + timedelta(days=31),
        protected=(directory.path / "recovery",),
        recovery_safe=lambda run_id, path: True,
    )
    assert report.skipped == ((execution.id, "ValueError"),)
    assert directory.path.exists()


def test_new_recovery_requirement_blocks_cleanup_after_lock(tmp_path):
    root = tmp_path / "execution"
    root.mkdir()
    history = ExecutionHistory(tmp_path / "history.sqlite")
    execution = d.Execution(uuid4().hex, SCRIPT, "play", NOW)
    directory = select_working_directory(PreparedExecution(execution, (), ()), root)
    execution = replace(execution, working_directory=str(directory.path))
    lease = history.begin(execution, managed_directory=True)
    lease.finish(replace(execution, status=d.ExecutionStatus.SUCCEEDED, finished_at=NOW))
    calls = []

    def recovery_safe(run_id, path):
        calls.append(run_id)
        return len(calls) == 1

    report = clean_expired_directories(
        history, root, now=NOW + timedelta(days=31), recovery_safe=recovery_safe
    )
    assert report.skipped == ((execution.id, "recovery_required"),)
    assert directory.path.exists()
