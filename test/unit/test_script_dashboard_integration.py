from pathlib import Path

from pylizlib.core.os.snap import SnapshotCatalogue
from PySide6.QtWidgets import QWidget

from snappy.controller import dashboard
from snappy.model.script_management.event_bridge import CatalogueEventBridge
from snappy.model.script_management.runtime import ScriptRuntime


def test_dashboard_uses_one_new_script_runtime(qtbot, tmp_path, monkeypatch):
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
    qtbot.waitUntil(lambda: controller.script_runtime.workspace.view.isEnabled(), timeout=5000)
    assert isinstance(controller.script_runtime, ScriptRuntime)
    assert isinstance(controller.catalogue.scripts, CatalogueEventBridge)
    assert (
        controller.catalogue.scripts
        is controller.backup.scripts
        is controller.script_runtime.bridge
    )
    assert controller.scripts.view is controller.script_runtime.workspace.view
    assert Path(controller.script_runtime.store.root) == profile
    controller.script_runtime.workspace.pool.waitForDone(5000)
    controller.script_runtime.delivery.pool.waitForDone(5000)
    controller.script_runtime.service.pool.pool.waitForDone(5000)


def test_dashboard_event_bridge_runs_one_automatic_script(qtbot, tmp_path, monkeypatch):
    import shutil
    from datetime import UTC, datetime
    from threading import Thread

    import pytest
    from pylizlib.core.os.shells import Shell, ShellProfile

    from snappy.domain import script_definitions as d
    from snappy.model.script_management.definition_store import DefinitionChange
    from snappy.model.script_management.event_bridge import CatalogueEventRequest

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
    runtime = controller.script_runtime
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
    runtime.store.save_many(tuple(DefinitionChange(item, None) for item in (command, script)))
    completed, errors = [], []
    runtime.service.finished.connect(lambda run_id, result: completed.append(result))
    runtime.delivery.failed.connect(lambda *args: errors.append(args))
    request = CatalogueEventRequest(d.EventType.SNAPSHOT_CREATED, catalogue.path_catalogue, "snap")

    def run():
        runtime.bridge.perform(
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
    assert len(runtime.history.entries()) == 1
    runtime.workspace.pool.waitForDone(5000)
    runtime.delivery.pool.waitForDone(5000)
    runtime.service.pool.pool.waitForDone(5000)
