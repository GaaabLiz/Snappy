import shutil
from datetime import UTC, datetime

import pytest

from snappy.domain import script_definitions as d
from snappy.model.script_management.execution_operation import build_operation, summarize_operation
from snappy.model.script_management.execution_shell import ShellActionHandler
from snappy.model.script_management.execution_snapshot import PreparedExecution


def test_real_shell_receives_only_selected_variables(qtbot, tmp_path, monkeypatch):
    executable = shutil.which("sh")
    if not executable:
        pytest.skip("POSIX shell is unavailable")
    monkeypatch.setenv("SNAPPY_VAR_UNSELECTED", "secret")
    now = datetime(2026, 1, 1, tzinfo=UTC)
    variable = d.Variable("ROOT", d.VariableType.STRING, "Ada", now, now, value="hello")
    command = d.Command(
        "cmd",
        "Echo",
        "Ada",
        now,
        now,
        'printf "%s:%s" "$SNAPPY_VAR_ROOT" "${SNAPPY_VAR_UNSELECTED-unset}"',
        "sh",
        executable,
        ("ROOT",),
    )
    script = d.Script(
        "job",
        "Job",
        "Ada",
        now,
        now,
        (d.ManualTrigger("play", "Play"), d.RunCommand("node", "Echo", command_id="cmd")),
    )
    prepared = PreparedExecution(d.Execution("run", script, "play", now), (command,), (variable,))
    output = []
    handler = ShellActionHandler(
        prepared, tmp_path, output=lambda node, text: output.append((node, text))
    )
    operation = build_operation(prepared, handler)
    operation.execute()
    assert summarize_operation(prepared, operation).status == d.ExecutionStatus.SUCCEEDED
    assert "".join(text for _, text in output) == "hello:unset"
    assert {node for node, _ in output} == {"node"}


def test_two_shells_stop_only_one(qtbot, tmp_path):
    from dataclasses import replace

    from snappy.model.script_management.execution_pool import ExecutionPool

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
    first = PreparedExecution(d.Execution("run-one", script, "play", now), (command,), ())
    second = replace(
        first,
        execution=replace(first.execution, id="run-two"),
        commands=(replace(command, text="printf finished"),),
    )
    pool = ExecutionPool(max_threads=2)
    output, results = [], {}
    pool.finished.connect(lambda run_id, result: results.update({run_id: result}))
    handler_one = ShellActionHandler(
        first, tmp_path, output=lambda node, text: output.append(("one", text))
    )
    handler_two = ShellActionHandler(
        second, tmp_path, output=lambda node, text: output.append(("two", text))
    )
    pool.start(first, handler_one)
    pool.start(second, handler_two)
    try:
        qtbot.waitUntil(
            lambda: any(run == "one" and "started" in text for run, text in output), timeout=5000
        )
        assert pool.stop("run-one")
        qtbot.waitUntil(lambda: len(results) == 2, timeout=8000)
        assert results["run-one"].status == d.ExecutionStatus.CANCELLED
        assert results["run-two"].status == d.ExecutionStatus.SUCCEEDED
        assert any(run == "two" and "finished" in text for run, text in output)
    finally:
        pool.stop("run-one")
        pool.stop("run-two")
        pool.pool.waitForDone(7000)


def test_shell_preserves_separate_raw_output_streams(qtbot, tmp_path):
    executable = shutil.which("sh")
    if not executable:
        pytest.skip("POSIX shell is unavailable")
    now = datetime(2026, 1, 1, tzinfo=UTC)
    command = d.Command(
        "cmd", "Echo", "Ada", now, now, "printf out; printf err >&2", "sh", executable
    )
    script = d.Script(
        "job",
        "Job",
        "Ada",
        now,
        now,
        (d.ManualTrigger("play", "Play"), d.RunCommand("node", "Echo", command_id="cmd")),
    )
    prepared = PreparedExecution(d.Execution("run", script, "play", now), (command,), ())
    streams = []
    handler = ShellActionHandler(
        prepared,
        tmp_path,
        stream_output=lambda node, stream, data: streams.append((node, stream, data)),
    )
    operation = build_operation(prepared, handler)
    operation.execute()
    assert b"".join(data for _, stream, data in streams if stream == "stdout") == b"out"
    assert b"".join(data for _, stream, data in streams if stream == "stderr") == b"err"
