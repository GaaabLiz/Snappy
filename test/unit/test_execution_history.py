from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from snappy.core.scripts import domain as d
from snappy.core.scripts.history.store import ExecutionHistory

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
from snappy.core.scripts import domain as d
from snappy.core.scripts.history.store import ExecutionHistory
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

    from snappy.core.scripts import domain as d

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


def test_history_page_reads_summaries_and_loads_only_requested_page(tmp_path, monkeypatch):
    from snappy.core.scripts.history import store as execution_history
    from snappy.core.scripts.recovery.publication import ExecutionPublications

    history = ExecutionHistory(tmp_path / "history.sqlite")
    ExecutionPublications(history)
    executions = []
    for index in range(5):
        execution = replace(run(), id=f"{index:032x}", started_at=NOW.replace(day=index + 1))
        lease = history.begin(execution)
        lease.finish(replace(execution, status=d.ExecutionStatus.SUCCEEDED))
        executions.append(execution)

    decoded = []
    deserialize = execution_history.deserialize_resource
    monkeypatch.setattr(
        execution_history,
        "deserialize_resource",
        lambda value: (decoded.append(value), deserialize(value))[1],
    )
    first_page, total = history.entries_page(limit=2, offset=0, include_recovery=True)
    repeated_page, _ = history.entries_page(limit=2, offset=0, include_recovery=True)
    second_page, second_total = history.entries_page(limit=2, offset=2, include_recovery=True)

    assert total == second_total == 5
    assert [item.id for item in first_page] == [executions[4].id, executions[3].id]
    assert [item.id for item in second_page] == [executions[2].id, executions[1].id]
    assert first_page[0].script_name == "Job"
    assert first_page[0].trigger_name == "Play"
    assert first_page[0].script == SCRIPT
    assert repeated_page[0].script is SCRIPT
    assert decoded == []
    assert history.entry(first_page[0].id).results != "[]"
    assert history.entry_offset(executions[0].id, include_recovery=True) == 4
    assert history.entry_offset("missing", include_recovery=True) is None


def test_legacy_history_summary_is_backfilled_once(tmp_path, monkeypatch):
    from snappy.core.scripts.history import store as execution_history
    from snappy.core.scripts.recovery.publication import ExecutionPublications

    history = ExecutionHistory(tmp_path / "history.sqlite")
    ExecutionPublications(history)
    execution = run()
    lease = history.begin(execution)
    lease.finish(replace(execution, status=d.ExecutionStatus.SUCCEEDED))
    with history._connect() as connection:
        connection.execute(
            "UPDATE script_runs SET summary_script_id = NULL, summary_script_name = NULL, "
            "summary_trigger_name = NULL WHERE id = ?",
            (execution.id,),
        )
    history._summary_cache.clear()

    decoded = []
    deserialize = execution_history.deserialize_resource
    monkeypatch.setattr(
        execution_history,
        "deserialize_resource",
        lambda value: (decoded.append(value), deserialize(value))[1],
    )
    first_page, _ = history.entries_page(include_recovery=True)
    second_page, _ = history.entries_page(include_recovery=True)

    assert first_page[0].script_name == second_page[0].script_name == "Job"
    assert first_page[0].trigger_name == "Play"
    assert first_page[0].script == SCRIPT
    assert len(decoded) == 1


def test_history_page_filters_by_script_and_status(tmp_path):
    from snappy.core.scripts.recovery.publication import ExecutionPublications

    history = ExecutionHistory(tmp_path / "history.sqlite")
    ExecutionPublications(history)
    execution = run()
    lease = history.begin(execution)
    lease.finish(replace(execution, status=d.ExecutionStatus.FAILED))
    accented = replace(run(), script=replace(SCRIPT, name="Équipe"))
    accented_lease = history.begin(accented)
    accented_lease.finish(replace(accented, status=d.ExecutionStatus.FAILED))

    page, total = history.entries_page(search="Job", status="failed", include_recovery=True)
    accented_page, accented_total = history.entries_page(
        search="éQUIPE", status="failed", include_recovery=True
    )
    empty, empty_total = history.entries_page(search="other", include_recovery=True)
    active = run()
    active_lease = history.begin(active)
    phase_page, phase_total = history.entries_page(
        status="preparing", phase_ids=(active.id,), include_recovery=True
    )
    running = run()
    running_lease = history.begin(running)
    running_page, running_total = history.entries_page(
        status="running", excluded_phase_ids=(active.id,), include_recovery=True
    )
    active_lease.close()
    running_lease.close()

    assert total == 2 and {item.id for item in page} == {execution.id, accented.id}
    assert accented_total == 1 and [item.id for item in accented_page] == [accented.id]
    assert empty == () and empty_total == 0
    assert phase_total == 1 and [item.id for item in phase_page] == [active.id]
    assert running_total == 1 and [item.id for item in running_page] == [running.id]


def test_dismissed_history_is_pruned_after_retention_when_recovery_is_closed(tmp_path):
    from snappy.core.scripts.recovery.publication import ExecutionPublications

    history = ExecutionHistory(tmp_path / "history.sqlite")
    publications = ExecutionPublications(history)
    execution = run()
    lease = history.begin(execution)
    lease.finish(
        replace(
            execution,
            status=d.ExecutionStatus.SUCCEEDED,
            finished_at=NOW,
        )
    )
    assert history.dismiss_finished(execution.id)
    with history._connect() as connection:
        connection.execute(
            "INSERT INTO script_publications VALUES (?, ?, ?, 'uncertain')",
            (execution.id, "node", "{}"),
        )

    assert (
        history.prune_dismissed_finished(
            retention_days=30,
            logs_root=tmp_path / "logs",
            recovery_safe=lambda *_: True,
            now=NOW + timedelta(days=31),
        )
        == ()
    )
    assert publications.has_unresolved(execution.id)

    with history._connect() as connection:
        connection.execute(
            "UPDATE script_publications SET state = 'resolved' WHERE run_id = ?",
            (execution.id,),
        )
    assert history.prune_dismissed_finished(
        retention_days=30,
        logs_root=tmp_path / "logs",
        recovery_safe=lambda *_: True,
        now=NOW + timedelta(days=31),
    ) == (execution.id,)
    assert history.entries(include_dismissed=True) == ()


def test_dismissed_payload_is_compacted_before_row_retention_expires(tmp_path):
    history = ExecutionHistory(tmp_path / "history.sqlite")
    execution = run()
    lease = history.begin(execution)
    lease.finish(
        replace(
            execution,
            status=d.ExecutionStatus.SUCCEEDED,
            finished_at=NOW,
            results=(
                d.ActionResult("node", "Command", d.ActionStatus.COMPLETED, output="large preview"),
            ),
        )
    )
    assert history.dismiss_finished(execution.id)

    removed = history.prune_dismissed_finished(
        retention_days=30,
        logs_root=tmp_path / "logs",
        recovery_safe=lambda *_: True,
        now=NOW + timedelta(days=1),
    )

    entry = history.entry(execution.id)
    assert removed == ()
    assert entry.script == b""
    assert entry.context is None
    assert entry.results == "[]"
    assert history.maintenance_entries()[0].payload_pruned == 1


def test_maintenance_history_is_read_in_bounded_batches(tmp_path):
    history = ExecutionHistory(tmp_path / "history.sqlite")
    run_ids = tuple(f"{index:032x}" for index in range(130))
    with history._connect() as connection:
        connection.executemany(
            "INSERT INTO script_runs "
            "(id, script, trigger_id, started_at, finished_at, status, working_directory, "
            "context, results, dismissed) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1)",
            (
                (
                    run_id,
                    b"{}",
                    "play",
                    NOW.isoformat(),
                    NOW.isoformat(),
                    d.ExecutionStatus.SUCCEEDED.value,
                    "",
                    None,
                    "[]",
                )
                for run_id in run_ids
            ),
        )

    entries = tuple(
        history.iter_maintenance_entries(
            dismissed_only=True,
            finished_before=NOW + timedelta(days=1),
            batch_size=17,
        )
    )

    assert tuple(entry.id for entry in entries) == run_ids


def test_dismissed_history_waits_for_its_managed_directory_to_be_cleaned(tmp_path):
    history = ExecutionHistory(tmp_path / "history.sqlite")
    working_directory = tmp_path / "managed"
    working_directory.mkdir()
    execution = replace(run(), working_directory=str(working_directory))
    lease = history.begin(execution, managed_directory=True)
    lease.finish(
        replace(
            execution,
            status=d.ExecutionStatus.SUCCEEDED,
            finished_at=NOW,
        )
    )
    assert history.dismiss_finished(execution.id)

    pending = history.prune_dismissed_finished(
        retention_days=30,
        logs_root=tmp_path / "logs",
        recovery_safe=lambda *_: True,
        now=NOW + timedelta(days=31),
    )
    assert pending == ()
    assert history.entry(execution.id) is not None

    working_directory.rmdir()
    removed = history.prune_dismissed_finished(
        retention_days=30,
        logs_root=tmp_path / "logs",
        recovery_safe=lambda *_: True,
        now=NOW + timedelta(days=31),
    )
    assert removed == (execution.id,)


def test_large_script_stays_out_of_summary_cache(tmp_path):
    from snappy.core.scripts.recovery.publication import ExecutionPublications

    history = ExecutionHistory(tmp_path / "history.sqlite")
    ExecutionPublications(history)
    execution = replace(run(), script=replace(SCRIPT, notes="x" * 32768))
    lease = history.begin(execution)
    lease.finish(replace(execution, status=d.ExecutionStatus.SUCCEEDED))
    assert execution.id not in history._summary_cache
    rows, _ = history.entries_page(include_recovery=True)
    assert rows[0].script == execution.script
    assert execution.id not in history._summary_cache
