from dataclasses import replace
from datetime import UTC, datetime

from snappy.domain import script_definitions as d
from snappy.model.script_management.dependencies import (
    DependencyStatus,
    analyze_dependencies,
    copy_command_for_script,
    usages,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)
VAR = d.Variable("ROOT", d.VariableType.STRING, "Ada", NOW, NOW, value="local")
CMD = d.Command("cmd", "Prepare", "Ada", NOW, NOW, "echo hi", "sh", "/bin/sh", ("ROOT",))
SCRIPT = d.Script(
    "job",
    "Job",
    "Ada",
    NOW,
    NOW,
    (d.ManualTrigger("play", "Play"), d.RunCommand("run", "Run", command_id="cmd")),
)


def test_compatible_variable_reuses_local_value_and_reports_difference():
    shared = replace(VAR, value="remote")
    decisions = analyze_dependencies(SCRIPT, (CMD,), (shared,), (CMD,), (VAR,))
    assert [item.status for item in decisions] == [DependencyStatus.REUSE, DependencyStatus.REUSE]
    assert decisions[1].local.value == "local" and decisions[1].differences == ("value",)


def test_missing_values_and_command_conflicts_are_distinct():
    modified = replace(CMD, interactive=True)
    decisions = analyze_dependencies(SCRIPT, (modified,), (replace(VAR, value=None),), (CMD,), ())
    assert decisions[0].status == DependencyStatus.CONFLICT
    assert decisions[0].differences == ("interactive",)
    assert decisions[1].status == DependencyStatus.NEEDS_VALUE


def test_copy_remaps_references_and_usage_reports_dependents():
    updated, copied = copy_command_for_script(SCRIPT, CMD, new_id="copy")
    assert updated.nodes[1].command_id == copied.id == "copy"
    assert SCRIPT.nodes[1].command_id == "cmd"
    assert usages("ROOT", commands=(CMD,), scripts=(SCRIPT,), kind="variable") == ("cmd",)
    assert usages("cmd", commands=(CMD,), scripts=(SCRIPT,), kind="command") == ("job",)
