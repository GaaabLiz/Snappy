from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from snappy.domain import script_definitions as d
from snappy.model.script_management.execution_directory import select_working_directory
from snappy.model.script_management.execution_history import ExecutionHistory
from snappy.model.script_management.execution_maintenance import ExecutionMaintenance
from snappy.model.script_management.execution_snapshot import PreparedExecution


def test_maintenance_recovers_interrupted_run_and_preserves_its_data(qtbot, tmp_path):
    now = datetime.now(UTC) - timedelta(days=40)
    script = d.Script(
        "job",
        "Job",
        "Ada",
        now,
        now,
        (d.ManualTrigger("play", "Play"), d.RunCommand("node", "Command", command_id="cmd")),
    )
    execution = d.Execution(uuid4().hex, script, "play", now)
    root = tmp_path / "execution"
    root.mkdir()
    directory = select_working_directory(PreparedExecution(execution, (), ()), root)
    execution = replace(execution, working_directory=str(directory.path))
    history = ExecutionHistory(tmp_path / "history.sqlite")
    lease = history.begin(execution, managed_directory=True)
    lease.close()
    maintenance = ExecutionMaintenance(history, root)
    results = []
    log_reports = []
    maintenance.logs_expired.connect(log_reports.append)
    maintenance.completed.connect(lambda unresolved, report: results.append((unresolved, report)))
    maintenance.start(recovery_safe=lambda run_id, path: False)
    qtbot.waitUntil(lambda: bool(results), timeout=5000)
    assert len(log_reports) == 1
    assert not log_reports[0].removed
    assert history.entries()[0].status == "interrupted"
    assert directory.path.exists()
    assert not results[0][1].removed


def test_maintenance_keeps_expired_directory_with_file_recovery(qtbot, tmp_path):
    from pylizlib.core.os.filesystem.text_replacement import replace_text_files

    from snappy.model.script_management.execution_publication import ExecutionPublications

    now = datetime.now(UTC) - timedelta(days=40)
    script = d.Script("job", "Job", "Ada", now, now, (d.ManualTrigger("play", "Play"),))
    execution = d.Execution(uuid4().hex, script, "play", now)
    root = tmp_path / "execution"
    root.mkdir()
    directory = select_working_directory(PreparedExecution(execution, (), ()), root)
    execution = replace(execution, working_directory=str(directory.path))
    history = ExecutionHistory(tmp_path / "history.sqlite")
    lease = history.begin(execution, managed_directory=True)
    publications = ExecutionPublications(history)
    path = directory.path / "file.txt"
    path.write_text("old")
    [change] = replace_text_files(
        [path],
        lambda _: "new",
        max_size=100,
        before_publish=lambda intent: publications.begin(execution.id, "node", intent),
    )
    publications.finish(execution.id, "node", "published")
    lease.finish(replace(execution, status=d.ExecutionStatus.SUCCEEDED, finished_at=now))
    maintenance = ExecutionMaintenance(history, root)
    reports = []
    maintenance.completed.connect(lambda unresolved, report: reports.append(report))
    maintenance.start(recovery_safe=lambda *_: True)
    qtbot.waitUntil(lambda: bool(reports), timeout=5000)
    assert (execution.id, "recovery_required") in reports[0].skipped
    assert change.recovery_path.read_text() == "old"
