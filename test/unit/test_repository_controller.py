"""Exercise the repository manager through the existing background worker."""

from threading import Event

from snappy.controller.repositories import RepositoryManagerController
from snappy.controller.script_workspace import ScriptWorkspaceController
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
    assert manager.view.list.count() == 1
    assert manager.view.list.item(0).text() == "Shared"
    identity = manager.view.entries[0].identity
    manager.view.list.setCurrentRow(0)
    manager.operation("status", identity)
    qtbot.waitUntil(lambda: not manager.view.busy, timeout=10000)
    assert "Branch:" in manager.view.details.text()
    assert "No remote" in manager.view.details.text()
    from test.unit.test_repository_checkout import git

    checkout_path = manager.view.entries[0].path
    git("-C", checkout_path, "config", "user.name", "Test")
    git("-C", checkout_path, "config", "user.email", "test@example.invalid")
    manager.commit(identity, ("repo.json",), "Initial metadata")
    qtbot.waitUntil(lambda: not manager.view.busy, timeout=10000)
    assert "No local changes" in manager.view.details.text()

    started, release = Event(), Event()

    def delayed_git(configured):
        started.set()
        assert release.wait(5)
        return resolve_git(configured)

    monkeypatch.setattr(repositories, "resolve_git", delayed_git)
    manager.operation("fetch", identity)
    try:
        qtbot.waitUntil(started.is_set)
        assert workspace.has_active_work()
        assert not manager.view.validate()
    finally:
        release.set()
    qtbot.waitUntil(lambda: not manager.view.busy, timeout=10000)
    assert not workspace.has_active_work()
    assert manager.view.list.count() == 1
    monkeypatch.setattr(repositories, "confirm", lambda *args: True)
    manager.disconnect(identity)
    qtbot.waitUntil(lambda: not manager.view.busy, timeout=10000)
    assert manager.view.list.count() == 0
    assert (checkout_path / "repo.json").exists()
    workspace.pool.waitForDone(5000)
    service.pool.pool.waitForDone(5000)
