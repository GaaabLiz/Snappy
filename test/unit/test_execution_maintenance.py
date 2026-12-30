import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pylizlib.core.os.filesystem.atomic import AtomicFile

from snappy.core.scripts import domain as d
from snappy.core.scripts.actions.local_copy import run_local_replacement
from snappy.core.scripts.execution.directory import select_working_directory
from snappy.core.scripts.execution.preparation import PreparedExecution
from snappy.core.scripts.history.store import ExecutionHistory
from snappy.model.scripts.maintenance import ExecutionMaintenance


def test_unresolved_tree_recovery_only_blocks_affected_maintenance(qtbot, tmp_path, monkeypatch):
    class SimulatedCrash(BaseException):
        pass

    now = datetime.now(UTC) - timedelta(days=40)
    script = d.Script("job", "Job", "Ada", now, now, (d.ManualTrigger("play", "Play"),))
    root = tmp_path / "execution"
    root.mkdir()
    history = ExecutionHistory(tmp_path / "history.sqlite")
    executions = []
    for run_id in ("a" * 32, "b" * 32):
        execution = d.Execution(run_id, script, "play", now)
        directory = select_working_directory(PreparedExecution(execution, (), ()), root)
        execution = replace(execution, working_directory=str(directory.path))
        lease = history.begin(execution, managed_directory=True)
        lease.finish(replace(execution, status=d.ExecutionStatus.SUCCEEDED, finished_at=now))
        assert history.dismiss_finished(run_id)
        executions.append((execution, directory.path))

    affected_execution, affected_directory = executions[0]
    unaffected_execution, unaffected_directory = executions[1]
    (affected_directory / "destination").write_text("original", encoding="utf-8")
    source = tmp_path / "source"
    source.mkdir()
    (source / "replacement").write_text("new", encoding="utf-8")
    write_bytes = AtomicFile.write_bytes

    def interrupt_commit(path, contents, opener=None):
        record = json.loads(contents)
        if path.name.startswith("tree-publication-") and record.get("done") is True:
            raise SimulatedCrash
        return write_bytes(path, contents, opener=opener)

    monkeypatch.setattr(AtomicFile, "write_bytes", staticmethod(interrupt_commit))
    action = d.ReplaceLocalEntry(
        "copy",
        "Copy",
        source_directory=str(source),
        relative_path="replacement",
        destination=str(affected_directory / "destination"),
    )
    with pytest.raises(SimulatedCrash):
        run_local_replacement(
            action,
            SimpleNamespace(is_cancelled=False),
            protected=(),
            locks=history.locks,
        )
    monkeypatch.setattr(AtomicFile, "write_bytes", staticmethod(write_bytes))
    (affected_directory / "destination").write_text("edited after crash", encoding="utf-8")

    maintenance = ExecutionMaintenance(history, root)
    reports = []
    maintenance.completed.connect(lambda unresolved, report: reports.append((unresolved, report)))
    maintenance.start(recovery_safe=lambda *_: True)
    qtbot.waitUntil(lambda: bool(reports), timeout=5000)

    unresolved, report = reports[0]
    assert len(unresolved) == 1 and unresolved[0].endswith(".json")
    assert report.skipped == ((affected_execution.id, "recovery_required"),)
    assert report.removed == (unaffected_execution.id,)
    assert affected_directory.exists()
    assert not unaffected_directory.exists()
    assert history.entry(affected_execution.id) is not None
    assert history.entry(unaffected_execution.id) is None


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

    from snappy.core.scripts.recovery.publication import ExecutionPublications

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


@pytest.mark.parametrize("kind", ["copy", "zip"])
def test_expiration_preserves_registered_previous_version(tmp_path, kind):
    from zipfile import ZipFile

    from snappy.core.scripts.actions.archives import run_zip_extraction
    from snappy.core.scripts.actions.local_copy import restore_retained_tree_version
    from snappy.core.scripts.recovery.maintenance import run_maintenance
    from snappy.core.scripts.recovery.tree_versions import (
        retained_tree_versions,
    )

    now = datetime.now(UTC) - timedelta(days=40)
    script = d.Script("job", "Job", "Ada", now, now, (d.ManualTrigger("play", "Play"),))
    execution = d.Execution(uuid4().hex, script, "play", now)
    root = tmp_path / "execution"
    root.mkdir()
    history = ExecutionHistory(tmp_path / "history.sqlite")
    directory = select_working_directory(PreparedExecution(execution, (), ()), root)
    execution = replace(execution, working_directory=str(directory.path))
    lease = history.begin(execution, managed_directory=True)
    live = directory.path / "app"
    live.mkdir()
    (live / "config").write_text("only old copy")
    task = SimpleNamespace(is_cancelled=False)
    if kind == "copy":
        incoming = tmp_path / "incoming"
        (incoming / "app").mkdir(parents=True)
        (incoming / "app" / "config").write_text("new")
        run_local_replacement(
            d.ReplaceLocalEntry(
                "copy",
                "Copy",
                source_directory=str(incoming),
                relative_path="app",
                destination=str(live),
            ),
            task,
            protected=(),
            locks=history.locks,
        )
    else:
        with ZipFile(directory.path / "archive.zip", "w") as archive:
            archive.writestr("app/config", "new")
        run_zip_extraction(
            d.ExtractZip("zip", "Extract", archive="archive.zip", replace_contents=True),
            directory.path,
            task,
            protected=(),
            locks=history.locks,
        )
    lease.finish(replace(execution, status=d.ExecutionStatus.SUCCEEDED, finished_at=now))

    restarted = ExecutionHistory(history.path)
    _, cleanup, _ = run_maintenance(restarted, root, recovery_safe=lambda *_: True)
    assert cleanup.skipped == ((execution.id, "recovery_required"),)
    (previous,) = retained_tree_versions(restarted.locks)
    assert previous.status == "valid"
    restore_retained_tree_version(previous.id, task, protected=(), locks=restarted.locks)
    assert (live / "config").read_text() == "only old copy"
