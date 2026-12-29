"""Open the isolated definition dialogs with disposable example data.

Run from the repository root with ``uv run python test/manual/definition_editor_demo.py``.
Closing the window deletes only the temporary test profile created by this run.
"""

import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from pylizlib.core.os.shells import Shell, ShellProfile
from PySide6.QtWidgets import QApplication, QPushButton, QVBoxLayout, QWidget


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    with TemporaryDirectory(prefix="snappy-definition-demo-") as temporary:
        root = Path(temporary).resolve()
        for name in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA"):
            os.environ[name] = str(root)
        from snappy.core.scripts import domain as d
        from snappy.core.scripts.definitions.draft import DefinitionDraft
        from snappy.core.scripts.definitions.store import (
            DefinitionChange,
            DefinitionKind,
            DefinitionStore,
            LocalEnvironment,
        )
        from snappy.view.scripts.definitions import command as command_definition_editor
        from snappy.view.scripts.definitions import commands as scripts_commands
        from snappy.view.scripts.definitions.manager import DefinitionManagerDialog

        shell_path = shutil.which("sh") or shutil.which("cmd")
        if not shell_path:
            raise RuntimeError("The fixture needs an available sh or cmd shell profile")
        family = Shell.CMD if Path(shell_path).name.lower().startswith("cmd") else Shell.POSIX
        profile = ShellProfile("Fixture shell", shell_path, family)
        scripts_commands.shell_profiles = lambda: [profile]
        command_definition_editor.shell_profiles = lambda: [profile]
        environment = LocalEnvironment(frozenset({(family.value, shell_path)}), {})
        store = DefinitionStore(root, environment=environment)
        now = datetime.now(timezone.utc)
        variable = d.Variable(
            "DEMO_PATH",
            d.VariableType.PATH,
            "Fixture",
            now,
            now,
            value="/future/example",
            history=(d.PreviousValue("/future/example", now),),
        )
        command = d.Command(
            "demo-command",
            "Example command",
            "Fixture",
            now,
            now,
            "echo demo",
            family.value,
            shell_path,
            ("DEMO_PATH",),
        )
        script = d.Script(
            "demo-script",
            "Example automatic script",
            "Fixture",
            now,
            now,
            (
                d.AutomaticTrigger("auto", "Example event"),
                d.RunCommand("run", "Example command", command_id="demo-command"),
            ),
            automatic_enabled=True,
        )
        store.save_many(tuple(DefinitionChange(item, None) for item in (variable, command, script)))
        window = QWidget()
        window.setWindowTitle("Scripts: isolated definition fixture")
        window.resize(900, 700)
        layout = QVBoxLayout(window)
        for title, kind in (
            ("Variables", DefinitionKind.VARIABLE),
            ("Commands", DefinitionKind.COMMAND),
        ):
            button = QPushButton(title, window)
            button.clicked.connect(
                lambda checked=False, selected=kind: DefinitionManagerDialog(
                    window, DefinitionDraft(store), selected
                ).exec()
            )
            layout.addWidget(button)
        window.show()
        app.exec()


if __name__ == "__main__":
    main()
