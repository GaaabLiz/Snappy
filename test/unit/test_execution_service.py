import shutil
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from snappy.domain import script_definitions as d
from snappy.model.script_management.execution_history import ExecutionHistory
from snappy.model.script_management.execution_service import ExecutionService
from snappy.model.script_management.execution_snapshot import PreparedExecution


def test_service_runs_shell_and_records_output(qtbot, tmp_path):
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
    assert results[0].results[0].output == "hello"
    assert history.entries()[0].status == "succeeded"
    assert "hello" in history.entries()[0].results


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


def test_interactive_terminal_receives_input(qtbot, tmp_path):
    executable = shutil.which("sh")
    if not executable:
        pytest.skip("POSIX shell is unavailable")
    now = datetime(2026, 1, 1, tzinfo=UTC)
    command = d.Command(
        "cmd",
        "Interactive",
        "Ada",
        now,
        now,
        'printf "ready\\n"; read answer; printf "answer:%s\\n" "$answer"',
        "sh",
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
        sessions[0][2].send("example\n")
        qtbot.waitUntil(lambda: bool(results), timeout=5000)
        assert results[0].status == d.ExecutionStatus.SUCCEEDED
        assert "answer:example" in results[0].results[0].output
    finally:
        service.stop(execution.id)
        service.pool.pool.waitForDone(7000)
