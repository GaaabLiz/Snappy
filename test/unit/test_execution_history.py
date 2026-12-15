from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

from snappy.domain import script_definitions as d
from snappy.model.script_management.execution_history import ExecutionHistory

NOW = datetime(2026, 1, 1, tzinfo=UTC)
SCRIPT = d.Script(
    "job",
    "Job",
    "Ada",
    NOW,
    NOW,
    (d.ManualTrigger("play", "Play"), d.RunCommand("node", "Command", command_id="cmd")),
)


def run():
    return d.Execution(
        uuid4().hex,
        SCRIPT,
        "play",
        NOW,
        results=(d.ActionResult("node", "Command", d.ActionStatus.WAITING),),
    )


def test_active_run_is_not_mistaken_for_crashed(tmp_path):
    history = ExecutionHistory(tmp_path / "history.sqlite")
    execution = run()
    lease = history.begin(execution)
    other = ExecutionHistory(tmp_path / "history.sqlite")
    assert other.recover_interrupted() == ()
    assert other.entries()[0].status == "running"
    lease.update_action(d.ActionResult("node", "Command", d.ActionStatus.COMPLETED, output="done"))
    lease.finish(
        replace(
            execution,
            status=d.ExecutionStatus.SUCCEEDED,
            results=(d.ActionResult("node", "Command", d.ActionStatus.COMPLETED, output="done"),),
        )
    )
    assert other.entries()[0].status == "succeeded"
    assert "done" in other.entries()[0].results


def test_unfinished_record_is_interrupted_without_replay(tmp_path):
    history = ExecutionHistory(tmp_path / "history.sqlite")
    execution = run()
    lease = history.begin(execution)
    lease.update_action(d.ActionResult("node", "Command", d.ActionStatus.RUNNING))
    lease.close()
    assert history.recover_interrupted() == ()
    assert history.entries()[0].status == "interrupted"
    assert '"running"' in history.entries()[0].results
    assert history.recover_interrupted() == ()


def test_process_crash_releases_run_lock(tmp_path):
    import os
    import subprocess
    import sys

    run_id = uuid4().hex
    child = r"""
import os, sys
from datetime import datetime, timezone
from pathlib import Path
from snappy.domain import script_definitions as d
from snappy.model.script_management.execution_history import ExecutionHistory
now = datetime.now(timezone.utc)
script = d.Script("job", "Job", "Ada", now, now,
                  (d.ManualTrigger("play", "Play"),
                   d.RunCommand("node", "Command", command_id="cmd")))
execution = d.Execution(sys.argv[2], script, "play", now,
                        results=(d.ActionResult("node", "Command", d.ActionStatus.RUNNING),))
history = ExecutionHistory(Path(sys.argv[1]))
lease = history.begin(execution)
os._exit(73)
"""
    result = subprocess.run(
        [sys.executable, "-c", child, str(tmp_path / "history.sqlite"), run_id],
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True,
        timeout=15,
    )
    assert result.returncode == 73, result.stderr.decode(errors="replace")
    history = ExecutionHistory(tmp_path / "history.sqlite")
    assert history.recover_interrupted() == ()
    assert history.entries()[0].status == "interrupted"
    assert '"running"' in history.entries()[0].results


def test_existing_history_defaults_to_unmanaged_directory(tmp_path):
    import sqlite3

    path = tmp_path / "history.sqlite"
    with sqlite3.connect(path) as connection:
        connection.execute(
            "CREATE TABLE script_runs (id TEXT PRIMARY KEY, script BLOB NOT NULL, "
            "trigger_id TEXT NOT NULL, started_at TEXT NOT NULL, finished_at TEXT, "
            "status TEXT NOT NULL, working_directory TEXT NOT NULL, "
            "context TEXT, results TEXT NOT NULL)"
        )
        connection.execute(
            "INSERT INTO script_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "old",
                b"{}",
                "play",
                NOW.isoformat(),
                NOW.isoformat(),
                "succeeded",
                "/custom",
                None,
                "[]",
            ),
        )
    history = ExecutionHistory(path)
    assert history.entries()[0].managed_directory == 0


def test_dismissal_requires_finished_run_and_keeps_maintenance_record(tmp_path):
    from dataclasses import replace

    from snappy.domain import script_definitions as d

    history = ExecutionHistory(tmp_path / "history.sqlite")
    assert not history.dismiss_finished(uuid4().hex)
    execution = run()
    lease = history.begin(execution)
    assert not history.dismiss_finished(execution.id)
    lease.finish(replace(execution, status=d.ExecutionStatus.SUCCEEDED))
    assert history.dismiss_finished(execution.id)
    assert not history.dismiss_finished(execution.id)
    assert history.entries() == ()
    assert history.entries(include_dismissed=True)[0].id == execution.id
