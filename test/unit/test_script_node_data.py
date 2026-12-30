import json
import shutil
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from snappy.core.scripts import domain as d
from snappy.core.scripts.definitions.draft import DefinitionDraft
from snappy.core.scripts.definitions.store import (
    ActionCatalogueOption,
    ActionSnapshotOption,
    DefinitionStore,
    LocalEnvironment,
)
from snappy.core.scripts.editing.nodes import (
    available_outputs,
    parse_expression,
    render_expression,
)
from snappy.core.scripts.editing.session import ScriptEditingSession
from snappy.core.scripts.execution.preparation import PreparedExecution
from snappy.core.scripts.execution.resolution import resolve_action
from snappy.core.scripts.history.store import ExecutionHistory
from snappy.core.scripts.serialization import deserialize_resource, serialize_resource
from snappy.model.scripts.execution import ExecutionService
from snappy.view.scripts.editor.dialog import ScriptEditor
from snappy.view.scripts.nodes.form import ScriptNodeForm

NOW = datetime(2026, 1, 1, tzinfo=UTC)
PROMPT = d.InputNode("source", "Fragola", value_type=d.NodeValueType.NUMBER)
ALERT = d.ShowAlert("alert", "Show result")
LINK = d.DataLink(PROMPT.id, ALERT.id)
REF = d.OutputReference(PROMPT.id, "value")
BINDING = d.FieldBinding(ALERT.id, "message", ("Hai inserito ", REF))


def script(trigger=None):
    return d.Script(
        "script",
        "Fruit",
        "",
        NOW,
        NOW,
        (trigger or d.ManualTrigger("go", "Go"), PROMPT, ALERT),
        data_links=(LINK,),
        field_bindings=(BINDING,),
    )


def test_ports_links_and_bindings_round_trip_in_exchange():
    definition = script()
    data = serialize_resource(d.Exchange(definition))
    document = json.loads(data)
    assert document["schema_version"] == 2
    assert document["resource"]["data"]["data_ports"]["source"]["outputs"] == {"value": "number"}
    assert deserialize_resource(data) == d.Exchange(definition)
    renamed = replace(
        definition, nodes=(definition.nodes[0], replace(PROMPT, name="Lampone"), ALERT)
    )
    assert available_outputs(renamed, ALERT, "message") == {"lampone": REF}
    with pytest.raises(ValueError, match="earlier node"):
        serialize_resource(replace(definition, nodes=(definition.nodes[0], ALERT, PROMPT)))


@pytest.mark.parametrize("start_from_input_port", [False, True])
def test_drag_link_and_enter_expression(qtbot, tmp_path, start_from_input_port, monkeypatch):
    from PySide6.QtCore import Qt

    monkeypatch.setattr("snappy.view.scripts.editor.dialog.choose_three", lambda *args: 2)
    definition = script()
    draft = DefinitionDraft(DefinitionStore(tmp_path))
    editor = ScriptEditor(
        None,
        ScriptEditingSession(
            draft,
            replace(
                definition,
                nodes=(definition.nodes[0], ALERT, PROMPT),
                data_links=(),
                field_bindings=(),
            ),
        ),
    )
    qtbot.addWidget(editor)
    editor.show()
    canvas = editor.canvas
    source = canvas.mapFromScene(canvas.ports[(PROMPT.id, "OUT")])
    target = canvas.mapFromScene(canvas.ports[(ALERT.id, "IN")])
    if start_from_input_port:
        source, target = target, source
    qtbot.mousePress(canvas.viewport(), Qt.MouseButton.LeftButton, pos=source)
    qtbot.mouseMove(canvas.viewport(), target)
    qtbot.mouseRelease(canvas.viewport(), Qt.MouseButton.LeftButton, pos=target)
    assert editor.session.script.data_links == (LINK,)
    assert editor.session.script.nodes[-2:] == (PROMPT, ALERT)
    editor._select_node(ALERT.id)
    form = editor.node_pages.currentWidget()
    button = form.binding_buttons["message"]
    assert button.isVisible()
    form.message.setPlainText("Hai inserito ")
    from PySide6.QtGui import QTextCursor

    form.message.moveCursor(QTextCursor.MoveOperation.End)
    button.menu().actions()[0].trigger()
    assert form.message.toPlainText() == "Hai inserito {{fragola}}"
    assert editor.session.script.field_bindings == (BINDING,)
    assert editor.save()


def test_unlinked_alert_preserves_template_braces_and_unescapes_literal(qtbot):
    from PySide6.QtWidgets import QWidget

    target = d.ShowAlert("alert", "Show message")
    definition = replace(
        script(),
        nodes=(d.ManualTrigger("go", "Go"), target),
        data_links=(),
        field_bindings=(),
    )
    parent = QWidget()
    qtbot.addWidget(parent)
    form = ScriptNodeForm(parent, node=target, script=definition)

    form.message.setPlainText("Deploy {{project.name}}")
    node, bindings, errors = form.draft_values()
    assert node.message == "Deploy {{project.name}}"
    assert bindings == ()
    assert errors == ()

    form.message.setPlainText(r"Deploy \{{project.name}}")
    node, bindings, errors = form.draft_values()
    assert node.message == "Deploy {{project.name}}"
    assert bindings == ()
    assert errors == ()


def test_unlinked_replacement_saves_escaped_template_syntax_without_backslash(qtbot):
    from PySide6.QtWidgets import QWidget

    target = d.ReplaceText("replace", "Replace text")
    definition = replace(
        script(),
        nodes=(d.ManualTrigger("go", "Go"), target),
        data_links=(),
        field_bindings=(),
    )
    parent = QWidget()
    qtbot.addWidget(parent)
    form = ScriptNodeForm(parent, node=target, script=definition)
    file_target, fields = form.file_fields[d.ReplaceText]
    file_target["path"].setText("config.txt")
    fields["find"].setText("old")

    fields["replacement"].setText(r"Use \{{project.name}}")
    node, bindings, errors = form.draft_values()
    assert node.replacement == "Use {{project.name}}"
    assert bindings == ()
    assert errors == ()


def test_linked_alert_escape_is_saved_as_literal(qtbot):
    from PySide6.QtWidgets import QWidget

    definition = replace(script(), field_bindings=())
    target = definition.nodes[-1]
    parent = QWidget()
    qtbot.addWidget(parent)
    form = ScriptNodeForm(parent, node=target, script=definition)
    form.message.setPlainText(r"Deploy \{{project.name}}")

    node, bindings, errors = form.draft_values()
    assert node.message == "Deploy {{project.name}}"
    assert bindings == ()
    assert errors == ()


@pytest.mark.parametrize("automatic", [False, True])
def test_paused_input_releases_worker_and_resumes(qtbot, tmp_path, automatic):
    shell = shutil.which("sh")
    if not shell:
        pytest.skip("POSIX shell is unavailable")
    trigger = d.AutomaticTrigger("go", "Automatic") if automatic else d.ManualTrigger("go", "Go")
    definition = replace(script(trigger), automatic_enabled=automatic)
    context = d.EventContext(trigger.event, "catalogue") if automatic else None
    first, second = "a" * 32, "b" * 32
    execution = d.Execution(first, definition, "go", NOW, context=context)
    command = d.Command("cmd", "Echo", "", NOW, NOW, "printf completed", "sh", shell)
    independent = replace(
        definition,
        id="independent",
        nodes=(d.ManualTrigger("go", "Go"), d.RunCommand("cmd-node", "Echo", command_id="cmd")),
        data_links=(),
        field_bindings=(),
    )
    root = tmp_path / "runs"
    root.mkdir()
    history = ExecutionHistory(tmp_path / "history.sqlite")
    service = ExecutionService(history, root, max_threads=1)
    results, requests, messages = {}, [], []
    service.finished.connect(lambda identity, result: results.update({identity: result}))
    service.input_requested.connect(lambda identity, node: requests.append((identity, node.id)))
    service.alert_requested.connect(lambda identity, node, text: messages.append(text))
    service.start(PreparedExecution(execution, (), ()))
    qtbot.waitUntil(lambda: requests == [(first, "source")])
    service.start(
        PreparedExecution(
            d.Execution(
                second,
                independent,
                "go",
                NOW,
                results=(d.ActionResult("cmd-node", "Echo", d.ActionStatus.WAITING),),
            ),
            (command,),
            (),
        )
    )
    qtbot.waitUntil(lambda: second in results)
    assert results[second].status is d.ExecutionStatus.SUCCEEDED
    service.respond_to_input(first, "source", 42)
    qtbot.waitUntil(lambda: bool(messages))
    assert messages == ["Hai inserito 42"]
    service.acknowledge_alert(first, "alert")
    qtbot.waitUntil(lambda: first in results)
    assert results[first].status is d.ExecutionStatus.SUCCEEDED
    assert all(result.status is d.ActionStatus.COMPLETED for result in results[first].results)
    assert "42" not in next(item for item in history.entries() if item.id == first).results


@pytest.mark.parametrize(
    ("value", "value_type"),
    [
        (17, d.NodeValueType.NUMBER),
        (True, d.NodeValueType.BOOLEAN),
        (False, d.NodeValueType.BOOLEAN),
    ],
)
def test_resolve_action_preserves_native_json_scalar_types(value, value_type):
    source = d.InputNode("source", "Source", value_type=value_type)
    target = d.SetJson("json", "JSON", key="value")
    reference = d.OutputReference(source.id, "value")
    definition = replace(
        script(),
        nodes=(d.ManualTrigger("go", "Go"), source, target),
        data_links=(d.DataLink(source.id, target.id),),
        field_bindings=(d.FieldBinding(target.id, "value", (reference,)),),
    )

    resolved, snapshot = resolve_action(definition, target, {reference: value})

    assert resolved.value == value
    assert type(resolved.value) is type(value)
    assert snapshot is None


def test_resolve_action_limits_repeated_linked_output_expansion(tmp_path, monkeypatch):
    from snappy.core.scripts.execution import output as execution_output
    from snappy.core.scripts.execution import resolution as node_data

    monkeypatch.setattr(node_data, "MAX_LINKED_OUTPUT_BYTES", 5)
    path = tmp_path / "stdout.log"
    path.write_text("abc", encoding="utf-8")
    output = execution_output.FileBackedText(path, "utf-8")
    command = d.RunCommand("command", "Command")
    alert = d.ShowAlert("alert", "Alert")
    reference = d.OutputReference(command.id, "output")
    definition = replace(
        script(),
        nodes=(d.ManualTrigger("go", "Go"), command, alert),
        data_links=(d.DataLink(command.id, alert.id),),
        field_bindings=(d.FieldBinding(alert.id, "message", (reference, reference)),),
    )
    read_log_chunk = execution_output.read_log_chunk
    reads = []

    def observe_read(*args):
        reads.append(args)
        return read_log_chunk(*args)

    monkeypatch.setattr(execution_output, "read_log_chunk", observe_read)

    with pytest.raises(ValueError, match="8 MiB in-memory limit"):
        node_data.resolve_action(definition, alert, {reference: output})

    assert len(reads) == 2  # one data chunk and the end-of-file check


def test_resolve_action_limits_distinct_linked_outputs_per_action(tmp_path, monkeypatch):
    from snappy.core.scripts.execution import output as execution_output
    from snappy.core.scripts.execution import resolution as node_data

    monkeypatch.setattr(node_data, "MAX_LINKED_OUTPUT_BYTES", 5)
    first_path = tmp_path / "first.log"
    second_path = tmp_path / "second.log"
    first_path.write_text("abc", encoding="utf-8")
    second_path.write_text("def", encoding="utf-8")
    first_command = d.RunCommand("first", "First")
    second_command = d.RunCommand("second", "Second")
    alert = d.ShowAlert("alert", "Alert")
    first_reference = d.OutputReference(first_command.id, "output")
    second_reference = d.OutputReference(second_command.id, "output")
    definition = replace(
        script(),
        nodes=(d.ManualTrigger("go", "Go"), first_command, second_command, alert),
        data_links=(
            d.DataLink(first_command.id, alert.id),
            d.DataLink(second_command.id, alert.id),
        ),
        field_bindings=(d.FieldBinding(alert.id, "message", (first_reference, second_reference)),),
    )
    reads = []
    read_log_chunk = execution_output.read_log_chunk

    def observe_read(path, *args):
        reads.append(path)
        return read_log_chunk(path, *args)

    monkeypatch.setattr(execution_output, "read_log_chunk", observe_read)

    with pytest.raises(ValueError, match="8 MiB in-memory limit"):
        node_data.resolve_action(
            definition,
            alert,
            {
                first_reference: execution_output.FileBackedText(first_path, "utf-8"),
                second_reference: execution_output.FileBackedText(second_path, "utf-8"),
            },
        )

    assert reads == [first_path, first_path]


def test_import_remaps_missing_snapshot_and_preserves_links(qtbot, tmp_path, monkeypatch):
    from snappy.controller.scripts import editor, workspace

    store = DefinitionStore(tmp_path)
    store.environment = LocalEnvironment(
        frozenset(),
        {"local": frozenset({"available"})},
        (
            ActionCatalogueOption(
                "local", "Local", (ActionSnapshotOption("available", "Snapshot"),)
            ),
        ),
    )
    service = ExecutionService(ExecutionHistory(store.history_path), store.execution_dir)
    controller = workspace.ScriptWorkspaceController(store, service.history, service)
    qtbot.addWidget(controller.view)
    backup = d.CreateBackup("backup", "Backup", catalogue_id="remote", snapshot_id="missing")
    install = d.InstallSnapshot("install", "Install", catalogue_id="remote", snapshot_id="missing")
    definition = script()
    definition = replace(definition, nodes=(*definition.nodes, backup, install))
    assert deserialize_resource(serialize_resource(definition)) == definition
    monkeypatch.setattr(editor, "choose_item", lambda parent, title, labels: labels[0])
    actual = controller.editor._remap_template_snapshots(definition)
    assert all(node.snapshot_id == "available" for node in actual.nodes[-2:])
    assert all(node.catalogue_id == "local" for node in actual.nodes[-2:])
    assert actual.data_links == definition.data_links
    assert actual.field_bindings == definition.field_bindings
    monkeypatch.setattr(editor, "choose_item", lambda *args: None)
    assert controller.editor._remap_template_snapshots(definition) is None


def test_stopping_queued_input_keeps_the_visible_dialog(qtbot, tmp_path):
    from PySide6.QtWidgets import QWidget

    from snappy.view.scripts.execution.interactions import ScriptInteractions

    root = tmp_path / "runs"
    root.mkdir()
    history = ExecutionHistory(tmp_path / "history.sqlite")
    service = ExecutionService(history, root, max_threads=1)
    view = QWidget()
    qtbot.addWidget(view)
    view.show()
    interactions = ScriptInteractions(service, view, lambda: ())
    definition = script()
    first, second = "a" * 32, "b" * 32
    service.start(PreparedExecution(d.Execution(first, definition, "go", NOW), (), ()))
    qtbot.waitUntil(lambda: interactions.current is not None)
    service.start(PreparedExecution(d.Execution(second, definition, "go", NOW), (), ()))
    qtbot.waitUntil(lambda: len(interactions.pending) == 1)
    assert service.stop(second)
    assert not interactions.pending
    assert interactions.current[0] == first
    interactions.current[1].reject()
    qtbot.waitUntil(lambda: not service.active_ids())
    assert interactions.current is None
    assert {item.status for item in history.entries()} == {"cancelled"}


@pytest.mark.parametrize(
    ("target", "field", "value_type"),
    [
        (d.CreateBackup("backup", "Backup"), "snapshot", d.NodeValueType.SNAPSHOT),
        (
            d.ReplaceRegex("regex", "Regex", pattern="test"),
            "first_only",
            d.NodeValueType.BOOLEAN,
        ),
        (d.ReplaceText("replace", "Replace", find="test"), "path", d.NodeValueType.PATH),
        (d.SetJson("json", "JSON", key="test"), "value", d.NodeValueType.NUMBER),
    ],
)
def test_typed_input_picker_is_in_the_node_panel(qtbot, target, field, value_type):
    from PySide6.QtWidgets import QWidget

    source = d.InputNode("source", "Selected value", value_type=value_type)
    definition = replace(
        script(),
        nodes=(d.ManualTrigger("go", "Go"), source, target),
        data_links=(d.DataLink(source.id, target.id),),
        field_bindings=(),
    )
    parent = QWidget()
    qtbot.addWidget(parent)
    parent.show()
    form = ScriptNodeForm(parent, node=target, script=definition)
    qtbot.addWidget(form)
    form.show()
    button = form.binding_buttons[field]
    assert button.isVisible()
    button.menu().actions()[0].trigger()
    assert form.bindings() == (
        d.FieldBinding(target.id, field, (d.OutputReference(source.id, "value"),)),
    )
    if value_type is not d.NodeValueType.PATH and "path" in form.binding_buttons:
        assert not form.binding_buttons["path"].isVisible()


@pytest.mark.parametrize("stop_after_launch", [False, True])
def test_install_action_waits_for_catalogue_completion(qtbot, tmp_path, stop_after_launch):
    root = tmp_path / "runs"
    root.mkdir()
    service = ExecutionService(ExecutionHistory(tmp_path / "history.sqlite"), root)
    node = d.InstallSnapshot("install", "Install", catalogue_id="catalogue", snapshot_id="snapshot")
    definition = replace(
        script(), nodes=(d.ManualTrigger("go", "Go"), node), data_links=(), field_bindings=()
    )
    requests, results = [], []
    service.install_snapshot = lambda action, done, active, chain: requests.append(
        (action, done, active)
    )
    service.finished.connect(lambda _, execution: results.append(execution))
    run_id = "a" * 32
    execution = d.Execution(
        run_id,
        definition,
        "go",
        NOW,
        results=(d.ActionResult(node.id, node.name, d.ActionStatus.WAITING),),
    )
    service.start(PreparedExecution(execution, (), ()))
    qtbot.waitUntil(lambda: bool(requests))
    action, done, active = requests[0]
    assert action is node
    assert active()
    assert not results
    assert json.loads(service.history.entries()[0].results)[0]["status"] == "running"
    if stop_after_launch:
        assert service.stop(run_id)
        assert not active()
    done(None)
    qtbot.waitUntil(lambda: bool(results))
    outcome = d.ExecutionStatus.CANCELLED if stop_after_launch else d.ExecutionStatus.SUCCEEDED
    assert results[0].status is outcome
    assert results[0].results[0].status is d.ActionStatus.COMPLETED


@pytest.mark.parametrize("slash_count", [1, 2, 3, 4])
def test_rendered_link_round_trips_backslashes_before_reference(slash_count):
    literal = "C:\\build" + "\\" * slash_count
    binding = d.FieldBinding(ALERT.id, "message", (literal, REF))
    names = {REF: "fragola.value"}
    options = {"fragola.value": REF}

    rendered = render_expression(binding, names)

    assert parse_expression(rendered, options) == binding.parts


@pytest.mark.parametrize("slash_count", [1, 2, 3, 4])
def test_rendered_literal_braces_round_trip_backslashes(slash_count):
    literal = "\\" * slash_count + "{{project.name}}"
    binding = d.FieldBinding(ALERT.id, "message", (literal, REF))
    names = {REF: "fragola.value"}
    options = {"fragola.value": REF}

    rendered = render_expression(binding, names)

    assert parse_expression(rendered, options) == binding.parts


def test_consecutive_rendered_references_and_literal_escape_round_trip():
    second = d.OutputReference("second", "output")
    binding = d.FieldBinding(ALERT.id, "message", (REF, " then ", second))
    names = {REF: "first.value", second: "second.output"}
    options = {name: reference for reference, name in names.items()}

    rendered = render_expression(binding, names)

    assert parse_expression(rendered, options) == binding.parts
    assert parse_expression(r"literal \{{first.value}}", options) == ("literal {{first.value}}",)


def test_node_form_keeps_windows_path_before_link_when_saved(qtbot):
    from PySide6.QtWidgets import QWidget

    binding = d.FieldBinding(ALERT.id, "message", ("C:\\build\\", REF))
    definition = replace(script(), field_bindings=(binding,))
    parent = QWidget()
    qtbot.addWidget(parent)
    form = ScriptNodeForm(parent, node=ALERT, script=definition)

    node, bindings, errors = form.draft_values()

    assert node.message == ""
    assert bindings == (binding,)
    assert errors == ()
    assert form.message.toPlainText() == r"C:\build\\{{fragola}}"
