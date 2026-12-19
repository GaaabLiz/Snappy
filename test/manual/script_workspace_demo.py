"""Open the new script workspace with an isolated disposable profile.

Run from the project root: ``uv run python test/manual/script_workspace_demo.py``.
The fixture creates one mixed script and never uses the normal application data.
"""

import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from uuid import uuid4

from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget
from qfluentwidgets import (
    FluentIcon,
    NavigationItemPosition,
    PrimaryPushButton,
    qconfig,
    setTheme,
    setThemeColor,
)


def main():
    with TemporaryDirectory(prefix="snappy-script-workspace-") as temporary:
        root = Path(temporary).resolve()
        for name in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA"):
            os.environ[name] = str(root)
        from pylizlib.core.os.git import resolve_git
        from pylizlib.core.os.shells import Shell, ShellProfile
        from pylizlib.core.os.snap import SnapshotCatalogue

        from snappy.domain import script_definitions as d
        from snappy.model.script_management.definition_store import DefinitionChange
        from snappy.model.script_management.event_bridge import CatalogueEventRequest
        from snappy.model.script_management.repository_checkout import RepositoryCheckout
        from snappy.model.script_management.repository_edits import RepositoryEdits
        from snappy.model.script_management.repository_exchange import plan_repository_exchange
        from snappy.model.script_management.repository_operations import RepositoryOperations
        from snappy.model.script_management.runtime import ScriptRuntime
        from snappy.view.dashboard import DashboardView

        app = QApplication.instance() or QApplication(sys.argv)
        setThemeColor(qconfig.get(qconfig.themeColor), save=False)
        setTheme(qconfig.get(qconfig.themeMode), save=False)
        shell = shutil.which("sh")
        if not shell:
            raise RuntimeError("The fixture requires a POSIX shell")
        profile = root / "profile"
        profile.mkdir()
        catalogue = SnapshotCatalogue(root / "catalogue")
        runtime = ScriptRuntime(
            profile, catalogue, shells=(ShellProfile("Shell", shell, Shell.POSIX),)
        )
        now = datetime.now(timezone.utc)
        command = d.Command(
            "demo-command",
            "Example command",
            "Fixture",
            now,
            now,
            "printf 'Hello from the disposable script\\n'",
            "sh",
            shell,
        )
        interactive_command = d.Command(
            "demo-interactive-command",
            "Interactive input",
            "Fixture",
            now,
            now,
            'printf "Ready for input\\n"; read answer; printf "answer:%s\\n" "$answer"',
            "sh",
            shell,
            timeout_seconds=180,
            interactive=True,
        )
        script = d.Script(
            "demo-script",
            "Mixed example",
            "Fixture",
            now,
            now,
            (
                d.ManualTrigger("play", "Play"),
                d.AutomaticTrigger(
                    "auto", "On snapshot creation", event=d.EventType.SNAPSHOT_CREATED
                ),
                d.RunCommand("run", "Example command", command_id="demo-command"),
                d.RunCommand(
                    "interactive",
                    "Interactive input",
                    command_id="demo-interactive-command",
                ),
            ),
            automatic_enabled=True,
        )
        runtime.store.save_many(
            tuple(DefinitionChange(item, None) for item in (command, interactive_command, script))
        )
        git = resolve_git()
        checkout = RepositoryCheckout(runtime.store.repositories_dir, git).create(
            d.Repository("Fixture templates", now, now, "Disposable phase 9 walkthrough")
        )
        repository = RepositoryEdits(
            RepositoryOperations(runtime.store.repositories_dir, checkout.identity, git)
        )
        reviewed = repository.inspect()
        shared = plan_repository_exchange(d.Exchange(script, commands=(command,)), reviewed)
        repository.save(shared, expected_snapshot=reviewed)
        runtime.workspace.refresh()

        window = DashboardView()
        window.scripts_active = runtime.has_active_work
        window.close_script_editors = runtime.workspace.close_editors
        window.setWindowTitle("Scripts — disposable fixture")
        window.resize(1100, 700)
        window.addSubInterface(
            runtime.workspace.view,
            FluentIcon.COMMAND_PROMPT,
            "Scripts",
            NavigationItemPosition.TOP,
        )
        fixture_page = QWidget()
        fixture_page.setObjectName("Fixture")
        layout = QVBoxLayout(fixture_page)
        simulate = PrimaryPushButton("Simulate snapshot creation", fixture_page)
        layout.addWidget(simulate)
        window.addSubInterface(
            fixture_page,
            FluentIcon.APPLICATION,
            "Fixture",
            NavigationItemPosition.BOTTOM,
        )

        def simulate_event():
            snapshot_id = uuid4().hex[:12]
            request = CatalogueEventRequest(
                d.EventType.SNAPSHOT_CREATED, catalogue.path_catalogue, snapshot_id
            )

            def work():
                runtime.bridge.perform(
                    catalogue,
                    request,
                    lambda: catalogue.create_snapshot(
                        snap_id=snapshot_id, name="Fixture snapshot", directory_paths=[]
                    ),
                )

            Thread(target=work, daemon=True).start()

        simulate.clicked.connect(simulate_event)
        window.show()
        app.exec()
        runtime.workspace.pool.waitForDone(5000)
        runtime.delivery.pool.waitForDone(5000)
        runtime.service.pool.pool.waitForDone(5000)


if __name__ == "__main__":
    main()
