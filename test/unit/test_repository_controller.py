"""Exercise the repository manager through the existing background worker."""

from threading import Event

from snappy.application.i18n import tr
from snappy.controller.repositories import RepositoryManagerController
from snappy.controller.script_workspace import ScriptWorkspaceController
from snappy.model.script_management.repository_checkout import (
    RemoteRepositoryHasNoDefaultBranchError,
)
from test.unit.test_script_workspace_controller import setup_workspace


def test_manager_creates_checkout_and_blocks_close_during_git_work(qtbot, tmp_path, monkeypatch):
    from pylizlib.core.os.git import resolve_git

    from snappy.controller import repositories

    store, history, service = setup_workspace(tmp_path)
    workspace = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(workspace.view)
    manager = RepositoryManagerController(
        workspace.view, store.repositories_dir, workspace._submit, workspace._track_repository_job
    )
    manager.refresh()
    qtbot.waitUntil(lambda: not manager.view.busy, timeout=5000)

    class Field:
        def __init__(self, value):
            self.value = value

        def text(self):
            return self.value

    class Input:
        def __init__(self, parent, *, clone):
            self.name = Field("Shared")
            self.description = Field("Example")
            self.remote = Field("")

        def exec(self):
            return True

    monkeypatch.setattr(repositories, "RepositoryInputDialog", Input)
    manager._add(False)
    qtbot.waitUntil(lambda: not manager.view.busy, timeout=10000)
    assert manager.view.table.rowCount() == 1
    assert manager.view.table.item(0, 0).text() == "Shared"
    identity = manager.view.entries[0].identity
    manager.view.list.setCurrentRow(0)
    manager.refresh()
    qtbot.waitUntil(lambda: not manager.view.busy, timeout=10000)
    assert "Branch:" in manager.view.details.text()
    assert "No remote" in manager.view.details.text()
    from test.unit.test_repository_checkout import git

    checkout_path = manager.view.entries[0].path
    git("-C", checkout_path, "config", "user.name", "Test")
    git("-C", checkout_path, "config", "user.email", "test@example.invalid")
    remote = tmp_path / "remote.git"
    git("init", "--quiet", "--bare", remote)
    git("-C", checkout_path, "remote", "add", "origin", remote)
    manager.synchronize(identity)
    qtbot.waitUntil(lambda: not manager.view.busy, timeout=10000)
    assert "No local changes" in manager.view.details.text()
    assert not manager.view.error.text()

    started, release = Event(), Event()

    def delayed_git(configured):
        started.set()
        assert release.wait(5)
        return resolve_git(configured)

    monkeypatch.setattr(repositories, "resolve_git", delayed_git)
    manager.synchronize(identity)
    try:
        qtbot.waitUntil(started.is_set)
        assert workspace.has_active_work()
        assert not manager.view.validate()
    finally:
        release.set()
    qtbot.waitUntil(lambda: not manager.view.busy, timeout=10000)
    assert not workspace.has_active_work()
    assert manager.view.table.rowCount() == 1
    monkeypatch.setattr(repositories, "confirm", lambda *args: True)
    manager.disconnect_repository(identity)
    qtbot.waitUntil(lambda: not manager.view.busy, timeout=10000)
    assert manager.view.table.rowCount() == 0
    assert (checkout_path / "repo.json").exists()
    workspace.pool.waitForDone(5000)
    service.pool.pool.waitForDone(5000)


def test_manager_reports_remote_without_default_branch(qtbot, tmp_path):
    store, history, service = setup_workspace(tmp_path)
    workspace = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(workspace.view)
    manager = RepositoryManagerController(
        workspace.view, store.repositories_dir, workspace._submit, workspace._track_repository_job
    )

    manager._error(RemoteRepositoryHasNoDefaultBranchError())

    assert manager.view.error.text() == tr("The remote has branches but no default branch.")
    workspace.pool.waitForDone(5000)
    service.pool.pool.waitForDone(5000)


def test_manager_confirms_reviewed_removal_before_deleting(qtbot, tmp_path, monkeypatch):
    import shutil

    import pytest
    from pylizlib.core.os.git import resolve_git

    from snappy.controller import repositories
    from snappy.model.script_management.repository_checkout import RepositoryCheckout
    from test.unit.test_script_definitions import REPO

    if not shutil.rmtree.avoids_symlink_attacks:
        pytest.skip("platform lacks symlink-resistant removal")
    store, history, service = setup_workspace(tmp_path)
    workspace = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(workspace.view)
    checkout = RepositoryCheckout(store.repositories_dir, resolve_git()).create(REPO)
    manager = RepositoryManagerController(
        workspace.view, store.repositories_dir, workspace._submit, workspace._track_repository_job
    )
    manager.refresh()
    qtbot.waitUntil(lambda: not manager.view.busy, timeout=5000)
    previews = []

    class Confirm:
        def __init__(self, parent, preview):
            previews.append(preview)

        def exec(self):
            return True

    monkeypatch.setattr(repositories, "RepositoryRemovalDialog", Confirm)
    manager.preview_removal(checkout.identity)
    qtbot.waitUntil(lambda: not checkout.path.exists(), timeout=10000)
    qtbot.waitUntil(lambda: not manager.view.busy, timeout=5000)
    assert previews[0].identity == checkout.identity
    assert [entry.path for entry in previews[0].files] == ["repo.json"]
    assert manager.view.table.rowCount() == 0
    workspace.pool.waitForDone(5000)
    service.pool.pool.waitForDone(5000)


def test_metadata_editor_saves_with_revision_and_keeps_details_open(qtbot, tmp_path, monkeypatch):
    from pathlib import Path

    from pylizlib.core.os.git import resolve_git

    from snappy.controller import repositories
    from snappy.model.script_management.repository_checkout import (
        RepositoryCheckout,
    )
    from snappy.model.script_management.repository_edits import RepositoryEdits
    from snappy.model.script_management.repository_operations import RepositoryOperations
    from snappy.view.repository_manager import RepositoryDetailsDialog
    from test.unit.test_script_definitions import REPO

    store, history, service = setup_workspace(tmp_path)
    workspace = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(workspace.view)
    checkout = RepositoryCheckout(store.repositories_dir, resolve_git()).create(REPO)
    edits = RepositoryEdits(
        RepositoryOperations(store.repositories_dir, checkout.identity, Path("git"))
    )
    snapshot = edits.inspect()
    manager = RepositoryManagerController(
        workspace.view, store.repositories_dir, workspace._submit, workspace._track_repository_job
    )
    details = RepositoryDetailsDialog(manager.view, checkout, snapshot)

    class Field:
        def __init__(self, value):
            self.value = value

        def text(self):
            return self.value

    class Editor:
        def __init__(self, parent, metadata):
            self.name = Field("Renamed")
            self.description = Field("Updated description")

        def exec(self):
            return True

    monkeypatch.setattr(repositories, "RepositoryMetadataDialog", Editor)
    manager._edit_metadata(checkout.identity, details)
    qtbot.waitUntil(lambda: not manager.view.busy, timeout=10000)
    assert details.snapshot.content.metadata.name == "Renamed"
    assert details.entry.content.metadata.description == "Updated description"
    assert edits.inspect().content.metadata.name == "Renamed"
    assert not details.busy
    workspace.pool.waitForDone(5000)
    service.pool.pool.waitForDone(5000)


def test_shared_variable_edit_and_dependency_guard(qtbot, tmp_path, monkeypatch):
    from dataclasses import replace
    from pathlib import Path

    from pylizlib.core.os.git import resolve_git

    from snappy.controller import repositories
    from snappy.model.script_management.repository_checkout import (
        CreatedCheckout,
        RepositoryCheckout,
    )
    from snappy.model.script_management.repository_edits import RepositoryEdit, RepositoryEdits
    from snappy.model.script_management.repository_operations import RepositoryOperations
    from snappy.view.repository_manager import RepositoryDetailsDialog
    from test.unit.test_script_definitions import CMD, REPO, VAR

    store, history, service = setup_workspace(tmp_path)
    workspace = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(workspace.view)
    checkout = RepositoryCheckout(store.repositories_dir, resolve_git()).create(REPO)
    edits = RepositoryEdits(
        RepositoryOperations(store.repositories_dir, checkout.identity, Path("git"))
    )
    edits.save(
        (
            RepositoryEdit("variables/root.json", None, VAR),
            RepositoryEdit("commands/cmd.json", None, CMD),
        )
    )
    snapshot = edits.inspect()
    manager = RepositoryManagerController(
        workspace.view, store.repositories_dir, workspace._submit, workspace._track_repository_job
    )
    details = RepositoryDetailsDialog(
        manager.view, CreatedCheckout(checkout.identity, checkout.path, snapshot.content), snapshot
    )
    manager._remove_resource(checkout.identity, details, "variables/root.json")
    assert "cmd" in details.error.text()
    assert (checkout.path / "variables" / "root.json").exists()

    class Editor:
        def __init__(self, parent, original, *, shareable):
            assert shareable
            self.original = original

        def exec(self):
            return True

        def get_variable(self):
            return replace(self.original, value=None)

        def show_error(self, message):
            raise AssertionError(message)

    monkeypatch.setattr(repositories, "VariableDefinitionEditor", Editor)
    manager._edit_resource(checkout.identity, details, "variables", "variables/root.json")
    qtbot.waitUntil(lambda: not manager.view.busy, timeout=10000)
    variable = next(item for item in edits.inspect().content.variables if item.key == VAR.key)
    assert variable.value is None
    workspace.pool.waitForDone(5000)
    service.pool.pool.waitForDone(5000)


def test_shared_command_and_new_variable_are_saved_together(qtbot, tmp_path, monkeypatch):
    from dataclasses import replace
    from pathlib import Path

    from pylizlib.core.os.git import resolve_git

    from snappy.controller import repositories
    from snappy.model.script_management.repository_checkout import (
        CreatedCheckout,
        RepositoryCheckout,
    )
    from snappy.model.script_management.repository_edits import RepositoryEdits
    from snappy.model.script_management.repository_operations import RepositoryOperations
    from snappy.view.repository_manager import RepositoryDetailsDialog
    from test.unit.test_script_definitions import CMD, REPO, VAR

    store, history, service = setup_workspace(tmp_path)
    workspace = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(workspace.view)
    checkout = RepositoryCheckout(store.repositories_dir, resolve_git()).create(REPO)
    edits = RepositoryEdits(
        RepositoryOperations(store.repositories_dir, checkout.identity, Path("git"))
    )
    snapshot = edits.inspect()
    manager = RepositoryManagerController(
        workspace.view, store.repositories_dir, workspace._submit, workspace._track_repository_job
    )
    details = RepositoryDetailsDialog(
        manager.view, CreatedCheckout(checkout.identity, checkout.path, snapshot.content), snapshot
    )

    class Editor:
        def __init__(self, parent, variables, original, *, add_variable_draft, shareable):
            assert shareable and not variables and original is None
            self.add_variable_draft = add_variable_draft

        def exec(self):
            self.add_variable_draft(replace(VAR, value=None, history=()))
            return True

        def get_definition(self):
            return CMD

        def show_error(self, message):
            raise AssertionError(message)

    monkeypatch.setattr(repositories, "CommandDefinitionEditor", Editor)
    manager._edit_resource(checkout.identity, details, "commands", None)
    qtbot.waitUntil(lambda: not manager.view.busy, timeout=10000)
    content = edits.inspect().content
    assert content.commands == (CMD,)
    assert content.variables[0].key == VAR.key and content.variables[0].value is None
    assert not content.missing
    workspace.pool.waitForDone(5000)
    service.pool.pool.waitForDone(5000)


def test_template_editor_creates_script_through_background_transaction(
    qtbot, tmp_path, monkeypatch
):
    from pathlib import Path

    from pylizlib.core.os.git import resolve_git

    from snappy.controller import repositories
    from snappy.domain import script_definitions as d
    from snappy.model.script_management.repository_checkout import (
        CreatedCheckout,
        RepositoryCheckout,
    )
    from snappy.model.script_management.repository_edits import RepositoryEdits
    from snappy.model.script_management.repository_operations import RepositoryOperations
    from snappy.view.repository_manager import RepositoryDetailsDialog
    from snappy.view.repository_template_editor import RepositoryTemplateEditor
    from test.unit.test_script_definitions import REPO

    store, history, service = setup_workspace(tmp_path)
    workspace = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(workspace.view)
    checkout = RepositoryCheckout(store.repositories_dir, resolve_git()).create(REPO)
    edits = RepositoryEdits(
        RepositoryOperations(store.repositories_dir, checkout.identity, Path("git"))
    )
    snapshot = edits.inspect()
    manager = RepositoryManagerController(
        workspace.view, store.repositories_dir, workspace._submit, workspace._track_repository_job
    )
    details = RepositoryDetailsDialog(
        manager.view, CreatedCheckout(checkout.identity, checkout.path, snapshot.content), snapshot
    )
    assert details.add_script.isEnabled()
    assert details.layout().indexOf(details.widget) >= 0

    def run_editor(editor):
        editor.name.setText("Shared task")
        editor.session.put_node(d.ManualTrigger("start", "Start"))
        editor.session.put_node(d.RunCommand("run", "Run", command_id="missing"))
        assert not editor.save()
        qtbot.waitUntil(lambda: not editor._saving, timeout=10000)
        assert editor.session.script.name == "Shared task"
        return 0

    monkeypatch.setattr(RepositoryTemplateEditor, "exec", run_editor)
    manager._edit_resource(checkout.identity, details, "scripts", None)
    content = edits.inspect().content
    assert len(content.scripts) == 1 and content.scripts[0].name == "Shared task"
    assert details.snapshot.content.scripts == content.scripts
    record = next(item for item in details.snapshot.files if item.path.startswith("scripts/"))

    def edit_existing(editor):
        editor.name.setText("Updated task")
        assert not editor.save()
        qtbot.waitUntil(lambda: not editor._saving, timeout=10000)
        return 0

    monkeypatch.setattr(RepositoryTemplateEditor, "exec", edit_existing)
    manager._edit_resource(checkout.identity, details, "scripts", record.path)
    assert edits.inspect().content.scripts[0].name == "Updated task"
    monkeypatch.setattr(repositories, "confirm", lambda *args: True)
    manager._remove_resource(checkout.identity, details, record.path)
    qtbot.waitUntil(lambda: not manager.view.busy, timeout=10000)
    assert edits.inspect().content.scripts == ()
    workspace.pool.waitForDone(5000)
    service.pool.pool.waitForDone(5000)


def test_manager_sets_remote_without_showing_url(qtbot, tmp_path, monkeypatch):
    from pylizlib.core.os.git import resolve_git

    from snappy.controller import repositories
    from snappy.model.script_management.repository_checkout import RepositoryCheckout
    from test.unit.test_script_definitions import REPO

    store, history, service = setup_workspace(tmp_path)
    workspace = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(workspace.view)
    checkout = RepositoryCheckout(store.repositories_dir, resolve_git()).create(REPO)
    manager = RepositoryManagerController(
        workspace.view, store.repositories_dir, workspace._submit, workspace._track_repository_job
    )
    manager.refresh()
    qtbot.waitUntil(lambda: not manager.view.busy, timeout=10000)
    manager.view.list.setCurrentRow(0)

    class Field:
        def text(self):
            return "https://user:secret@example.invalid/repository"

    class Dialog:
        def __init__(self, parent):
            self.remote = Field()

        def exec(self):
            return True

    monkeypatch.setattr(repositories, "RepositoryRemoteDialog", Dialog)
    manager.configure_remote(checkout.identity)
    qtbot.waitUntil(lambda: not manager.view.busy, timeout=10000)
    assert "Remote configured" in manager.view.details.text()
    assert "secret" not in manager.view.details.text()
    workspace.pool.waitForDone(5000)
    service.pool.pool.waitForDone(5000)


def test_template_editor_recovers_when_background_job_cannot_start(qtbot, tmp_path, monkeypatch):
    from pathlib import Path

    from pylizlib.core.os.git import resolve_git

    from snappy.domain import script_definitions as d
    from snappy.model.script_management.repository_checkout import (
        CreatedCheckout,
        RepositoryCheckout,
    )
    from snappy.model.script_management.repository_edits import RepositoryEdits
    from snappy.model.script_management.repository_operations import RepositoryOperations
    from snappy.view import repository_template_editor
    from snappy.view.repository_manager import RepositoryDetailsDialog
    from snappy.view.repository_template_editor import RepositoryTemplateEditor
    from test.unit.test_script_definitions import REPO

    store, history, service = setup_workspace(tmp_path)
    workspace = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(workspace.view)
    checkout = RepositoryCheckout(store.repositories_dir, resolve_git()).create(REPO)
    snapshot = RepositoryEdits(
        RepositoryOperations(store.repositories_dir, checkout.identity, Path("git"))
    ).inspect()

    def reject_submit(*args, **kwargs):
        raise RuntimeError("Worker unavailable")

    manager = RepositoryManagerController(
        workspace.view, store.repositories_dir, reject_submit, workspace._track_repository_job
    )
    details = RepositoryDetailsDialog(
        manager.view, CreatedCheckout(checkout.identity, checkout.path, snapshot.content), snapshot
    )
    messages = []
    monkeypatch.setattr(
        repository_template_editor, "show_message", lambda *args: messages.append(args)
    )

    def run_editor(editor):
        editor.name.setText("Retained draft")
        editor.session.put_node(d.ManualTrigger("start", "Start"))
        editor.session.put_node(d.RunCommand("run", "Run", command_id="missing"))
        assert not editor.save()
        assert not editor._saving
        assert editor.isEnabled()
        assert editor.session.script.name == "Retained draft"
        assert messages
        return 0

    monkeypatch.setattr(RepositoryTemplateEditor, "exec", run_editor)
    manager._edit_template(checkout.identity, details, None)
    assert not manager.view.busy
    assert not workspace.has_active_work()
    service.pool.pool.waitForDone(5000)


def test_metadata_editor_retains_text_after_save_conflict(qtbot, tmp_path, monkeypatch):
    from pylizlib.core.os.git import resolve_git

    from snappy.controller import repositories
    from snappy.model.script_management.repository_checkout import RepositoryCheckout
    from snappy.model.script_management.repository_edits import RepositoryEdits
    from snappy.model.script_management.repository_operations import RepositoryOperations
    from snappy.view.repository_manager import RepositoryDetailsDialog
    from test.unit.test_script_definitions import REPO

    store, history, service = setup_workspace(tmp_path)
    workspace = ScriptWorkspaceController(store, history, service)
    qtbot.addWidget(workspace.view)
    checkout = RepositoryCheckout(store.repositories_dir, resolve_git()).create(REPO)
    snapshot = RepositoryEdits(
        RepositoryOperations(store.repositories_dir, checkout.identity, resolve_git())
    ).inspect()
    manager = RepositoryManagerController(
        workspace.view, store.repositories_dir, workspace._submit, workspace._track_repository_job
    )
    details = RepositoryDetailsDialog(manager.view, checkout, snapshot)
    dialogs = []

    class Field:
        def text(self):
            return "Unsaved text"

    class Editor:
        def __init__(self, parent, metadata):
            self.name = self.description = Field()
            self.opens = 0
            self.error = ""
            dialogs.append(self)

        def exec(self):
            self.opens += 1
            return self.opens == 1

        def show_error(self, message):
            self.error = message

    monkeypatch.setattr(repositories, "RepositoryMetadataDialog", Editor)
    monkeypatch.setattr(
        manager, "_save_details", lambda *args, on_failure, **kwargs: on_failure("Conflict")
    )
    manager._edit_metadata(checkout.identity, details)
    assert len(dialogs) == 1 and dialogs[0].opens == 2
    assert dialogs[0].name.text() == "Unsaved text" and dialogs[0].error == "Conflict"
    service.pool.pool.waitForDone(5000)
