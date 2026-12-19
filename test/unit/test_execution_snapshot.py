from dataclasses import replace
from datetime import UTC, datetime

import pytest

from snappy.domain import script_definitions as d
from snappy.model.script_management.definition_store import (
    DefinitionChange,
    DefinitionStore,
    LocalEnvironment,
)
from snappy.model.script_management.execution_snapshot import prepare_execution

NOW = datetime(2026, 1, 1, tzinfo=UTC)
VAR = d.Variable("ROOT", d.VariableType.STRING, "Ada", NOW, NOW, value="one")
CMD = d.Command("cmd", "Prepare", "Ada", NOW, NOW, "echo hi", "sh", "/bin/sh", ("ROOT",))
SCRIPT = d.Script(
    "job",
    "Job",
    "Ada",
    NOW,
    NOW,
    (
        d.ManualTrigger("play", "Play"),
        d.RunCommand("a", "Same", command_id="cmd"),
        d.RunCommand("b", "Same", command_id="cmd"),
    ),
)
ENV = LocalEnvironment(frozenset({("sh", "/bin/sh")}), {})


def test_runs_capture_independent_identity_order_and_values(tmp_path):
    store = DefinitionStore(tmp_path, environment=ENV)
    variable, _, _ = store.save_many(
        tuple(DefinitionChange(item, None) for item in (VAR, CMD, SCRIPT))
    )
    first = prepare_execution(store, "job", "play")
    second = prepare_execution(store, "job", "play")
    store.save(replace(VAR, value="two"), expected_revision=variable.revision)
    assert first.execution.id != second.execution.id
    assert [item.node_id for item in first.execution.results] == ["a", "b"]
    assert first.variables[0].value == "one"


def test_missing_trigger_or_manual_event_is_rejected(tmp_path):
    store = DefinitionStore(tmp_path, environment=ENV)
    store.save_many(tuple(DefinitionChange(item, None) for item in (VAR, CMD, SCRIPT)))
    with pytest.raises(ValueError):
        prepare_execution(store, "job", "unknown")
    with pytest.raises(ValueError):
        prepare_execution(
            store, "job", "play", context=d.EventContext(d.EventType.SNAPSHOT_INSTALLED, "cat")
        )


def test_automatic_duplication_filters_source_and_result_tags(tmp_path):
    trigger = d.AutomaticTrigger(
        "auto",
        "Auto",
        event=d.EventType.SNAPSHOT_DUPLICATED,
        catalogue_scope=d.CatalogueScope.SELECTED,
        catalogue_id="cat",
        snapshot_ids=("source",),
        snapshot_tags=("ready",),
    )
    script = replace(SCRIPT, nodes=(trigger, SCRIPT.nodes[1]), automatic_enabled=True)
    env = LocalEnvironment(ENV.shell_profiles, {"cat": frozenset({"source"})})
    store = DefinitionStore(tmp_path, environment=env)
    store.save_many(tuple(DefinitionChange(item, None) for item in (VAR, CMD, script)))
    source = d.SnapshotContext("source", "Source")
    result = d.SnapshotContext("result", "Copy", ("ready",))
    event = d.EventContext(d.EventType.SNAPSHOT_DUPLICATED, "cat", result, source)
    assert prepare_execution(store, "job", "auto", context=event).execution.context == event
    with pytest.raises(ValueError, match="tags"):
        prepare_execution(
            store, "job", "auto", context=replace(event, snapshot=replace(result, tags=()))
        )
    with pytest.raises(ValueError, match="snapshot"):
        prepare_execution(
            store, "job", "auto", context=replace(event, source=replace(source, id="other"))
        )


def test_automatic_event_runs_captured_command_and_saves_context(qtbot, tmp_path):
    import shutil

    from snappy.model.script_management.execution_history import ExecutionHistory
    from snappy.model.script_management.execution_service import ExecutionService

    shell = shutil.which("sh")
    if not shell:
        pytest.skip("POSIX shell is unavailable")
    trigger = d.AutomaticTrigger(
        "auto",
        "Auto",
        event=d.EventType.SNAPSHOT_INSTALLED,
        catalogue_scope=d.CatalogueScope.SELECTED,
        catalogue_id="cat",
        snapshot_ids=("source",),
    )
    command = replace(CMD, executable=shell)
    script = replace(SCRIPT, nodes=(trigger, SCRIPT.nodes[1]), automatic_enabled=True)
    env = LocalEnvironment(frozenset({("sh", shell)}), {"cat": frozenset({"source"})})
    (tmp_path / "definitions").mkdir()
    store = DefinitionStore(tmp_path / "definitions", environment=env)
    store.save_many(tuple(DefinitionChange(item, None) for item in (VAR, command, script)))
    context = d.EventContext(
        d.EventType.SNAPSHOT_INSTALLED, "cat", d.SnapshotContext("source", "Source")
    )
    prepared = prepare_execution(store, "job", "auto", context=context)
    root = tmp_path / "execution"
    root.mkdir()
    history = ExecutionHistory(tmp_path / "history.sqlite")
    service = ExecutionService(history, root)
    results = []
    service.finished.connect(lambda run_id, result: results.append(result))
    service.start(prepared)
    qtbot.waitUntil(lambda: bool(results), timeout=5000)
    assert results[0].status == d.ExecutionStatus.SUCCEEDED
    assert "hi" in results[0].results[0].output
    record = history.entries()[0]
    assert record.trigger_id == "auto"
    assert "source" in record.context
