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
