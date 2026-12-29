import shutil
from datetime import UTC, datetime
from pathlib import Path

import pytest

from snappy.controller.scripts import recovery as recovery_controller
from snappy.controller.scripts import workspace as script_workspace
from snappy.controller.scripts.workspace import ScriptWorkspaceController
from snappy.core.scripts import domain as d
from snappy.core.scripts.definitions.store import (
    DefinitionChange,
    DefinitionStore,
    LocalEnvironment,
)
from snappy.core.scripts.execution.preparation import prepare_execution
from snappy.core.scripts.history.store import ExecutionHistory
from snappy.model.scripts.execution import ExecutionService


def setup_workspace(tmp_path):
    shell = shutil.which("sh")
    if not shell:
        pytest.skip("POSIX shell is unavailable")
    definitions = tmp_path / "data"
    definitions.mkdir()
    environment = LocalEnvironment(frozenset({("sh", shell)}), {})
    store = DefinitionStore(definitions, environment=environment)
    now = datetime.now(UTC)
    command = d.Command("cmd", "Echo", "Ada", now, now, "printf hello", "sh", shell)
    script = d.Script(
        "job",
        "Job",
        "Ada",
        now,
        now,
        (d.ManualTrigger("play", "Play"), d.RunCommand("node", "Echo", command_id="cmd")),
    )
    store.save_many(tuple(DefinitionChange(item, None) for item in (command, script)))
    history = ExecutionHistory(store.history_path)
    service = ExecutionService(history, store.execution_dir)
    return store, history, service


def register_previous_tree(history, tmp_path):
    from snappy.core.scripts.recovery.tree_versions import (
        register_retained_tree_versions,
        retained_tree_versions,
    )

    destination = tmp_path / "destination"
    destination.mkdir()
    stage = destination / ".snappy-copy-recovery"
    stage.mkdir()
    recovery = stage / "previous"
    recovery.mkdir()
    (recovery / "state.json").write_text("old", encoding="utf-8")
    replacement = stage / "replacement"
    replacement.mkdir()
    (replacement / "state.json").write_text("new", encoding="utf-8")
    stage_info = stage.lstat()
    destination_info = destination.lstat()
    recovery_info = recovery.lstat()
    replacement_info = replacement.lstat()
    transaction = "tree-publication-" + "b" * 32
    register_retained_tree_versions(
        history.locks,
        history.locks / f"{transaction}.json",
        stage,
        {
            "kind": "copy",
            "stage_identity": [stage_info.st_dev, stage_info.st_ino],
            "parent": [destination_info.st_dev, destination_info.st_ino],
            "retained_at": datetime.now(UTC).isoformat(),
            "entries": [
                [
                    "app",
                    [recovery_info.st_dev, recovery_info.st_ino],
                    [replacement_info.st_dev, replacement_info.st_ino],
                ]
            ],
        },
    )
    [version] = retained_tree_versions(history.locks)
    return version


def test_workspace_plays_and_dismisses_finished_run(qtbot, tmp_path):
    store, history, service = setup_workspace(tmp_path)
    controller = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(controller.view)
    errors = []
    controller._error = errors.append
    qtbot.waitUntil(lambda: len(controller.view.cards) == 1, timeout=5000)
    next(iter(controller.view.cards.values())).play_button.click()
    qtbot.waitUntil(
        lambda: bool(history.entries()) and history.entries()[0].status == "succeeded", timeout=8000
    )
    run_id = history.entries()[0].id
    controller.detail(run_id)
    dialog = controller.view.history_dialog
    qtbot.waitUntil(lambda: dialog.selected_id() == run_id or bool(errors), timeout=5000)
    assert not errors, [repr(error) for error in errors]
    qtbot.waitUntil(lambda: dialog.dismiss.isVisible(), timeout=5000)
    qtbot.waitUntil(lambda: "play" in dialog._sections, timeout=5000)
    assert dialog._sections["play"][0].status == "triggered"
    assert dialog._sections["node"][0].status == "completed"
    assert "hello" in dialog._sections["node"][0].output
    dialog.dismiss.click()
    qtbot.waitUntil(lambda: not history.entries(), timeout=5000)
    qtbot.waitUntil(lambda: controller.view.history_dialog.run_list.count() == 0, timeout=5000)
    assert not errors
    controller.pool.waitForDone(5000)
    service.pool.pool.waitForDone(5000)


def test_removal_barrier_prevents_new_execution(qtbot, tmp_path):
    store, _, service = setup_workspace(tmp_path)
    prepared = prepare_execution(store, "job", "play")
    assert service.block_script("job")
    with pytest.raises(ValueError, match="being removed"):
        service.start(prepared)
    service.unblock_script("job")
    results = []
    service.finished.connect(lambda run_id, result: results.append(result))
    service.start(prepared)
    assert not service.block_script("job")
    qtbot.waitUntil(lambda: bool(results), timeout=5000)
    service.pool.pool.waitForDone(5000)


def test_workspace_removes_published_script(qtbot, tmp_path, monkeypatch):
    store, history, service = setup_workspace(tmp_path)
    controller = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(controller.view)
    qtbot.waitUntil(lambda: len(controller.view.cards) == 1, timeout=5000)
    monkeypatch.setattr(script_workspace, "confirm", lambda *args: True)
    next(iter(controller.view.cards.values())).remove_action.trigger()
    qtbot.waitUntil(lambda: len(controller.view.cards) == 0, timeout=5000)
    assert not service.active_ids()
    controller.pool.waitForDone(5000)


def test_preparing_launch_blocks_script_removal(qtbot, tmp_path, monkeypatch):
    from threading import Event

    store, history, service = setup_workspace(tmp_path)
    controller = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(controller.view)
    qtbot.waitUntil(lambda: len(controller.view.cards) == 1, timeout=5000)
    started, release = Event(), Event()
    original_snapshot = store.snapshot

    def delayed_snapshot():
        started.set()
        release.wait(5)
        return original_snapshot()

    monkeypatch.setattr(store, "snapshot", delayed_snapshot)
    errors = []
    monkeypatch.setattr(controller, "_error", errors.append)
    controller.play("job")
    try:
        qtbot.waitUntil(started.is_set, timeout=5000)
        assert controller.has_active_work()
        controller.remove("job")
        assert errors and "active" in errors[0].lower()
    finally:
        release.set()
    qtbot.waitUntil(
        lambda: bool(history.entries()) and history.entries()[0].status == "succeeded", timeout=8000
    )
    controller.pool.waitForDone(5000)
    service.pool.pool.waitForDone(5000)


def test_script_export_uses_sharing_dialog_and_writes_json(qtbot, tmp_path, monkeypatch):
    from snappy.controller.scripts import exchange as script_workspace
    from snappy.core.scripts.exchange.files import preview_exchange
    from snappy.view.scripts.definitions.exchange import ExchangeOptionsDialog

    store, history, service = setup_workspace(tmp_path)
    controller = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(controller.view)
    qtbot.waitUntil(lambda: len(controller.view.cards) == 1, timeout=5000)
    target = tmp_path / "shared.json"
    monkeypatch.setattr(ExchangeOptionsDialog, "exec", lambda self: True)
    monkeypatch.setattr(script_workspace, "choose_item", lambda parent, title, choices: choices[0])
    monkeypatch.setattr(
        script_workspace.QFileDialog, "getSaveFileName", lambda *args, **kwargs: (str(target), "")
    )
    messages = []
    monkeypatch.setattr(script_workspace, "show_message", lambda *args: messages.append(args))
    qtbot.waitUntil(lambda: len(controller.view.cards) == 1, timeout=5000)
    next(iter(controller.view.cards.values())).export_action.trigger()
    qtbot.waitUntil(lambda: target.exists() and bool(messages), timeout=5000)
    assert preview_exchange(target).exchange.resource.id == "job"
    controller.pool.waitForDone(5000)
    service.pool.pool.waitForDone(5000)


def test_command_export_from_definition_manager(qtbot, tmp_path, monkeypatch):
    from snappy.controller.scripts import exchange as script_workspace
    from snappy.core.scripts.definitions.draft import DefinitionDraft
    from snappy.core.scripts.definitions.store import DefinitionKind
    from snappy.core.scripts.exchange.files import preview_exchange
    from snappy.view.scripts.definitions.exchange import ExchangeOptionsDialog
    from snappy.view.scripts.definitions.manager import DefinitionManagerDialog

    store, history, service = setup_workspace(tmp_path)
    controller = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(controller.view)
    manager = DefinitionManagerDialog(
        controller.view, DefinitionDraft(store), DefinitionKind.COMMAND
    )
    qtbot.addWidget(manager)
    manager.export_requested.connect(
        lambda key: controller.exchange.export_definition(key, manager)
    )
    target = tmp_path / "command.json"
    monkeypatch.setattr(ExchangeOptionsDialog, "exec", lambda self: True)
    monkeypatch.setattr(script_workspace, "choose_item", lambda parent, title, choices: choices[0])
    monkeypatch.setattr(
        script_workspace.QFileDialog, "getSaveFileName", lambda *args, **kwargs: (str(target), "")
    )
    messages = []
    monkeypatch.setattr(script_workspace, "show_message", lambda *args: messages.append(args))
    key = next(iter(manager._resources()))
    assert manager._can_export(key)
    manager._export_key(key)
    qtbot.waitUntil(lambda: target.exists() and bool(messages), timeout=5000)
    assert preview_exchange(target).exchange.resource.id == "cmd"
    manager.draft.put(manager._resources()[key])
    manager._refresh()
    assert not manager._can_export(key)
    controller.pool.waitForDone(5000)
    service.pool.pool.waitForDone(5000)


def test_script_import_opens_unsaved_editor_with_automation_off(qtbot, tmp_path, monkeypatch):
    from dataclasses import replace

    from snappy.controller.scripts import exchange as script_workspace
    from snappy.core.scripts.serialization import serialize_resource
    from snappy.view.scripts.definitions.dependencies import DependencyReviewDialog

    store, history, service = setup_workspace(tmp_path)
    controller = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(controller.view)
    original = next(
        item.definition
        for item in store.snapshot().definitions.values()
        if isinstance(item.definition, d.Script)
    )
    path = tmp_path / "import.json"
    path.write_bytes(serialize_resource(replace(original, id="imported", automatic_enabled=True)))
    monkeypatch.setattr(
        script_workspace.QFileDialog, "getOpenFileName", lambda *args, **kwargs: (str(path), "")
    )
    monkeypatch.setattr(script_workspace, "confirm", lambda *args: True)
    monkeypatch.setattr(DependencyReviewDialog, "exec", lambda self: True)
    sessions = []
    monkeypatch.setattr(controller, "_show_editor", sessions.append)
    controller.view.import_action.trigger()
    qtbot.waitUntil(lambda: bool(sessions), timeout=5000)
    assert sessions[0].script.id == "imported"
    assert not sessions[0].script.automatic_enabled
    assert sessions[0].dirty
    assert len(store.snapshot().definitions) == 2
    sessions[0].save()
    assert len(store.snapshot().definitions) == 3
    assert not history.entries() and not service.active_details()
    controller.pool.waitForDone(5000)
    service.pool.pool.waitForDone(5000)


def test_repository_template_opens_independent_inactive_draft(qtbot, tmp_path, monkeypatch):
    from pylizlib.core.os.git import resolve_git

    from snappy.controller.scripts import editor as script_workspace
    from snappy.core.scripts.repositories.checkout import RepositoryCheckout
    from snappy.core.scripts.repositories.edits import RepositoryEdit, RepositoryEdits
    from snappy.core.scripts.repositories.operations import RepositoryOperations
    from snappy.view.scripts.definitions.dependencies import DependencyReviewDialog
    from test.unit.test_script_definitions import REPO

    store, history, service = setup_workspace(tmp_path)
    controller = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(controller.view)
    source = next(
        item.definition
        for item in store.snapshot().definitions.values()
        if isinstance(item.definition, d.Script)
    )
    checkout = RepositoryCheckout(store.repositories_dir, resolve_git()).create(REPO)
    edits = RepositoryEdits(
        RepositoryOperations(store.repositories_dir, checkout.identity, resolve_git())
    )
    edits.save((RepositoryEdit("scripts/template.json", None, source),))
    monkeypatch.setattr(script_workspace, "choose_item", lambda parent, title, choices: choices[0])
    monkeypatch.setattr(DependencyReviewDialog, "exec", lambda self: True)
    sessions = []
    monkeypatch.setattr(controller, "_show_editor", sessions.append)
    controller.view.create_button.menu().actions()[1].trigger()
    qtbot.waitUntil(lambda: bool(sessions), timeout=5000)
    assert sessions[0].script.id != source.id
    assert not sessions[0].script.automatic_enabled
    assert sessions[0].script.provenance.repository == checkout.identity
    assert len(store.snapshot().definitions) == 2
    sessions[0].save()
    assert len(store.snapshot().definitions) == 3
    assert not history.entries() and not service.active_details()
    controller.pool.waitForDone(5000)
    service.pool.pool.waitForDone(5000)


def test_variable_import_stays_in_draft_until_confirmed(qtbot, tmp_path, monkeypatch):
    from snappy.controller.scripts import exchange as script_workspace
    from snappy.core.scripts.definitions.draft import DefinitionDraft
    from snappy.core.scripts.definitions.store import DefinitionKind
    from snappy.core.scripts.serialization import serialize_resource
    from snappy.view.scripts.definitions.manager import DefinitionManagerDialog
    from snappy.view.scripts.definitions.variable import VariableDefinitionEditor
    from test.unit.test_script_definitions import VAR

    store, history, service = setup_workspace(tmp_path)
    controller = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(controller.view)
    manager = DefinitionManagerDialog(
        controller.view, DefinitionDraft(store), DefinitionKind.VARIABLE
    )
    qtbot.addWidget(manager)
    manager.import_requested.connect(lambda: controller.exchange.import_definition(manager))
    path = tmp_path / "variable.json"
    path.write_bytes(serialize_resource(VAR))
    monkeypatch.setattr(
        script_workspace.QFileDialog, "getOpenFileName", lambda *args, **kwargs: (str(path), "")
    )
    monkeypatch.setattr(script_workspace, "choose_item", lambda parent, title, choices: choices[0])
    monkeypatch.setattr(script_workspace, "confirm", lambda *args: True)
    monkeypatch.setattr(VariableDefinitionEditor, "exec", lambda self: True)
    manager.import_button.click()
    qtbot.waitUntil(lambda: bool(manager.draft.changes), timeout=5000)
    assert len(store.snapshot().definitions) == 2
    assert manager.validate()
    assert len(store.snapshot().definitions) == 3
    controller.pool.waitForDone(5000)
    service.pool.pool.waitForDone(5000)


def test_script_export_to_repository_publishes_separate_file(qtbot, tmp_path, monkeypatch):
    from pylizlib.core.os.git import resolve_git

    from snappy.controller.scripts import exchange as script_workspace
    from snappy.core.scripts.repositories.checkout import RepositoryCheckout
    from snappy.core.scripts.repositories.edits import RepositoryEdits
    from snappy.core.scripts.repositories.operations import RepositoryOperations
    from snappy.view.scripts.definitions.exchange import ExchangeOptionsDialog
    from test.unit.test_script_definitions import REPO

    store, history, service = setup_workspace(tmp_path)
    controller = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(controller.view)
    checkout = RepositoryCheckout(store.repositories_dir, resolve_git()).create(REPO)
    edits = RepositoryEdits(
        RepositoryOperations(store.repositories_dir, checkout.identity, resolve_git())
    )
    qtbot.waitUntil(lambda: len(controller.view.cards) == 1, timeout=5000)
    monkeypatch.setattr(ExchangeOptionsDialog, "exec", lambda self: True)
    monkeypatch.setattr(
        script_workspace,
        "choose_item",
        lambda parent, title, choices: choices[1] if len(choices) == 2 else choices[0],
    )
    confirmations = []
    monkeypatch.setattr(
        script_workspace, "confirm", lambda *args: confirmations.append(args) or True
    )
    messages = []
    monkeypatch.setattr(script_workspace, "show_message", lambda *args: messages.append(args))
    next(iter(controller.view.cards.values())).export_action.trigger()
    qtbot.waitUntil(lambda: bool(messages), timeout=10000)
    content = edits.inspect().content
    assert len(content.scripts) == 1 and content.scripts[0].id == "job"
    assert confirmations and "scripts/" in confirmations[0][2]
    assert "Missing references:" in confirmations[0][2] and "cmd" in confirmations[0][2]
    assert content.missing
    controller.pool.waitForDone(5000)
    service.pool.pool.waitForDone(5000)


@pytest.mark.parametrize("resolution", ["Create copy", "Replace", "Cancel"])
def test_script_repository_collision_requires_explicit_review(
    qtbot, tmp_path, monkeypatch, resolution
):
    from dataclasses import replace

    from pylizlib.core.os.git import resolve_git

    from snappy.controller.scripts import exchange as script_workspace
    from snappy.core.scripts.definitions.store import DefinitionKey, DefinitionKind
    from snappy.core.scripts.repositories.checkout import RepositoryCheckout
    from snappy.core.scripts.repositories.edits import RepositoryEdit, RepositoryEdits
    from snappy.core.scripts.repositories.operations import RepositoryOperations
    from snappy.view.scripts.definitions.exchange import ExchangeOptionsDialog
    from test.unit.test_script_definitions import REPO

    store, history, service = setup_workspace(tmp_path)
    controller = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(controller.view)
    checkout = RepositoryCheckout(store.repositories_dir, resolve_git()).create(REPO)
    repository = RepositoryEdits(
        RepositoryOperations(store.repositories_dir, checkout.identity, resolve_git())
    )
    source = store.snapshot().definitions[DefinitionKey(DefinitionKind.SCRIPT, "job")].definition
    saved = replace(source, description="Published copy")
    initial = repository.inspect()
    repository.save((RepositoryEdit("scripts/saved.json", None, saved),), expected_snapshot=initial)
    before = repository.inspect()

    monkeypatch.setattr(ExchangeOptionsDialog, "exec", lambda self: True)
    monkeypatch.setattr(
        script_workspace,
        "choose_item",
        lambda parent, title, labels: labels[-1] if title == "Export destination" else labels[0],
    )
    chosen = []
    monkeypatch.setattr(
        script_workspace,
        "choose_detailed_item",
        lambda *args: chosen.append(args[2]) or resolution,
    )
    confirmations = []
    monkeypatch.setattr(
        script_workspace, "confirm", lambda *args: confirmations.append(args) or True
    )
    messages = []
    monkeypatch.setattr(script_workspace, "show_message", lambda *args: messages.append(args))
    qtbot.waitUntil(lambda: len(controller.view.cards) == 1, timeout=5000)
    next(iter(controller.view.cards.values())).export_action.trigger()
    qtbot.waitUntil(lambda: bool(chosen), timeout=5000)
    if resolution != "Cancel":
        qtbot.waitUntil(lambda: bool(messages), timeout=10000)
    controller.pool.waitForDone(5000)

    content = repository.inspect().content
    if resolution == "Create copy":
        assert len(content.scripts) == 2
        assert (
            next(item for item in content.scripts if item.id == "job").description
            == "Published copy"
        )
        assert len(confirmations) == 1
        assert "scripts/" in confirmations[0][2]
    elif resolution == "Replace":
        assert len(content.scripts) == 1
        assert content.scripts[0].description == source.description
        assert [item[1] for item in confirmations] == [
            "Confirm replacement",
            "Export to repository",
        ]
        assert "description" in confirmations[0][2]
    else:
        assert repository.inspect() == before
        assert not confirmations
    service.pool.pool.waitForDone(5000)


def test_variable_import_from_repository_rechecks_source(qtbot, tmp_path, monkeypatch):
    from pylizlib.core.os.git import resolve_git

    from snappy.controller.scripts import exchange as script_workspace
    from snappy.core.scripts.definitions.draft import DefinitionDraft
    from snappy.core.scripts.definitions.store import DefinitionKind
    from snappy.core.scripts.repositories.checkout import RepositoryCheckout
    from snappy.core.scripts.repositories.edits import RepositoryEdit, RepositoryEdits
    from snappy.core.scripts.repositories.operations import RepositoryOperations
    from snappy.view.scripts.definitions.manager import DefinitionManagerDialog
    from snappy.view.scripts.definitions.variable import VariableDefinitionEditor
    from test.unit.test_script_definitions import REPO, VAR

    store, history, service = setup_workspace(tmp_path)
    controller = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(controller.view)
    checkout = RepositoryCheckout(store.repositories_dir, resolve_git()).create(REPO)
    edits = RepositoryEdits(
        RepositoryOperations(store.repositories_dir, checkout.identity, resolve_git())
    )
    edits.save((RepositoryEdit("variables/shared.json", None, VAR),))
    manager = DefinitionManagerDialog(
        controller.view, DefinitionDraft(store), DefinitionKind.VARIABLE
    )
    qtbot.addWidget(manager)
    manager.import_requested.connect(lambda: controller.exchange.import_definition(manager))
    monkeypatch.setattr(
        script_workspace,
        "choose_item",
        lambda parent, title, choices: choices[1] if title == "Import source" else choices[0],
    )
    monkeypatch.setattr(script_workspace, "confirm", lambda *args: True)
    monkeypatch.setattr(VariableDefinitionEditor, "exec", lambda self: True)
    manager.import_button.click()
    qtbot.waitUntil(lambda: bool(manager.draft.changes), timeout=5000)
    snapshot = edits.inspect()
    metadata = next(item for item in snapshot.files if item.path == "repo.json")
    from dataclasses import replace

    edits.save((RepositoryEdit("repo.json", metadata.revision, replace(REPO, name="Changed")),))
    assert not manager.validate()
    assert len(store.snapshot().definitions) == 2
    controller.pool.waitForDone(5000)
    service.pool.pool.waitForDone(5000)


def test_export_does_not_replace_destination_changed_during_confirmation(
    qtbot, tmp_path, monkeypatch
):
    from snappy.controller.scripts import exchange as script_workspace
    from snappy.view.scripts.definitions.exchange import ExchangeOptionsDialog

    store, history, service = setup_workspace(tmp_path)
    controller = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(controller.view)
    qtbot.waitUntil(lambda: len(controller.view.cards) == 1, timeout=5000)
    target = tmp_path / "existing.json"
    target.write_text("original")
    monkeypatch.setattr(ExchangeOptionsDialog, "exec", lambda self: True)
    monkeypatch.setattr(script_workspace, "choose_item", lambda parent, title, choices: choices[0])
    monkeypatch.setattr(
        script_workspace.QFileDialog, "getSaveFileName", lambda *args, **kwargs: (str(target), "")
    )

    def confirm_changed(*args):
        target.write_text("another process changed this")
        return True

    errors = []
    monkeypatch.setattr(script_workspace, "confirm", confirm_changed)
    monkeypatch.setattr(controller, "_error", errors.append)
    next(iter(controller.view.cards.values())).export_action.trigger()
    qtbot.waitUntil(lambda: bool(errors), timeout=5000)
    assert "changed after confirmation" in str(errors[0])
    assert target.read_text() == "another process changed this"
    controller.pool.waitForDone(5000)
    service.pool.pool.waitForDone(5000)


def test_cancel_import_file_picker_leaves_definitions_unchanged(qtbot, tmp_path, monkeypatch):
    from snappy.controller.scripts import exchange as script_workspace

    store, history, service = setup_workspace(tmp_path)
    controller = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(controller.view)
    before = store.snapshot()
    monkeypatch.setattr(
        script_workspace.QFileDialog, "getOpenFileName", lambda *args, **kwargs: ("", "")
    )
    controller.view.import_action.trigger()
    assert store.snapshot() == before
    assert not controller._editors
    controller.pool.waitForDone(5000)
    service.pool.pool.waitForDone(5000)


def test_cancel_export_options_creates_no_file(qtbot, tmp_path, monkeypatch):
    from snappy.view.scripts.definitions.exchange import ExchangeOptionsDialog

    store, history, service = setup_workspace(tmp_path)
    controller = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(controller.view)
    qtbot.waitUntil(lambda: len(controller.view.cards) == 1, timeout=5000)
    before = store.snapshot()
    opened = []
    monkeypatch.setattr(ExchangeOptionsDialog, "exec", lambda self: opened.append(True) or False)
    next(iter(controller.view.cards.values())).export_action.trigger()
    qtbot.waitUntil(lambda: bool(opened), timeout=5000)
    assert store.snapshot() == before
    assert not list(tmp_path.glob("*.json"))
    controller.pool.waitForDone(5000)
    service.pool.pool.waitForDone(5000)


@pytest.mark.parametrize("cancel_at", ["repository", "template", "dependencies"])
def test_cancel_template_selection_never_publishes(qtbot, tmp_path, monkeypatch, cancel_at):
    from pylizlib.core.os.git import resolve_git

    from snappy.controller.scripts import editor as script_workspace
    from snappy.core.scripts.repositories.checkout import RepositoryCheckout
    from snappy.core.scripts.repositories.edits import RepositoryEdit, RepositoryEdits
    from snappy.core.scripts.repositories.operations import RepositoryOperations
    from snappy.view.scripts.definitions.dependencies import DependencyReviewDialog
    from test.unit.test_script_definitions import REPO

    store, history, service = setup_workspace(tmp_path)
    controller = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(controller.view)
    source = next(
        item.definition
        for item in store.snapshot().definitions.values()
        if isinstance(item.definition, d.Script)
    )
    checkout = RepositoryCheckout(store.repositories_dir, resolve_git()).create(REPO)
    edits = RepositoryEdits(
        RepositoryOperations(store.repositories_dir, checkout.identity, resolve_git())
    )
    edits.save((RepositoryEdit("scripts/template.json", None, source),))
    before = store.snapshot()
    choices = []

    def select(parent, title, labels):
        choices.append(title)
        if (cancel_at == "repository" and len(choices) == 1) or (
            cancel_at == "template" and len(choices) == 2
        ):
            return None
        return labels[0]

    reviewed = []
    monkeypatch.setattr(script_workspace, "choose_item", select)
    monkeypatch.setattr(DependencyReviewDialog, "exec", lambda self: reviewed.append(True) or False)
    sessions = []
    monkeypatch.setattr(controller, "_show_editor", sessions.append)
    controller.view.create_button.menu().actions()[1].trigger()
    qtbot.waitUntil(
        lambda: (
            len(choices) >= (1 if cancel_at == "repository" else 2)
            and (cancel_at != "dependencies" or bool(reviewed))
        ),
        timeout=5000,
    )
    assert not sessions
    assert store.snapshot() == before
    controller.pool.waitForDone(5000)
    service.pool.pool.waitForDone(5000)


def test_cancel_script_dependency_review_leaves_store_unchanged(qtbot, tmp_path, monkeypatch):
    from dataclasses import replace

    from snappy.controller.scripts import exchange as script_workspace
    from snappy.core.scripts.serialization import serialize_resource
    from snappy.view.scripts.definitions.dependencies import DependencyReviewDialog

    store, history, service = setup_workspace(tmp_path)
    controller = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(controller.view)
    before = store.snapshot()
    source = next(
        item.definition
        for item in before.definitions.values()
        if isinstance(item.definition, d.Script)
    )
    path = tmp_path / "import.json"
    path.write_bytes(serialize_resource(replace(source, id="new-import")))
    monkeypatch.setattr(
        script_workspace.QFileDialog, "getOpenFileName", lambda *args, **kwargs: (str(path), "")
    )
    opened = []
    monkeypatch.setattr(script_workspace, "confirm", lambda *args: True)
    monkeypatch.setattr(DependencyReviewDialog, "exec", lambda self: opened.append(True) or False)
    sessions = []
    monkeypatch.setattr(controller, "_show_editor", sessions.append)
    controller.view.import_action.trigger()
    qtbot.waitUntil(lambda: bool(opened), timeout=5000)
    assert not sessions and store.snapshot() == before
    controller.pool.waitForDone(5000)
    service.pool.pool.waitForDone(5000)


def test_cancel_existing_file_replacement_preserves_contents(qtbot, tmp_path, monkeypatch):
    from snappy.controller.scripts import exchange as script_workspace
    from snappy.view.scripts.definitions.exchange import ExchangeOptionsDialog

    store, history, service = setup_workspace(tmp_path)
    controller = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(controller.view)
    qtbot.waitUntil(lambda: len(controller.view.cards) == 1, timeout=5000)
    before = store.snapshot()
    target = tmp_path / "existing.json"
    target.write_text("original contents")
    monkeypatch.setattr(ExchangeOptionsDialog, "exec", lambda self: True)
    monkeypatch.setattr(script_workspace, "choose_item", lambda parent, title, choices: choices[0])
    monkeypatch.setattr(
        script_workspace.QFileDialog, "getSaveFileName", lambda *args, **kwargs: (str(target), "")
    )
    asked = []
    monkeypatch.setattr(script_workspace, "confirm", lambda *args: asked.append(True) and False)
    next(iter(controller.view.cards.values())).export_action.trigger()
    qtbot.waitUntil(lambda: bool(asked), timeout=5000)
    assert target.read_text() == "original contents"
    assert store.snapshot() == before
    controller.pool.waitForDone(5000)
    service.pool.pool.waitForDone(5000)


def test_import_duplicate_variable_does_not_replace_local(qtbot, tmp_path, monkeypatch):
    from snappy.core.scripts.definitions.draft import DefinitionDraft
    from snappy.core.scripts.definitions.store import DefinitionKind
    from snappy.view.scripts.definitions.manager import DefinitionManagerDialog
    from test.unit.test_script_definitions import VAR

    store, history, service = setup_workspace(tmp_path)
    store.save(VAR, expected_revision=None)
    controller = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(controller.view)
    manager = DefinitionManagerDialog(
        controller.view, DefinitionDraft(store), DefinitionKind.VARIABLE
    )
    qtbot.addWidget(manager)
    before = store.snapshot()
    errors = []
    monkeypatch.setattr(manager, "show_error", errors.append)
    controller.exchange.review_imported_definition(manager, d.Exchange(VAR), lambda: None)
    assert errors and not manager.draft.changes
    assert store.snapshot() == before
    controller.pool.waitForDone(5000)
    service.pool.pool.waitForDone(5000)


@pytest.mark.parametrize("kind", ["variable", "command"])
@pytest.mark.parametrize("resolution", ["Create copy", "Replace", "Cancel"])
def test_definition_import_collision_is_reviewed_before_draft_changes(
    qtbot, tmp_path, monkeypatch, kind, resolution
):
    from dataclasses import replace

    from snappy.controller.scripts import exchange as script_workspace
    from snappy.core.scripts.definitions.draft import DefinitionDraft
    from snappy.core.scripts.definitions.store import (
        DefinitionChange,
        DefinitionKey,
        DefinitionKind,
    )
    from snappy.view.scripts.definitions.manager import DefinitionManagerDialog
    from test.unit.test_script_definitions import VAR

    store, history, service = setup_workspace(tmp_path)
    if kind == "variable":
        current = store.snapshot().definitions[DefinitionKey(DefinitionKind.COMMAND, "cmd")]
        store.save_many(
            (
                DefinitionChange(VAR, None),
                DefinitionChange(
                    replace(current.definition, variables=(VAR.key,)), current.revision
                ),
            )
        )
    controller = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(controller.view)
    manager_kind = DefinitionKind.VARIABLE if kind == "variable" else DefinitionKind.COMMAND
    manager = DefinitionManagerDialog(controller.view, DefinitionDraft(store), manager_kind)
    qtbot.addWidget(manager)
    if kind == "variable":
        incoming = replace(VAR, value="imported")
    else:
        current = manager._resources()[DefinitionKey(DefinitionKind.COMMAND, "cmd")]
        incoming = replace(current, text="printf imported")

    class Editor:
        def __init__(self, resource):
            self.resource = resource

        def exec(self):
            return True

        def get_variable(self):
            return self.resource

        def get_definition(self):
            return self.resource

    monkeypatch.setattr(manager, "_editor", lambda resource=None, **kwargs: Editor(resource))
    monkeypatch.setattr(script_workspace, "choose_detailed_item", lambda *args: resolution)
    confirmations = []
    monkeypatch.setattr(
        script_workspace, "confirm", lambda *args: confirmations.append(args) or True
    )
    monkeypatch.setattr(script_workspace.DependencyReviewDialog, "exec", lambda self: True)
    controller.exchange.review_imported_definition(
        manager, d.Exchange(incoming), lambda: None, "test source"
    )
    changes = manager.draft.changes
    original_key = DefinitionKey(manager_kind, "ROOT" if kind == "variable" else "cmd")
    if resolution == "Cancel":
        assert not changes
        assert not manager.import_checks
    elif resolution == "Create copy":
        assert original_key not in changes
        assert len(changes) == 1
        copied = next(iter(changes.values()))
        assert (
            copied.key if isinstance(copied, d.Variable) else copied.id
        ) != original_key.identity
    else:
        assert changes[original_key] == incoming
        assert len(manager.import_checks) == 1
    if kind == "variable" and resolution == "Replace":
        assert confirmations[0][1] == "Confirm replacement"
        assert "Command: Echo (cmd)" in confirmations[0][2]
        assert "Script: Job (job; automatic starts disabled)" in confirmations[0][2]
    controller.pool.waitForDone(5000)
    service.pool.pool.waitForDone(5000)


@pytest.mark.parametrize("cancel_at", ["repository", "confirmation"])
def test_cancel_repository_export_leaves_checkout_unchanged(
    qtbot, tmp_path, monkeypatch, cancel_at
):
    from pylizlib.core.os.git import resolve_git

    from snappy.controller.scripts import exchange as script_workspace
    from snappy.core.scripts.repositories.checkout import RepositoryCheckout
    from snappy.core.scripts.repositories.edits import RepositoryEdits
    from snappy.core.scripts.repositories.operations import RepositoryOperations
    from snappy.view.scripts.definitions.exchange import ExchangeOptionsDialog
    from test.unit.test_script_definitions import REPO

    store, history, service = setup_workspace(tmp_path)
    controller = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(controller.view)
    checkout = RepositoryCheckout(store.repositories_dir, resolve_git()).create(REPO)
    edits = RepositoryEdits(
        RepositoryOperations(store.repositories_dir, checkout.identity, resolve_git())
    )
    before = edits.inspect()
    qtbot.waitUntil(lambda: len(controller.view.cards) == 1, timeout=5000)
    monkeypatch.setattr(ExchangeOptionsDialog, "exec", lambda self: True)
    choices = []

    def select(parent, title, labels):
        choices.append(title)
        if len(choices) == 1:
            return labels[1]
        return None if cancel_at == "repository" else labels[0]

    prompts = []
    monkeypatch.setattr(script_workspace, "choose_item", select)
    monkeypatch.setattr(script_workspace, "confirm", lambda *args: prompts.append(True) and False)
    next(iter(controller.view.cards.values())).export_action.trigger()
    qtbot.waitUntil(
        lambda: len(choices) >= 2 and (cancel_at != "confirmation" or bool(prompts)), timeout=5000
    )
    assert edits.inspect() == before
    controller.pool.waitForDone(5000)
    service.pool.pool.waitForDone(5000)


def test_cancel_script_import_preview_displays_source_and_preserves_store(
    qtbot, tmp_path, monkeypatch
):
    from dataclasses import replace

    from snappy.controller.scripts import exchange as script_workspace
    from snappy.core.scripts.serialization import serialize_resource

    store, history, service = setup_workspace(tmp_path)
    controller = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(controller.view)
    before = store.snapshot()
    source = next(
        item.definition
        for item in before.definitions.values()
        if isinstance(item.definition, d.Script)
    )
    path = tmp_path / "import.json"
    path.write_bytes(serialize_resource(replace(source, id="new-import")))
    monkeypatch.setattr(
        script_workspace.QFileDialog, "getOpenFileName", lambda *args, **kwargs: (str(path), "")
    )
    prompts = []
    monkeypatch.setattr(script_workspace, "confirm", lambda *args: prompts.append(args) and False)
    controller.view.import_action.trigger()
    qtbot.waitUntil(lambda: bool(prompts), timeout=5000)
    assert str(path) in prompts[0][2] and source.name in prompts[0][2]
    assert store.snapshot() == before and not controller._editors
    controller.pool.waitForDone(5000)
    service.pool.pool.waitForDone(5000)


def test_cancel_variable_import_preview_preserves_draft(qtbot, tmp_path, monkeypatch):
    from snappy.controller.scripts import exchange as script_workspace
    from snappy.core.scripts.definitions.draft import DefinitionDraft
    from snappy.core.scripts.definitions.store import DefinitionKind
    from snappy.view.scripts.definitions.manager import DefinitionManagerDialog
    from test.unit.test_script_definitions import VAR

    store, history, service = setup_workspace(tmp_path)
    controller = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(controller.view)
    manager = DefinitionManagerDialog(
        controller.view, DefinitionDraft(store), DefinitionKind.VARIABLE
    )
    qtbot.addWidget(manager)
    before = store.snapshot()
    prompts = []
    monkeypatch.setattr(script_workspace, "confirm", lambda *args: prompts.append(args) and False)
    controller.exchange.review_imported_definition(
        manager, d.Exchange(VAR), lambda: None, "/tmp/share.json"
    )
    assert "/tmp/share.json" in prompts[0][2] and VAR.key in prompts[0][2]
    assert not manager.draft.changes and store.snapshot() == before
    controller.pool.waitForDone(5000)
    service.pool.pool.waitForDone(5000)


def test_repository_pull_does_not_start_scripts(qtbot, tmp_path):
    from dataclasses import replace

    from pylizlib.core.os.git import resolve_git

    from snappy.core.scripts.repositories.checkout import RepositoryCheckout
    from snappy.core.scripts.repositories.operations import RepositoryOperations
    from snappy.core.scripts.serialization import serialize_resource
    from test.unit.test_repository_checkout import git
    from test.unit.test_script_definitions import REPO

    store, history, service = setup_workspace(tmp_path)
    controller = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(controller.view)
    source_root = tmp_path / "source"
    source_root.mkdir()
    source = RepositoryCheckout(source_root, resolve_git()).create(REPO)
    git("-C", source.path, "config", "user.name", "Test")
    git("-C", source.path, "config", "user.email", "test@example.invalid")
    git("-C", source.path, "add", "--all")
    git("-C", source.path, "commit", "-qm", "Initial")
    checkout = RepositoryCheckout(store.repositories_dir, resolve_git()).clone(str(source.path))
    (source.path / "repo.json").write_bytes(serialize_resource(replace(REPO, name="Updated")))
    git("-C", source.path, "add", "repo.json")
    git("-C", source.path, "commit", "-qm", "Update")
    updated = RepositoryOperations(store.repositories_dir, checkout.identity, resolve_git()).pull()
    assert updated.content.metadata.name == "Updated"
    assert not history.entries() and not service.active_details()
    controller.pool.waitForDone(5000)
    service.pool.pool.waitForDone(5000)


def test_history_reviews_previously_dismissed_publication(qtbot, tmp_path, monkeypatch):
    from dataclasses import replace

    from pylizlib.core.os.filesystem.text_replacement import replace_text_files

    from snappy.core.scripts.recovery.publication import ExecutionPublications

    store, history, service = setup_workspace(tmp_path)
    run = prepare_execution(store, "job", "play").execution
    journal = ExecutionPublications(history)
    target = tmp_path / "settings.txt"
    target.write_text("before")
    lease = history.begin(run)
    changes = replace_text_files(
        [target],
        lambda _: "after",
        max_size=100,
        before_publish=lambda intent: journal.begin(run.id, "node", intent),
    )
    lease.finish(replace(run, status=d.ExecutionStatus.SUCCEEDED))
    assert history.dismiss_finished(run.id)
    assert not history.entries()

    opened = []
    choices = iter([1, 2])
    monkeypatch.setattr(recovery_controller, "choose_item", lambda parent, title, labels: labels[0])
    monkeypatch.setattr(recovery_controller, "choose_three", lambda *args: next(choices))
    monkeypatch.setattr(
        recovery_controller.QDesktopServices,
        "openUrl",
        lambda url: opened.append(url.toLocalFile()) or True,
    )
    controller = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(controller.view)
    controller.detail(run.id)
    dialog = controller.view.history_dialog
    qtbot.waitUntil(lambda: dialog.selected_id() == run.id and dialog.recovery.isVisible())
    dialog.recovery.click()
    qtbot.waitUntil(lambda: bool(opened))
    assert [Path(path) for path in opened] == [changes[0].recovery_path.parent]
    dialog.recovery.click()
    qtbot.waitUntil(lambda: not journal.has_unresolved(run.id))
    qtbot.waitUntil(lambda: dialog.run_list.count() == 0)
    assert changes[0].recovery_path.read_text() == "before"
    assert target.read_text() == "after"
    assert controller.pool.waitForDone(5000)


def test_workspace_reviews_and_retries_tree_publication_recovery(qtbot, tmp_path, monkeypatch):
    import json

    from pylizlib.core.os.filesystem.atomic import AtomicFile

    from snappy.core.scripts.recovery.tree_publication import (
        _tree_content_fingerprint,
    )
    from snappy.core.scripts.recovery.tree_versions import retained_tree_versions

    store, history, service = setup_workspace(tmp_path)
    destination = tmp_path / "destination"
    destination.mkdir()
    target = destination / "one"
    target.write_text("original")
    original = target.lstat()
    stage = destination / ".snappy-copy-interrupted"
    stage.mkdir()
    replacement = stage / "replacement"
    replacement.write_text("staged")
    recovery = stage / "previous"
    target.rename(recovery)
    target.write_text("created after interruption")
    staged = replacement.lstat()
    journal = history.locks / "tree-publication-interrupted.json"
    AtomicFile.write_bytes(
        journal,
        json.dumps(
            {
                "stage": str(stage),
                "stage_identity": [stage.lstat().st_dev, stage.lstat().st_ino],
                "parent": [destination.lstat().st_dev, destination.lstat().st_ino],
                "kind": "copy",
                "done": False,
                "entries": [
                    ["one", [original.st_dev, original.st_ino], [staged.st_dev, staged.st_ino]]
                ],
                "published_content": {"one": _tree_content_fingerprint(replacement, lambda: None)},
            }
        ).encode(),
    )
    controller = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(controller.view)
    opened = []
    messages = []
    choices = iter(
        (
            recovery_controller.tr("Open recovery folder"),
            recovery_controller.tr("Retry this publication"),
        )
    )
    monkeypatch.setattr(
        recovery_controller,
        "choose_item",
        lambda parent, title, labels: labels[0],
    )
    monkeypatch.setattr(
        recovery_controller,
        "choose_detailed_item",
        lambda parent, title, details, labels: next(choices),
    )
    monkeypatch.setattr(
        recovery_controller.QDesktopServices,
        "openUrl",
        lambda url: opened.append(url.toLocalFile()) or True,
    )
    monkeypatch.setattr(
        recovery_controller,
        "show_message",
        lambda *args: messages.append(args[-1]),
    )

    controller.view.tree_recovery_action.trigger()
    qtbot.waitUntil(lambda: bool(opened), timeout=5000)
    assert [Path(path) for path in opened] == [stage]

    target.unlink()
    controller.view.tree_recovery_action.trigger()
    qtbot.waitUntil(lambda: bool(messages), timeout=5000)
    assert not journal.exists()
    assert target.read_text() == "original"
    assert stage.exists()
    [version] = retained_tree_versions(history.locks)
    assert version.role == "rollback"
    assert version.recovery_path == replacement
    assert replacement.read_text() == "staged"
    assert messages == [recovery_controller.tr("Selected recovery completed.")]
    assert controller.pool.waitForDone(5000)


def test_workspace_retries_selected_tree_publication_and_offers_retry_all(
    qtbot, tmp_path, monkeypatch
):
    import json

    from pylizlib.core.os.filesystem.atomic import AtomicFile

    from snappy.core.scripts.recovery.tree_publication import (
        _tree_content_fingerprint,
    )
    from snappy.core.scripts.recovery.tree_versions import retained_tree_versions

    store, history, service = setup_workspace(tmp_path)

    def interrupted_publication(name):
        destination = tmp_path / f"destination-{name}"
        destination.mkdir()
        target = destination / "one"
        target.write_text(f"original-{name}", encoding="utf-8")
        original = target.lstat()
        stage = destination / f".snappy-copy-{name}"
        stage.mkdir()
        replacement = stage / "replacement"
        replacement.write_text(f"staged-{name}", encoding="utf-8")
        recovery = stage / "previous"
        target.rename(recovery)
        staged = replacement.lstat()
        journal = history.locks / f"tree-publication-{name}.json"
        AtomicFile.write_bytes(
            journal,
            json.dumps(
                {
                    "stage": str(stage),
                    "stage_identity": [stage.lstat().st_dev, stage.lstat().st_ino],
                    "parent": [destination.lstat().st_dev, destination.lstat().st_ino],
                    "kind": "copy",
                    "done": False,
                    "entries": [
                        [
                            target.name,
                            [original.st_dev, original.st_ino],
                            [staged.st_dev, staged.st_ino],
                        ]
                    ],
                    "published_content": {
                        target.name: _tree_content_fingerprint(replacement, lambda: None)
                    },
                }
            ).encode(),
        )
        return target, stage, recovery, journal

    selected = interrupted_publication("a")
    other = interrupted_publication("b")
    controller = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(controller.view)
    messages = []
    choices = iter(
        (
            recovery_controller.tr("Retry this publication"),
            recovery_controller.tr("Retry all publications"),
        )
    )
    monkeypatch.setattr(
        recovery_controller, "choose_item", lambda _parent, _title, labels: labels[0]
    )
    monkeypatch.setattr(
        recovery_controller,
        "choose_detailed_item",
        lambda _parent, _title, _details, _labels: next(choices),
    )
    monkeypatch.setattr(
        recovery_controller, "show_message", lambda *args: messages.append(args[-1])
    )

    controller.view.tree_recovery_action.trigger()
    qtbot.waitUntil(lambda: not selected[3].exists(), timeout=5000)
    assert selected[0].read_text(encoding="utf-8") == "original-a"
    assert selected[1].exists()
    [selected_version] = retained_tree_versions(history.locks)
    assert selected_version.role == "rollback"
    assert selected_version.recovery_path.read_text(encoding="utf-8") == "staged-a"
    assert other[3].exists()
    assert not other[0].exists()
    assert other[1].exists()

    controller.view.tree_recovery_action.trigger()
    qtbot.waitUntil(lambda: len(messages) == 2, timeout=5000)
    assert not other[3].exists()
    assert other[0].read_text(encoding="utf-8") == "original-b"
    assert other[1].exists()
    versions = retained_tree_versions(history.locks)
    assert {version.recovery_path.read_text(encoding="utf-8") for version in versions} == {
        "staged-a",
        "staged-b",
    }
    assert messages == [
        recovery_controller.tr("Selected recovery completed."),
        f"{other[3]}: {recovery_controller.tr('Recovery completed')}",
    ]
    assert controller.pool.waitForDone(5000)


def test_workspace_shows_unavailable_definition_and_explains_blocked_removal(
    qtbot,
    tmp_path,
    monkeypatch,
):
    from snappy.application.i18n import tr

    store, history, service = setup_workspace(tmp_path)
    corrupt = store.definitions_dir / "scripts" / "damaged.json"
    corrupt.write_text("{invalid")
    errors = []
    monkeypatch.setattr(script_workspace, "confirm", lambda *_: True)
    monkeypatch.setattr(script_workspace, "show_message", lambda *args: errors.append(args[-1]))
    controller = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(controller.view)

    relative = str(corrupt.relative_to(store.root))
    qtbot.waitUntil(lambda: relative in controller.view.definition_issues.text())
    assert tr("Invalid definition JSON") in controller.view.definition_issues.text()
    assert "job" in controller.view.cards

    controller.remove("job")
    qtbot.waitUntil(lambda: bool(errors))
    assert (
        tr("Removal blocked. Dependencies of unavailable definitions cannot be checked.")
        in errors[0]
    )
    assert relative in errors[0]
    assert controller.pool.waitForDone(5000)
    corrupt.unlink()
    controller.refresh()
    qtbot.waitUntil(lambda: not controller.view.definition_issues.text())
    assert "job" in controller.view.cards


def test_workspace_can_manually_delete_a_registered_previous_version(qtbot, tmp_path, monkeypatch):
    from types import SimpleNamespace

    from snappy.core.scripts.actions.local_copy import run_local_replacement
    from snappy.core.scripts.recovery.tree_versions import retained_tree_versions

    store, history, service = setup_workspace(tmp_path)
    source = tmp_path / "source"
    source.mkdir()
    (source / "settings.txt").write_text("new", encoding="utf-8")
    destination = tmp_path / "destination"
    destination.mkdir()
    target = destination / "settings.txt"
    target.write_text("old", encoding="utf-8")
    run_local_replacement(
        d.ReplaceLocalEntry(
            "copy",
            "Copy",
            source_directory=str(source),
            relative_path="settings.txt",
            destination=str(target),
        ),
        SimpleNamespace(is_cancelled=False),
        protected=(),
        locks=history.locks,
    )
    [version] = retained_tree_versions(history.locks)
    assert version.recovery_path is not None
    recovery_path = version.recovery_path
    controller = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(controller.view)
    messages = []
    monkeypatch.setattr(
        recovery_controller,
        "choose_item",
        lambda parent, title, labels: labels[0],
    )
    monkeypatch.setattr(
        recovery_controller,
        "choose_detailed_item",
        lambda parent, title, details, choices: recovery_controller.tr("Delete previous version"),
    )
    monkeypatch.setattr(recovery_controller, "confirm", lambda *args: True)
    monkeypatch.setattr(
        recovery_controller, "show_message", lambda *args: messages.append(args[-1])
    )

    controller.view.tree_recovery_action.trigger()

    qtbot.waitUntil(lambda: not recovery_path.exists(), timeout=5000)
    qtbot.waitUntil(lambda: bool(messages), timeout=5000)
    assert messages == [recovery_controller.tr("Previous version deleted.")]
    assert retained_tree_versions(history.locks) == ()
    assert controller.pool.waitForDone(5000)


def test_workspace_can_reverify_a_retained_copy_after_its_path_returns(
    qtbot, tmp_path, monkeypatch
):
    from snappy.core.scripts.recovery.tree_versions import retained_tree_versions

    store, history, service = setup_workspace(tmp_path)
    version = register_previous_tree(history, tmp_path)
    recovery = version.recovery_path
    assert recovery is not None
    disconnected = recovery.with_name("detached-previous-copy")
    recovery.rename(disconnected)
    controller = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(controller.view)
    messages = []
    details_seen = []
    opened = []
    monkeypatch.setattr(
        recovery_controller, "choose_item", lambda _parent, _title, labels: labels[0]
    )

    def choose_action(_parent, _title, details, choices):
        details_seen.append((details, choices))
        if recovery_controller.tr("Verify retained copy again") in choices:
            return recovery_controller.tr("Verify retained copy again")
        return choices[0]

    monkeypatch.setattr(recovery_controller, "choose_detailed_item", choose_action)
    monkeypatch.setattr(
        recovery_controller, "show_message", lambda *args: messages.append(args[-1])
    )
    monkeypatch.setattr(
        recovery_controller.QDesktopServices,
        "openUrl",
        lambda url: opened.append(url.toLocalFile()) or True,
    )

    controller.view.tree_recovery_action.trigger()

    qtbot.waitUntil(lambda: len(messages) == 1, timeout=5000)
    assert recovery_controller.tr("Damaged") in messages[0]
    disconnected.rename(recovery)

    controller.view.tree_recovery_action.trigger()

    qtbot.waitUntil(lambda: len(details_seen) == 2, timeout=5000)
    assert recovery_controller.tr("Ready") in details_seen[1][0]
    assert [Path(path) for path in opened] == [recovery]
    assert retained_tree_versions(history.locks)[0].status == "valid"
    assert controller.pool.waitForDone(5000)


def test_workspace_can_remove_damaged_registry_reference_without_deleting_files(
    qtbot, tmp_path, monkeypatch
):
    from snappy.core.scripts.recovery.tree_versions import retained_tree_versions

    store, history, service = setup_workspace(tmp_path)
    version = register_previous_tree(history, tmp_path)
    recovery = version.recovery_path
    assert recovery is not None
    detached = recovery.with_name("detached-previous-copy")
    recovery.rename(detached)
    recovery.mkdir()
    user_data = recovery / "user-data.txt"
    user_data.write_text("keep", encoding="utf-8")
    controller = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(controller.view)
    messages = []
    monkeypatch.setattr(
        recovery_controller, "choose_item", lambda _parent, _title, labels: labels[0]
    )
    monkeypatch.setattr(
        recovery_controller,
        "choose_detailed_item",
        lambda _parent, _title, _details, _choices: recovery_controller.tr(
            "Remove registry reference"
        ),
    )
    monkeypatch.setattr(recovery_controller, "confirm", lambda *_: True)
    monkeypatch.setattr(
        recovery_controller, "show_message", lambda *args: messages.append(args[-1])
    )

    controller.view.tree_recovery_action.trigger()

    qtbot.waitUntil(lambda: bool(messages), timeout=5000)
    assert retained_tree_versions(history.locks) == ()
    assert user_data.read_text(encoding="utf-8") == "keep"
    assert (detached / "state.json").read_text(encoding="utf-8") == "old"
    assert version.stage is not None and version.stage.exists()
    assert messages == [
        recovery_controller.tr("Registry reference removed. The files on disk were left unchanged.")
    ]
    assert controller.pool.waitForDone(5000)


def test_workspace_can_open_a_registered_previous_version_folder(qtbot, tmp_path, monkeypatch):
    from types import SimpleNamespace

    from snappy.core.scripts.actions.local_copy import run_local_replacement
    from snappy.core.scripts.recovery.tree_versions import retained_tree_versions

    store, history, service = setup_workspace(tmp_path)
    source = tmp_path / "source"
    source.mkdir()
    (source / "settings.txt").write_text("new", encoding="utf-8")
    destination = tmp_path / "destination"
    destination.mkdir()
    target = destination / "settings.txt"
    target.write_text("old", encoding="utf-8")
    run_local_replacement(
        d.ReplaceLocalEntry(
            "copy",
            "Copy",
            source_directory=str(source),
            relative_path="settings.txt",
            destination=str(target),
        ),
        SimpleNamespace(is_cancelled=False),
        protected=(),
        locks=history.locks,
    )
    [version] = retained_tree_versions(history.locks)
    assert version.recovery_path is not None
    controller = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(controller.view)
    opened = []
    monkeypatch.setattr(
        recovery_controller,
        "choose_item",
        lambda parent, title, labels: labels[0],
    )
    monkeypatch.setattr(
        recovery_controller,
        "choose_detailed_item",
        lambda parent, title, details, choices: recovery_controller.tr(
            "Open previous version folder"
        ),
    )
    monkeypatch.setattr(
        recovery_controller.QDesktopServices,
        "openUrl",
        lambda url: opened.append(url.toLocalFile()) or True,
    )

    controller.view.tree_recovery_action.trigger()

    qtbot.waitUntil(lambda: bool(opened), timeout=5000)
    assert [Path(path) for path in opened] == [version.recovery_path.parent]
    assert version.recovery_path.exists()
    assert controller.pool.waitForDone(5000)


def test_workspace_can_open_and_manually_delete_a_rollback_copy(qtbot, tmp_path, monkeypatch):
    from snappy.core.scripts.recovery.tree_versions import (
        register_retained_tree_versions,
        retained_tree_versions,
    )

    store, history, service = setup_workspace(tmp_path)
    destination = tmp_path / "destination"
    destination.mkdir()
    stage = destination / ".snappy-copy-rollback"
    stage.mkdir()
    recovery_path = stage / "replacement"
    recovery_path.write_text("late save", encoding="utf-8")
    stage_info = stage.lstat()
    destination_info = destination.lstat()
    replacement_info = recovery_path.lstat()
    transaction = "tree-publication-" + "a" * 32
    register_retained_tree_versions(
        history.locks,
        history.locks / f"{transaction}.json",
        stage,
        {
            "kind": "copy",
            "stage_identity": [stage_info.st_dev, stage_info.st_ino],
            "parent": [destination_info.st_dev, destination_info.st_ino],
            "retained_at": datetime.now(UTC).isoformat(),
            "entries": [["entry", None, [replacement_info.st_dev, replacement_info.st_ino]]],
        },
        role="rollback",
    )
    [version] = retained_tree_versions(history.locks)
    controller = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(controller.view)
    opened = []
    messages = []
    choices_seen = []

    def choose_action(_parent, _title, _details, choices):
        choices_seen.append(choices)
        return choices[0] if len(choices_seen) == 1 else choices[-1]

    monkeypatch.setattr(
        recovery_controller, "choose_item", lambda _parent, _title, labels: labels[0]
    )
    monkeypatch.setattr(recovery_controller, "choose_detailed_item", choose_action)
    monkeypatch.setattr(recovery_controller, "confirm", lambda *_: True)
    monkeypatch.setattr(
        recovery_controller.QDesktopServices,
        "openUrl",
        lambda url: opened.append(url.toLocalFile()) or True,
    )
    monkeypatch.setattr(
        recovery_controller, "show_message", lambda *args: messages.append(args[-1])
    )

    controller.view.tree_recovery_action.trigger()
    qtbot.waitUntil(lambda: bool(opened), timeout=5000)
    assert [Path(path) for path in opened] == [recovery_path.parent]
    assert recovery_controller.tr("Open retained copy folder") in choices_seen[0]
    assert recovery_controller.tr("Restore previous version") not in choices_seen[0]

    controller.view.tree_recovery_action.trigger()
    qtbot.waitUntil(lambda: bool(messages), timeout=5000)
    assert not recovery_path.exists()
    assert choices_seen[1][-1] == recovery_controller.tr("Delete retained copy")
    assert messages == [recovery_controller.tr("Retained copy deleted.")]
    assert retained_tree_versions(history.locks) == ()
    assert controller.pool.waitForDone(5000)


def test_workspace_can_restore_a_registered_previous_version(qtbot, tmp_path, monkeypatch):
    from types import SimpleNamespace

    from snappy.core.scripts.actions.local_copy import run_local_replacement
    from snappy.core.scripts.recovery.tree_versions import retained_tree_versions

    store, history, service = setup_workspace(tmp_path)
    source = tmp_path / "source"
    source.mkdir()
    (source / "settings.txt").write_text("new", encoding="utf-8")
    destination = tmp_path / "destination"
    destination.mkdir()
    target = destination / "settings.txt"
    target.write_text("old", encoding="utf-8")
    run_local_replacement(
        d.ReplaceLocalEntry(
            "copy",
            "Copy",
            source_directory=str(source),
            relative_path="settings.txt",
            destination=str(target),
        ),
        SimpleNamespace(is_cancelled=False),
        protected=(),
        locks=history.locks,
    )
    controller = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(controller.view)
    messages = []
    monkeypatch.setattr(
        recovery_controller,
        "choose_item",
        lambda parent, title, labels: labels[0],
    )
    monkeypatch.setattr(
        recovery_controller,
        "choose_detailed_item",
        lambda parent, title, details, choices: recovery_controller.tr("Restore previous version"),
    )
    monkeypatch.setattr(
        recovery_controller, "show_message", lambda *args: messages.append(args[-1])
    )

    controller.view.tree_recovery_action.trigger()

    qtbot.waitUntil(
        lambda: target.exists() and target.read_text(encoding="utf-8") == "old", timeout=5000
    )
    qtbot.waitUntil(lambda: len(retained_tree_versions(history.locks)) == 2, timeout=5000)
    qtbot.waitUntil(lambda: bool(messages), timeout=5000)
    assert messages == [recovery_controller.tr("Previous version restored.")]
    assert controller.pool.waitForDone(5000)


def test_workspace_measures_retained_tree_size_on_request(qtbot, tmp_path, monkeypatch):
    store, history, service = setup_workspace(tmp_path)
    version = register_previous_tree(history, tmp_path)
    controller = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(controller.view)
    messages = []
    choices_seen = []
    measured = []

    def choose_action(_parent, _title, _details, choices):
        choices_seen.extend(choices)
        return recovery_controller.tr("Calculate current size")

    def measure(_locks, version_id, *, is_cancelled, on_entry):
        measured.append((version_id, is_cancelled(), on_entry))
        on_entry()
        return 37

    monkeypatch.setattr(
        recovery_controller, "choose_item", lambda _parent, _title, labels: labels[0]
    )
    monkeypatch.setattr(recovery_controller, "choose_detailed_item", choose_action)
    monkeypatch.setattr(recovery_controller, "measure_retained_tree_version_size", measure)
    monkeypatch.setattr(
        recovery_controller, "show_message", lambda *args: messages.append(args[-1])
    )

    controller.view.tree_recovery_action.trigger()

    qtbot.waitUntil(lambda: bool(messages), timeout=5000)
    assert recovery_controller.tr("Calculate current size") in choices_seen
    assert measured[0][0] == version.id
    assert measured[0][1] is False
    assert messages == [f"{recovery_controller.tr('Measured size:')} 37 bytes"]
    assert controller.pool.waitForDone(5000)
