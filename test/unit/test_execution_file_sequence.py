import json
import shlex
import shutil
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest

from snappy.domain import script_definitions as d
from snappy.model.script_management.execution_history import ExecutionHistory
from snappy.model.script_management.execution_service import ExecutionService
from snappy.model.script_management.execution_snapshot import PreparedExecution


@pytest.mark.parametrize("custom", [False, True])
@pytest.mark.parametrize(
    "filename,source,action,expected",
    [
        (
            "config.txt",
            "hello old",
            d.ReplaceText("edit", "Edit", find="old", replacement="new"),
            "hello new",
        ),
        (
            "config.txt",
            "1 22",
            d.ReplaceRegex("edit", "Edit", pattern=r"\d+", replacement="x", first_only=False),
            "x x",
        ),
        (
            "config.ini",
            "[main]\nkey = old\n; comment\n",
            d.SetIni("edit", "Edit", section="main", key="key", value="new"),
            "[main]\nkey = new\n; comment\n",
        ),
        (
            "config.json",
            '{\n  "key": 1,\n  "other": true\n}\n',
            d.SetJson("edit", "Edit", key="key", value=[1, 2]),
            '{\n  "key": [1,2],\n  "other": true\n}\n',
        ),
    ],
)
def test_command_generates_file_before_edit(
    qtbot, tmp_path, custom, filename, source, action, expected
):
    from dataclasses import replace

    shell = shutil.which("sh")
    if not shell:
        pytest.skip("POSIX shell is unavailable")
    now = datetime.now(UTC)
    command = d.Command(
        "cmd",
        "Generate",
        "Ada",
        now,
        now,
        f"printf %s {shlex.quote(source)} > {shlex.quote(filename)}",
        "sh",
        shell,
    )
    action = replace(action, target=d.FileTarget(d.FileLocation.WORKING_DIRECTORY, filename))
    selected = tmp_path / "selected"
    selected.mkdir()
    root = tmp_path / "execution"
    root.mkdir()
    script = d.Script(
        "job",
        "Job",
        "Ada",
        now,
        now,
        (
            d.ManualTrigger("play", "Play"),
            d.RunCommand("generate", "Generate", command_id="cmd"),
            action,
        ),
        working_directory=str(selected) if custom else "",
    )
    execution = d.Execution(
        uuid4().hex,
        script,
        "play",
        now,
        results=(
            d.ActionResult("generate", "Generate", d.ActionStatus.WAITING),
            d.ActionResult("edit", "Edit", d.ActionStatus.WAITING),
        ),
    )
    history = ExecutionHistory(tmp_path / "history.sqlite")
    service = ExecutionService(history, root)
    results = []
    service.finished.connect(lambda run_id, result: results.append(result))
    service.start(PreparedExecution(execution, (command,), ()))
    qtbot.waitUntil(lambda: bool(results), timeout=8000)
    result = results[0]
    assert result.status == d.ExecutionStatus.SUCCEEDED
    assert all(item.status == d.ActionStatus.COMPLETED for item in result.results)
    assert (Path(result.working_directory) / filename).read_text() == expected
    assert "recovery copy:" in result.results[1].detail
    assert "recovery copy:" in history.entries()[0].results


def test_linked_command_output_sets_json_string_value(qtbot, tmp_path):
    shell = shutil.which("sh")
    if not shell:
        pytest.skip("POSIX shell is unavailable")
    now = datetime.now(UTC)
    initial_json = '{"test":"before"}'
    command = d.Command(
        "cmd",
        "Generate",
        "Ada",
        now,
        now,
        f"printf %s {shlex.quote(initial_json)} > config.json; printf hello",
        "sh",
        shell,
    )
    action = d.SetJson(
        "json",
        "Set value",
        target=d.FileTarget(d.FileLocation.WORKING_DIRECTORY, "config.json"),
        key="test",
        value="before",
    )
    script = d.Script(
        "job",
        "Job",
        "Ada",
        now,
        now,
        (
            d.ManualTrigger("play", "Play"),
            d.RunCommand("run", "Generate", command_id="cmd"),
            action,
        ),
        data_links=(d.DataLink("run", "json"),),
        field_bindings=(d.FieldBinding("json", "value", (d.OutputReference("run", "output"),)),),
    )
    execution = d.Execution(
        uuid4().hex,
        script,
        "play",
        now,
        results=(
            d.ActionResult("run", "Generate", d.ActionStatus.WAITING),
            d.ActionResult("json", "Set value", d.ActionStatus.WAITING),
        ),
    )
    root = tmp_path / "execution"
    root.mkdir()
    service = ExecutionService(ExecutionHistory(tmp_path / "history.sqlite"), root)
    results = []
    service.finished.connect(lambda run_id, result: results.append(result))
    service.start(PreparedExecution(execution, (command,), ()))

    qtbot.waitUntil(lambda: bool(results), timeout=8000)

    assert results[0].status is d.ExecutionStatus.SUCCEEDED
    config = Path(results[0].working_directory) / "config.json"
    assert json.loads(config.read_text()) == {"test": "hello"}
    assert results[0].results[1].status is d.ActionStatus.COMPLETED


def test_service_passes_captured_event_to_association_scope(qtbot, tmp_path):
    from contextlib import contextmanager

    from snappy.model.script_management.execution_snapshot import PreparedExecution

    now = datetime.now(UTC)
    folder = tmp_path / "associated"
    folder.mkdir()
    (folder / "file.txt").write_text("old")
    target = d.FileTarget(
        d.FileLocation.SNAPSHOT_FOLDER,
        "file.txt",
        association_source=d.AssociationSource.INSTALLATION,
        folder_id="folder",
    )
    action = d.ReplaceText("node", "Edit", target=target, find="old", replacement="new")
    script = d.Script("job", "Job", "Ada", now, now, (d.ManualTrigger("play", "Play"), action))
    context = d.EventContext(d.EventType.SNAPSHOT_INSTALLED, "cat")
    execution = d.Execution(
        uuid4().hex,
        script,
        "play",
        now,
        context=context,
        results=(d.ActionResult("node", "Edit", d.ActionStatus.WAITING),),
    )
    seen = []

    @contextmanager
    def scope(actual_target, actual_context):
        seen.append((actual_target, actual_context))
        yield folder

    root = tmp_path / "execution"
    root.mkdir()
    service = ExecutionService(
        ExecutionHistory(tmp_path / "history.sqlite"), root, association_scope=scope
    )
    results = []
    service.finished.connect(lambda run_id, result: results.append(result))
    service.start(PreparedExecution(execution, (), ()))
    qtbot.waitUntil(lambda: bool(results), timeout=5000)
    assert results[0].status == d.ExecutionStatus.SUCCEEDED
    assert seen == [(target, context)]
    assert (folder / "file.txt").read_text() == "new"
