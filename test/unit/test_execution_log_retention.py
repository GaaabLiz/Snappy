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
    logs.root.mkdir()
    completed = d.Execution(uuid4().hex, SCRIPT, "play", NOW)
    active = replace(completed, id=uuid4().hex)
    with logs.capture() as capture:
        with capture.open_command(0) as write:
            write("stdout", b"old output")
        identifier = capture.identifier
        lease = history.begin(completed, log_identifier=identifier)
        lease.finish(
            replace(
                completed,
                status=d.ExecutionStatus.SUCCEEDED,
                finished_at=NOW,
                results=(
                    d.ActionResult(
                        "node", "Command", d.ActionStatus.COMPLETED, output="preview output"
                    ),
                ),
            )
        )
    with logs.capture() as active_capture:
        active_lease = history.begin(active, log_identifier=active_capture.identifier)
        try:
            report = expire_execution_logs(
                history, logs.root, retention_days=30, now=NOW + timedelta(days=31)
            )
            assert report.removed == (completed.id,)
            assert report.previews_cleared == (completed.id,)
            assert not logs.paths(identifier)["stdout"].exists()
            assert logs.paths(active_capture.identifier)["stdout"].exists()
            records = {entry.id: entry for entry in history.entries()}
            assert records[completed.id].log_identifier is None
            assert "preview output" not in records[completed.id].results
            assert records[active.id].log_identifier == active_capture.identifier
        finally:
            active_lease.close()


def test_expiration_clears_legacy_preview_without_log_identifier(tmp_path):
    history = ExecutionHistory(tmp_path / "history.sqlite")
    logs = RunLogStore(tmp_path / "logs")
    logs.root.mkdir()
    execution = d.Execution(uuid4().hex, SCRIPT, "play", NOW)
    lease = history.begin(execution)
    lease.finish(
        replace(
            execution,
            status=d.ExecutionStatus.SUCCEEDED,
            finished_at=NOW,
            results=(
                d.ActionResult("node", "Command", d.ActionStatus.COMPLETED, output="preview"),
            ),
        )
    )

    report = expire_execution_logs(
        history, logs.root, retention_days=30, now=NOW + timedelta(days=31)
    )

    assert report.removed == ()
    assert report.previews_cleared == (execution.id,)
    assert '"output"' not in history.entry(execution.id).results
    assert history.maintenance_entries()[0].preview_expired == 1
    assert not tuple(
        history.iter_maintenance_entries(
            finished_before=NOW + timedelta(days=31), log_or_preview_pending=True
        )
    )


def test_pruning_dismissed_history_removes_its_owned_logs(tmp_path):
    history = ExecutionHistory(tmp_path / "history.sqlite")
    logs = RunLogStore(tmp_path / "logs")
    execution = d.Execution(uuid4().hex, SCRIPT, "play", NOW)
    with logs.capture() as capture:
        with capture.open_command(0) as write:
            write("stdout", b"old output")
        lease = history.begin(execution, log_identifier=capture.identifier)
        lease.finish(
            replace(
                execution,
                status=d.ExecutionStatus.SUCCEEDED,
                finished_at=NOW,
            )
        )
    assert history.dismiss_finished(execution.id)

    removed = history.prune_dismissed_finished(
        retention_days=30,
        logs_root=logs.root,
        recovery_safe=lambda *_: True,
        now=NOW + timedelta(days=31),
    )

    assert removed == (execution.id,)
    assert not logs.paths(capture.identifier)["stdout"].exists()
    assert history.entries(include_dismissed=True) == ()
