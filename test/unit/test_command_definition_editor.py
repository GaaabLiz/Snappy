from datetime import UTC, datetime

from pylizlib.core.os.shells import Shell, ShellProfile
from PySide6.QtWidgets import QWidget

from snappy.core.scripts.domain import Command
from snappy.view.scripts.definitions import command as editor_module
from snappy.view.scripts.definitions import commands as scripts_commands

NOW = datetime(2026, 1, 1, tzinfo=UTC)
COMMAND = Command("cmd", "Prepare", "Ada", NOW, NOW, "echo hi", "sh", "/bin/sh")


def test_command_keeps_identity_and_validates_encoding(qtbot, monkeypatch):
    profiles = [ShellProfile("Shell", "/bin/sh", Shell.POSIX)]
    monkeypatch.setattr(scripts_commands, "shell_profiles", lambda: profiles)
    monkeypatch.setattr(editor_module, "shell_profiles", lambda: profiles)
    parent = QWidget()
    parent.resize(900, 800)
    qtbot.addWidget(parent)
    editor = editor_module.CommandDefinitionEditor(parent, (), COMMAND)
    assert editor.validate()
    assert editor.get_definition().id == "cmd"
    editor.output_encoding.setText("invalid-encoding-name")
    assert not editor.validate()


def test_saved_shell_must_be_available_locally(qtbot, monkeypatch):
    monkeypatch.setattr(scripts_commands, "shell_profiles", lambda: [])
    monkeypatch.setattr(editor_module, "shell_profiles", lambda: [])
    parent = QWidget()
    parent.resize(900, 800)
    qtbot.addWidget(parent)
    editor = editor_module.CommandDefinitionEditor(parent, (), COMMAND)
    assert not editor.validate()


def test_unknown_imported_shell_requires_local_choice(qtbot, monkeypatch):
    from dataclasses import replace

    profiles = [ShellProfile("Shell", "/bin/sh", Shell.POSIX)]
    monkeypatch.setattr(scripts_commands, "shell_profiles", lambda: profiles)
    monkeypatch.setattr(editor_module, "shell_profiles", lambda: profiles)
    parent = QWidget()
    parent.resize(900, 800)
    qtbot.addWidget(parent)
    editor = editor_module.CommandDefinitionEditor(parent, (), replace(COMMAND, shell="other"))
    assert not editor.validate()
    editor.shell.setCurrentIndex(0)
    assert editor.validate()
    assert editor.get_definition().shell == "sh"


def test_shareable_command_can_keep_saved_shell_unavailable_locally(qtbot, monkeypatch):
    monkeypatch.setattr(scripts_commands, "shell_profiles", lambda: [])
    monkeypatch.setattr(editor_module, "shell_profiles", lambda: [])
    parent = QWidget()
    parent.resize(900, 800)
    qtbot.addWidget(parent)
    editor = editor_module.CommandDefinitionEditor(parent, (), COMMAND, shareable=True)
    assert editor.validate()
    assert editor.get_definition().executable == COMMAND.executable
