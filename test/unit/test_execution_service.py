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
