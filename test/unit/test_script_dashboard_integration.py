from pathlib import Path

from PySide6.QtWidgets import QWidget

from snappy.controller import dashboard
from snappy.controller.scripts.controller import ScriptController
from snappy.core.snap import SnapshotCatalogue
from snappy.model.scripts.events import CatalogueEventBridge


def test_dashboard_uses_one_new_script_controller(qtbot, tmp_path, monkeypatch):
    profile = tmp_path / "profile"
    profile.mkdir()
    monkeypatch.setattr(dashboard, "PATH_SCRIPTS", profile / "scripts")

    class Window(QWidget):
        def addSubInterface(self, *args):
            pass

        def switchTo(self, view):
            pass

    monkeypatch.setattr(dashboard, "DashboardView", Window)
    catalogue = SnapshotCatalogue(tmp_path / "catalogue")
    controller = dashboard.DashboardController(catalogue)
    qtbot.addWidget(controller.view)
    qtbot.waitUntil(lambda: controller.script_controller.workspace.view.isEnabled(), timeout=5000)
    assert isinstance(controller.script_controller, ScriptController)
    assert isinstance(controller.catalogue.scripts, CatalogueEventBridge)
    assert (
        controller.catalogue.scripts
        is controller.backup.scripts
        is controller.script_controller.model.bridge
    )
    assert controller.scripts.view is controller.script_controller.workspace.view
    assert Path(controller.script_controller.model.store.root) == profile
    controller.script_controller.workspace.pool.waitForDone(5000)
    controller.script_controller.model.delivery.pool.waitForDone(5000)
    controller.script_controller.model.service.pool.pool.waitForDone(5000)


def test_dashboard_event_bridge_runs_one_automatic_script(qtbot, tmp_path, monkeypatch):
    import shutil
    from datetime import UTC, datetime
    from threading import Thread

    import pytest
    from pylizlib.core.os.shells import Shell, ShellProfile

    from snappy.core.scripts import domain as d
    from snappy.core.scripts.definitions.store import DefinitionChange
    from snappy.model.scripts.events import CatalogueEventRequest

    shell = shutil.which("sh")
    if not shell:
        pytest.skip("POSIX shell is unavailable")
    profile = tmp_path / "profile"
    profile.mkdir()
    monkeypatch.setattr(dashboard, "PATH_SCRIPTS", profile / "scripts")
    monkeypatch.setattr(
        dashboard, "shell_profiles", lambda: [ShellProfile("Test", shell, Shell.POSIX)]
    )

    class Window(QWidget):
        def addSubInterface(self, *args):
            pass

        def switchTo(self, view):
            pass

    monkeypatch.setattr(dashboard, "DashboardView", Window)
    catalogue = SnapshotCatalogue(tmp_path / "catalogue")
    controller = dashboard.DashboardController(catalogue)
    qtbot.addWidget(controller.view)
    runtime = controller.script_controller
    qtbot.waitUntil(runtime.workspace.view.isEnabled, timeout=5000)
    now = datetime.now(UTC)
    command = d.Command("cmd", "Echo", "Ada", now, now, "printf hello", "sh", shell)
    trigger = d.AutomaticTrigger("auto", "Auto", event=d.EventType.SNAPSHOT_CREATED)
    script = d.Script(
        "job",
        "Job",
        "Ada",
        now,
        now,
        (trigger, d.RunCommand("node", "Echo", command_id="cmd")),
        automatic_enabled=True,
    )
    runtime.model.store.save_many(tuple(DefinitionChange(item, None) for item in (command, script)))
    completed, errors = [], []
    runtime.model.service.finished.connect(lambda run_id, result: completed.append(result))
    runtime.model.delivery.failed.connect(lambda *args: errors.append(args))
    request = CatalogueEventRequest(d.EventType.SNAPSHOT_CREATED, catalogue.path_catalogue, "snap")

    def run():
        runtime.model.bridge.perform(
            catalogue,
            request,
            lambda: catalogue.create_snapshot(snap_id="snap", name="Original", directory_paths=[]),
        )

    thread = Thread(target=run)
    thread.start()
    qtbot.waitUntil(lambda: bool(completed) or bool(errors), timeout=8000)
    thread.join(5)
    assert not errors
    assert len(completed) == 1 and completed[0].status == d.ExecutionStatus.SUCCEEDED
    assert len(runtime.model.history.entries()) == 1
    runtime.workspace.pool.waitForDone(5000)
    runtime.model.delivery.pool.waitForDone(5000)
    runtime.model.service.pool.pool.waitForDone(5000)
