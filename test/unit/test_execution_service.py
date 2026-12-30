import json
import shutil
from datetime import UTC, datetime
from threading import Event
from uuid import uuid4
from zipfile import ZipFile

import pytest

from snappy.core.scripts import domain as d
from snappy.core.scripts.execution.preparation import PreparedExecution
from snappy.core.scripts.history.store import ExecutionHistory
from snappy.core.snap import SnapshotCatalogue
from snappy.model.scripts.execution import ExecutionService


@pytest.mark.parametrize("burst", [False, True])
def test_service_runs_shell_and_records_output(qtbot, tmp_path, monkeypatch, burst):
    from snappy.core.scripts.execution import dispatch
    from snappy.core.scripts.execution.contracts import CommandResult
    from snappy.core.scripts.history.store import HistoryLease

    writes = []
    if burst:
        update = HistoryLease.update_action

        def record(lease, result):
            writes.append(result.output)
            update(lease, result)

        def stream(handler, action, task):
            for _ in range(1000):
                handler.output(action.id, "hello")
            return CommandResult(0)

        monkeypatch.setattr(HistoryLease, "update_action", record)
        monkeypatch.setattr(dispatch, "monotonic", lambda: 10.0)
        monkeypatch.setattr(dispatch.ShellActionHandler, "__call__", stream)

    executable = shutil.which("sh")
    if not executable:
        pytest.skip("POSIX shell is unavailable")
    now = datetime(2026, 1, 1, tzinfo=UTC)
    command = d.Command("cmd", "Echo", "Ada", now, now, "printf hello", "sh", executable)
    script = d.Script(
        "job",
        "Job",
        "Ada",
        now,
        now,
        (d.ManualTrigger("play", "Play"), d.RunCommand("node", "Echo", command_id="cmd")),
    )
    execution = d.Execution(
        uuid4().hex,
        script,
        "play",
        now,
        results=(d.ActionResult("node", "Echo", d.ActionStatus.WAITING),),
    )
    prepared = PreparedExecution(execution, (command,), ())
    root = tmp_path / "execution"
    root.mkdir()
    history = ExecutionHistory(tmp_path / "history.sqlite")
    service = ExecutionService(history, root)
    results = []
    service.finished.connect(lambda run_id, result: results.append(result))
    service.start(prepared)
    qtbot.waitUntil(lambda: bool(results), timeout=5000)
    assert results[0].status == d.ExecutionStatus.SUCCEEDED
    expected = "hello" * (1000 if burst else 1)
    assert results[0].results[0].output == expected
    if burst:
        assert writes == ["", "hello", expected]
    assert history.entries()[0].status == "succeeded"
    assert "hello" in history.entries()[0].results


def test_linked_command_output_can_set_a_json_string_value(qtbot, tmp_path):
    """File-backed command output is materialized before JSON serialization."""
    executable = shutil.which("sh")
    if not executable:
        pytest.skip("POSIX shell is unavailable")
    now = datetime(2026, 1, 1, tzinfo=UTC)
    command = d.Command("cmd", "Echo", "Ada", now, now, "printf hello", "sh", executable)
    json_path = tmp_path / "document.json"
    json_path.write_text('{"test":"before"}', encoding="utf-8")
    run = d.RunCommand("run", "Echo", command_id="cmd")
    set_json = d.SetJson(
        "json",
        "Set JSON",
        target=d.FileTarget(d.FileLocation.LOCAL, str(json_path)),
        key="test",
        value="before",
    )
    reference = d.OutputReference(run.id, "output")
    definition = d.Script(
        "job",
        "Job",
        "Ada",
        now,
        now,
        (d.ManualTrigger("play", "Play"), run, set_json),
        data_links=(d.DataLink(run.id, set_json.id),),
        field_bindings=(d.FieldBinding(set_json.id, "value", (reference,)),),
    )
    execution = d.Execution(
        uuid4().hex,
        definition,
        "play",
        now,
        results=(
            d.ActionResult(run.id, run.name, d.ActionStatus.WAITING),
            d.ActionResult(set_json.id, set_json.name, d.ActionStatus.WAITING),
        ),
    )
    root = tmp_path / "runs"
    root.mkdir()
    service = ExecutionService(ExecutionHistory(tmp_path / "history.sqlite"), root)
    results = []
    service.finished.connect(lambda _run_id, result: results.append(result))

    service.start(PreparedExecution(execution, (command,), ()))
    qtbot.waitUntil(lambda: bool(results), timeout=5000)

    assert results[0].status is d.ExecutionStatus.SUCCEEDED
    assert json.loads(json_path.read_text(encoding="utf-8")) == {"test": "hello"}


@pytest.mark.parametrize("include_previous", [False, True])
def test_service_local_backup_respects_snappy_retained_originals(qtbot, tmp_path, include_previous):
    now = datetime(2026, 1, 1, tzinfo=UTC)
    source = tmp_path / "source"
    source.mkdir()
    (source / "current.txt").write_text("current", encoding="utf-8")
    catalogue = SnapshotCatalogue(tmp_path / "catalogue")
    snapshot = catalogue.create_snapshot(
        snap_id="snapshot", name="Snapshot", directory_paths=[source]
    )
    (source / "current.txt").write_text("user version", encoding="utf-8")
    catalogue.install(snapshot, clear_destination=False)
    [retained] = catalogue.list_retained_originals()
    retained_member = f"{source.name}/{retained.retained_path.relative_to(source).as_posix()}"
    backup_directory = tmp_path / "backups"
    backup_directory.mkdir()
    backup = d.CreateBackup(
        "backup",
        "Backup",
        source=d.TargetSource.LOCAL_FOLDER,
        local_folder=str(source),
        backup_directory=str(backup_directory),
        include_previous_versions=include_previous,
    )
    script = d.Script("job", "Job", "", now, now, (d.ManualTrigger("play", "Play"), backup))
    execution = d.Execution(
        uuid4().hex,
        script,
        "play",
        now,
        results=(d.ActionResult(backup.id, backup.name, d.ActionStatus.WAITING),),
    )
    root = tmp_path / "runs"
    root.mkdir()
    service = ExecutionService(
        ExecutionHistory(tmp_path / "history.sqlite"), root, current_catalogue=catalogue
    )
    results = []
    service.finished.connect(lambda _run_id, result: results.append(result))

    service.start(PreparedExecution(execution, (), ()))
    qtbot.waitUntil(lambda: bool(results), timeout=5000)

    assert results[0].status is d.ExecutionStatus.SUCCEEDED
    [archive] = backup_directory.glob("*.zip")
    with ZipFile(archive) as zipped:
        names = set(zipped.namelist())
        assert (retained_member in names) is include_previous
        assert zipped.read(f"{source.name}/current.txt") == b"current"


def test_service_stops_one_run_and_records_both(qtbot, tmp_path):
    from dataclasses import replace

    executable = shutil.which("sh")
    if not executable:
        pytest.skip("POSIX shell is unavailable")
    now = datetime(2026, 1, 1, tzinfo=UTC)
    command = d.Command("cmd", "Echo", "Ada", now, now, "printf started; sleep 5", "sh", executable)
    script = d.Script(
        "job",
        "Job",
        "Ada",
        now,
        now,
        (d.ManualTrigger("play", "Play"), d.RunCommand("node", "Echo", command_id="cmd")),
    )
    execution = d.Execution(
        uuid4().hex,
        script,
        "play",
        now,
        results=(d.ActionResult("node", "Echo", d.ActionStatus.WAITING),),
    )
    first = PreparedExecution(execution, (command,), ())
    second = replace(
        first,
        execution=replace(execution, id=uuid4().hex),
        commands=(replace(command, text="printf finished"),),
    )
    root = tmp_path / "execution"
    root.mkdir()
    history = ExecutionHistory(tmp_path / "history.sqlite")
    service = ExecutionService(history, root)
    outputs, results = [], {}
    service.output.connect(lambda run_id, node, text: outputs.append((run_id, text)))
    service.finished.connect(lambda run_id, result: results.update({run_id: result}))
    service.start(first)
    service.start(second)
    try:
        qtbot.waitUntil(
            lambda: any(run == first.execution.id and "started" in text for run, text in outputs),
            timeout=5000,
        )
        assert service.stop(first.execution.id)
        qtbot.waitUntil(lambda: len(results) == 2, timeout=8000)
        assert results[first.execution.id].status == d.ExecutionStatus.CANCELLED
        assert results[second.execution.id].status == d.ExecutionStatus.SUCCEEDED
        assert results[second.execution.id].results[0].detail == "Exit code: 0"
        records = {item.id: item for item in history.entries()}
        assert records[first.execution.id].status == "cancelled"
        assert records[second.execution.id].status == "succeeded"
    finally:
        service.stop(first.execution.id)
        service.stop(second.execution.id)
        service.pool.pool.waitForDone(7000)


def _interactive_shell():
    import os

    if os.name == "nt":
        executable = shutil.which("powershell.exe")
        family = "powershell"
        command = (
            '[Console]::WriteLine("ready"); [Console]::WriteLine("answer:" + [Console]::ReadLine())'
        )
        newline = "\r"
    else:
        executable = shutil.which("sh")
        family = "sh"
        command = 'printf "ready\\n"; read answer; printf "answer:%s\\n" "$answer"'
        newline = "\n"
    if not executable:
        pytest.skip(f"{family} is unavailable")
    return executable, family, command, newline


def test_interactive_terminal_receives_input(qtbot, tmp_path):
    executable, family, command_text, newline = _interactive_shell()
    now = datetime(2026, 1, 1, tzinfo=UTC)
    command = d.Command(
        "cmd",
        "Interactive",
        "Ada",
        now,
        now,
        command_text,
        family,
        executable,
        interactive=True,
    )
    script = d.Script(
        "job",
        "Job",
        "Ada",
        now,
        now,
        (d.ManualTrigger("play", "Play"), d.RunCommand("node", "Interactive", command_id="cmd")),
    )
    execution = d.Execution(
        uuid4().hex,
        script,
        "play",
        now,
        results=(d.ActionResult("node", "Interactive", d.ActionStatus.WAITING),),
    )
    root = tmp_path / "execution"
    root.mkdir()
    service = ExecutionService(ExecutionHistory(tmp_path / "history.sqlite"), root)
    sessions, results = [], []
    service.terminal_requested.connect(
        lambda run_id, node, session: sessions.append((run_id, node, session))
    )
    service.finished.connect(lambda run_id, result: results.append(result))
    service.start(PreparedExecution(execution, (command,), ()))
    try:
        qtbot.waitUntil(lambda: bool(sessions), timeout=5000)
        assert sessions[0][:2] == (execution.id, "node")
        sessions[0][2].send("example" + newline)
        qtbot.waitUntil(lambda: bool(results), timeout=5000)
        assert results[0].status == d.ExecutionStatus.SUCCEEDED
        assert "answer:example" in results[0].results[0].output
    finally:
        service.stop(execution.id)
        service.pool.pool.waitForDone(7000)


def test_stop_during_preparation_does_not_start_command(qtbot, tmp_path, monkeypatch):
    from threading import Event

    from snappy.core.scripts.execution import engine as module

    executable = shutil.which("sh")
    if not executable:
        pytest.skip("POSIX shell is unavailable")
    now = datetime(2026, 1, 1, tzinfo=UTC)
    command = d.Command("cmd", "Echo", "Ada", now, now, "printf should-not-run", "sh", executable)
    script = d.Script(
        "job",
        "Job",
        "Ada",
        now,
        now,
        (d.ManualTrigger("play", "Play"), d.RunCommand("node", "Echo", command_id="cmd")),
    )
    execution = d.Execution(
        uuid4().hex,
        script,
        "play",
        now,
        results=(d.ActionResult("node", "Echo", d.ActionStatus.WAITING),),
    )
    root = tmp_path / "execution"
    root.mkdir()
    service = ExecutionService(ExecutionHistory(tmp_path / "history.sqlite"), root)
    started, release = Event(), Event()
    original = module.select_working_directory

    def delayed(*args, **kwargs):
        started.set()
        release.wait(5)
        return original(*args, **kwargs)

    monkeypatch.setattr(module, "select_working_directory", delayed)
    results, stopping = [], []
    service.finished.connect(lambda run_id, result: results.append(result))
    service.stopping.connect(stopping.append)
    service.start(PreparedExecution(execution, (command,), ()))
    try:
        qtbot.waitUntil(started.is_set, timeout=5000)
        assert service.stop(execution.id)
        assert not service.stop(execution.id)
        assert stopping == [execution.id]
    finally:
        release.set()
    qtbot.waitUntil(lambda: bool(results), timeout=5000)
    assert results[0].status == d.ExecutionStatus.CANCELLED
    assert results[0].results[0].output == ""


def test_history_and_directory_io_run_outside_gui_thread(qtbot, tmp_path, monkeypatch):
    import threading

    from snappy.core.scripts.execution import engine as module
    from snappy.core.scripts.history.store import HistoryLease

    executable = shutil.which("sh")
    if not executable:
        pytest.skip("POSIX shell is unavailable")
    now = datetime(2026, 1, 1, tzinfo=UTC)
    command = d.Command("cmd", "Echo", "Ada", now, now, "printf ok", "sh", executable)
    script = d.Script(
        "job",
        "Job",
        "Ada",
        now,
        now,
        (d.ManualTrigger("play", "Play"), d.RunCommand("node", "Echo", command_id="cmd")),
    )
    execution = d.Execution(
        uuid4().hex,
        script,
        "play",
        now,
        results=(d.ActionResult("node", "Echo", d.ActionStatus.WAITING),),
    )
    root = tmp_path / "execution"
    root.mkdir()
    history = ExecutionHistory(tmp_path / "history.sqlite")
    service = ExecutionService(history, root)
    main_thread = threading.get_ident()
    observed = []
    original_directory = module.select_working_directory
    original_begin = history.begin
    original_finish = HistoryLease.finish

    def directory(*args, **kwargs):
        observed.append(("directory", threading.get_ident()))
        return original_directory(*args, **kwargs)

    def begin(*args, **kwargs):
        observed.append(("begin", threading.get_ident()))
        return original_begin(*args, **kwargs)

    def finish(*args, **kwargs):
        observed.append(("finish", threading.get_ident()))
        return original_finish(*args, **kwargs)

    monkeypatch.setattr(module, "select_working_directory", directory)
    monkeypatch.setattr(history, "begin", begin)
    monkeypatch.setattr(HistoryLease, "finish", finish)
    results = []
    service.finished.connect(lambda run_id, result: results.append(result))
    service.start(PreparedExecution(execution, (command,), ()))
    qtbot.waitUntil(lambda: bool(results), timeout=5000)
    assert {name for name, _ in observed} == {"directory", "begin", "finish"}
    assert all(thread != main_thread for _, thread in observed)


@pytest.mark.parametrize("exit_code", [0, 7])
def test_command_ports_are_independent_of_history_preview(qtbot, tmp_path, monkeypatch, exit_code):
    from snappy.core.scripts.execution import engine as execution_service_module
    from snappy.core.scripts.execution.output import FileBackedText

    executable = shutil.which("sh")
    if not executable:
        pytest.skip("POSIX shell is unavailable")
    now = datetime(2026, 1, 1, tzinfo=UTC)
    command = d.Command(
        "cmd",
        "Echo",
        "Ada",
        now,
        now,
        f"printf '%070000d' 0; printf error >&2; exit {exit_code}",
        "sh",
        executable,
    )
    script = d.Script(
        "job",
        "Job",
        "Ada",
        now,
        now,
        (
            d.ManualTrigger("play", "Play"),
            d.RunCommand("node", "Echo", command_id="cmd"),
            d.ShowAlert("alert", "Result"),
        ),
        stop_on_error=False,
        data_links=(d.DataLink("node", "alert"),),
        field_bindings=(
            d.FieldBinding(
                "alert",
                "message",
                (
                    d.OutputReference("node", "output"),
                    "|",
                    d.OutputReference("node", "exit_code"),
                ),
            ),
        ),
    )
    execution = d.Execution(
        uuid4().hex,
        script,
        "play",
        now,
        results=(
            d.ActionResult("node", "Echo", d.ActionStatus.WAITING),
            d.ActionResult("alert", "Result", d.ActionStatus.WAITING),
        ),
    )
    root = tmp_path / "execution"
    root.mkdir()
    history = ExecutionHistory(tmp_path / "history.sqlite")
    service = ExecutionService(history, root)
    results, messages = [], []
    linked_values = []
    resolve = execution_service_module.resolve_action

    def observe_linked_value(script, node, values, **kwargs):
        if node.id == "alert":
            linked_values.append(type(values[d.OutputReference("node", "output")]))
        return resolve(script, node, values, **kwargs)

    monkeypatch.setattr(execution_service_module, "resolve_action", observe_linked_value)

    def acknowledge(run_id, node, text):
        messages.append(text)
        service.acknowledge_alert(run_id, node.id)

    service.alert_requested.connect(acknowledge)
    service.finished.connect(lambda run_id, result: results.append(result))
    service.start(PreparedExecution(execution, (command,), ()))
    qtbot.waitUntil(lambda: bool(results), timeout=8000)
    entry = history.entries()[0]
    paths = service.logs.paths(entry.log_identifier, 0)
    assert len(paths["stdout"].read_bytes()) == 70000
    assert paths["stderr"].read_bytes() == b"error"
    assert len(results[0].results[0].output) == 65536
    assert "truncated" in results[0].results[0].detail
    assert f"Exit code: {exit_code}" in results[0].results[0].detail
    assert linked_values == [FileBackedText]
    assert messages == ["0" * 70000 + f"|{exit_code}"]
    expected = d.ExecutionStatus.COMPLETED_WITH_ERRORS if exit_code else d.ExecutionStatus.SUCCEEDED
    assert results[0].status == expected
    assert results[0].results[1].status == d.ActionStatus.COMPLETED


def test_stop_during_large_alert_output_resolution_does_not_block_ui(qtbot, tmp_path, monkeypatch):
    from snappy.core.scripts.execution import output as execution_output

    executable = shutil.which("sh")
    if not executable:
        pytest.skip("POSIX shell is unavailable")
    now = datetime(2026, 1, 1, tzinfo=UTC)
    command = d.Command(
        "cmd", "Large output", "Ada", now, now, "printf '%2097152s' x", "sh", executable
    )
    script = d.Script(
        "job",
        "Job",
        "Ada",
        now,
        now,
        (
            d.ManualTrigger("play", "Play"),
            d.RunCommand("node", "Large output", command_id="cmd"),
            d.ShowAlert("alert", "Result"),
        ),
        data_links=(d.DataLink("node", "alert"),),
        field_bindings=(
            d.FieldBinding("alert", "message", (d.OutputReference("node", "output"),)),
        ),
    )
    execution = d.Execution(
        uuid4().hex,
        script,
        "play",
        now,
        results=(
            d.ActionResult("node", "Large output", d.ActionStatus.WAITING),
            d.ActionResult("alert", "Result", d.ActionStatus.WAITING),
        ),
    )
    root = tmp_path / "execution"
    root.mkdir()
    service = ExecutionService(ExecutionHistory(tmp_path / "history.sqlite"), root)
    results, messages = [], []
    started_reading = Event()
    release_read = Event()
    read_log_chunk = execution_output.read_log_chunk

    def block_first_read(path, offset, limit):
        if offset == 0:
            started_reading.set()
            assert release_read.wait(timeout=5)
        return read_log_chunk(path, offset, limit)

    monkeypatch.setattr(execution_output, "read_log_chunk", block_first_read)
    service.alert_requested.connect(lambda _run, _node, text: messages.append(text))
    service.finished.connect(lambda _run, result: results.append(result))
    service.start(PreparedExecution(execution, (command,), ()))
    try:
        qtbot.waitUntil(started_reading.is_set, timeout=8000)
        assert service.active_details()[0][2] == "resolving_alert"
        assert service.stop(execution.id)
    finally:
        release_read.set()

    qtbot.waitUntil(lambda: bool(results), timeout=8000)
    assert messages == []
    assert results[0].status == d.ExecutionStatus.CANCELLED


def test_large_linked_command_output_fails_with_file_guidance(qtbot, tmp_path, monkeypatch):
    from snappy.core.scripts.execution import resolution as node_data

    executable = shutil.which("sh")
    if not executable:
        pytest.skip("POSIX shell is unavailable")
    monkeypatch.setattr(node_data, "MAX_LINKED_OUTPUT_BYTES", 16)
    now = datetime(2026, 1, 1, tzinfo=UTC)
    command = d.Command(
        "cmd", "Output", "Ada", now, now, "printf 12345678901234567", "sh", executable
    )
    script = d.Script(
        "job",
        "Job",
        "Ada",
        now,
        now,
        (
            d.ManualTrigger("play", "Play"),
            d.RunCommand("node", "Output", command_id="cmd"),
            d.ShowAlert("alert", "Result"),
        ),
        data_links=(d.DataLink("node", "alert"),),
        field_bindings=(
            d.FieldBinding("alert", "message", (d.OutputReference("node", "output"),)),
        ),
    )
    execution = d.Execution(
        uuid4().hex,
        script,
        "play",
        now,
        results=(
            d.ActionResult("node", "Output", d.ActionStatus.WAITING),
            d.ActionResult("alert", "Result", d.ActionStatus.WAITING),
        ),
    )
    root = tmp_path / "execution"
    root.mkdir()
    history = ExecutionHistory(tmp_path / "history.sqlite")
    service = ExecutionService(history, root)
    results, messages = [], []
    service.alert_requested.connect(lambda _run, _node, text: messages.append(text))
    service.finished.connect(lambda _run, result: results.append(result))
    service.start(PreparedExecution(execution, (command,), ()))
    qtbot.waitUntil(lambda: bool(results), timeout=8000)

    alert_result = next(item for item in results[0].results if item.node_id == "alert")
    assert results[0].status is d.ExecutionStatus.FAILED
    assert alert_result.status is d.ActionStatus.FAILED
    assert "8 MiB in-memory limit" in alert_result.detail
    assert "link its path instead" in alert_result.detail
    assert messages == []
    entry = history.entries()[0]
    assert service.logs.paths(entry.log_identifier, 0)["stdout"].read_text() == "12345678901234567"


def test_command_timeout_is_recorded_as_failure(qtbot, tmp_path):
    executable = shutil.which("sh")
    if not executable:
        pytest.skip("POSIX shell is unavailable")
    now = datetime.now(UTC)
    command = d.Command(
        "cmd", "Slow", "Ada", now, now, "sleep 5", "sh", executable, timeout_seconds=1
    )
    script = d.Script(
        "job",
        "Job",
        "Ada",
        now,
        now,
        (d.ManualTrigger("play", "Play"), d.RunCommand("node", "Slow", command_id="cmd")),
    )
    execution = d.Execution(
        uuid4().hex,
        script,
        "play",
        now,
        results=(d.ActionResult("node", "Slow", d.ActionStatus.WAITING),),
    )
    root = tmp_path / "execution"
    root.mkdir()
    history = ExecutionHistory(tmp_path / "history.sqlite")
    service = ExecutionService(history, root)
    results = []
    service.finished.connect(lambda run_id, result: results.append(result))
    service.start(PreparedExecution(execution, (command,), ()))
    qtbot.waitUntil(lambda: bool(results), timeout=8000)
    assert results[0].status == d.ExecutionStatus.FAILED
    assert results[0].results[0].status == d.ActionStatus.FAILED
    assert "timeout" in results[0].results[0].detail.lower()
    assert history.entries()[0].status == "failed"


def test_forced_process_exit_marks_actual_running_command_interrupted(tmp_path):
    import os
    import subprocess
    import sys
    import textwrap

    if not shutil.which("sh"):
        pytest.skip("POSIX shell is unavailable")
    program = textwrap.dedent("""
        import os, shutil, sys
        from datetime import UTC, datetime
        from uuid import uuid4
        from pathlib import Path
        from PySide6.QtWidgets import QApplication
        from snappy.core.scripts import domain as d
        from snappy.core.scripts.history.store import ExecutionHistory
        from snappy.model.scripts.execution import ExecutionService
        from snappy.core.scripts.execution.preparation import PreparedExecution

        app = QApplication([])
        now = datetime.now(UTC)
        command = d.Command("cmd", "Slow", "Ada", now, now,
                            "printf started; sleep 1", "sh", shutil.which("sh"))
        script = d.Script("job", "Job", "Ada", now, now,
                          (d.ManualTrigger("play", "Play"),
                           d.RunCommand("node", "Slow", command_id="cmd")))
        execution = d.Execution(uuid4().hex, script, "play", now,
                                results=(d.ActionResult("node", "Slow", d.ActionStatus.WAITING),))
        root = Path(sys.argv[1]) / "execution"
        root.mkdir()
        history = ExecutionHistory(Path(sys.argv[1]) / "history.sqlite")
        service = ExecutionService(history, root)
        service.output.connect(lambda *_: os._exit(73))
        service.start(PreparedExecution(execution, (command,), ()))
        app.exec()
    """)
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    result = subprocess.run([sys.executable, "-c", program, str(tmp_path)], env=env, timeout=15)
    assert result.returncode == 73
    history = ExecutionHistory(tmp_path / "history.sqlite")
    assert history.entries()[0].status == "running"
    assert history.recover_interrupted() == ()
    record = history.entries()[0]
    assert record.status == "interrupted"
    assert "running" in record.results


def test_two_interactive_sessions_keep_input_separate(qtbot, tmp_path):
    from dataclasses import replace

    executable, family, command_text, newline = _interactive_shell()
    now = datetime.now(UTC)
    command = d.Command(
        "cmd",
        "Interactive",
        "Ada",
        now,
        now,
        command_text,
        family,
        executable,
        interactive=True,
    )
    script = d.Script(
        "job",
        "Job",
        "Ada",
        now,
        now,
        (d.ManualTrigger("play", "Play"), d.RunCommand("node", "Interactive", command_id="cmd")),
    )
    first = d.Execution(
        uuid4().hex,
        script,
        "play",
        now,
        results=(d.ActionResult("node", "Interactive", d.ActionStatus.WAITING),),
    )
    second = replace(first, id=uuid4().hex)
    root = tmp_path / "execution"
    root.mkdir()
    service = ExecutionService(ExecutionHistory(tmp_path / "history.sqlite"), root)
    sessions, results = {}, {}
    service.terminal_requested.connect(
        lambda run_id, node, session: sessions.update({run_id: session})
    )
    service.finished.connect(lambda run_id, result: results.update({run_id: result}))
    service.start(PreparedExecution(first, (command,), ()))
    service.start(PreparedExecution(second, (command,), ()))
    try:
        qtbot.waitUntil(lambda: len(sessions) == 2, timeout=5000)
        sessions[first.id].send("first" + newline)
        sessions[second.id].send("second" + newline)
        qtbot.waitUntil(lambda: len(results) == 2, timeout=5000)
        assert "answer:first" in results[first.id].results[0].output
        assert "answer:second" in results[second.id].results[0].output
        assert all(result.status == d.ExecutionStatus.SUCCEEDED for result in results.values())
    finally:
        service.stop(first.id)
        service.stop(second.id)
        service.pool.pool.waitForDone(7000)
