from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from snappy.domain import script_definitions as d
from snappy.model.script_management.execution_directory import select_working_directory
from snappy.model.script_management.execution_snapshot import PreparedExecution

NOW = datetime(2026, 1, 1, tzinfo=UTC)
SCRIPT = d.Script(
    "job",
    "Job",
    "Ada",
    NOW,
    NOW,
    (d.ManualTrigger("play", "Play"), d.RunCommand("node", "Command", command_id="cmd")),
)


def prepared():
    return PreparedExecution(d.Execution(uuid4().hex, SCRIPT, "play", NOW), (), ())


def test_distinct_runs_get_distinct_managed_directories(tmp_path):
    first = select_working_directory(prepared(), tmp_path)
    second = select_working_directory(prepared(), tmp_path)
    assert first.managed and second.managed
    assert first.path != second.path and first.path.is_dir() and second.path.is_dir()


def test_rejects_protected_custom_directory(tmp_path):
    catalogue = tmp_path / "catalogue"
    catalogue.mkdir()
    run = prepared()
    run = replace(
        run,
        execution=replace(run.execution, script=replace(SCRIPT, working_directory=str(catalogue))),
    )
    with pytest.raises(ValueError, match="protected"):
        select_working_directory(run, tmp_path, protected=(catalogue,))


def test_rejects_unsafe_execution_identity(tmp_path):
    run = prepared()
    run = replace(run, execution=replace(run.execution, id="../escape"))
    with pytest.raises(ValueError, match="ID"):
        select_working_directory(run, tmp_path)


def test_managed_directory_has_execution_marker(tmp_path):
    run = prepared()
    directory = select_working_directory(run, tmp_path)
    assert (directory.path / ".snappy-execution").read_text() == run.execution.id + "\n"
