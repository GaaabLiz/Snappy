from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from pylizlib.core.log.run_logs import RunLogStore

from snappy.domain import script_definitions as d
from snappy.model.script_management.execution_history import ExecutionHistory
from snappy.model.script_management.execution_log_retention import expire_execution_logs

NOW = datetime(2026, 1, 1, tzinfo=UTC)
SCRIPT = d.Script(
    "job",
    "Job",
    "Ada",
    NOW,
    NOW,
    (d.ManualTrigger("play", "Play"), d.RunCommand("node", "Command", command_id="cmd")),
)


def test_expire_logs_preserves_history_and_active_runs(tmp_path):
    history = ExecutionHistory(tmp_path / "history.sqlite")
    logs = RunLogStore(tmp_path / "logs")
    completed = d.Execution(uuid4().hex, SCRIPT, "play", NOW)
    active = replace(completed, id=uuid4().hex)
    with logs.capture() as capture:
        with capture.open_command(0) as write:
            write("stdout", b"old output")
        identifier = capture.identifier
        lease = history.begin(completed, log_identifier=identifier)
        lease.finish(replace(completed, status=d.ExecutionStatus.SUCCEEDED, finished_at=NOW))
    with logs.capture() as active_capture:
        active_lease = history.begin(active, log_identifier=active_capture.identifier)
        try:
            report = expire_execution_logs(
                history, logs.root, retention_days=30, now=NOW + timedelta(days=31)
            )
            assert report.removed == (completed.id,)
            assert not logs.paths(identifier)["stdout"].exists()
            assert logs.paths(active_capture.identifier)["stdout"].exists()
            records = {entry.id: entry for entry in history.entries()}
            assert records[completed.id].log_identifier is None
            assert records[active.id].log_identifier == active_capture.identifier
        finally:
            active_lease.close()
