from datetime import UTC, datetime

import pytest
from PySide6.QtWidgets import QWidget

from snappy.domain import script_definitions as d
from snappy.view.script_node_editor import ScriptNodeEditor


def test_manual_and_command_nodes_keep_identity(qtbot):
    now = datetime.now(UTC)
    command = d.Command("cmd", "Echo", "Ada", now, now, "echo hi", "sh", "/bin/sh")
    parent = QWidget()
    qtbot.addWidget(parent)
    editor = ScriptNodeEditor(parent, (command,), d.RunCommand("node", "Run", command_id="cmd"))
    qtbot.addWidget(editor)
    result = editor.get_node()
    assert result.id == "node"
    assert result.command_id == "cmd"


def test_json_node_preserves_native_value(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    editor = ScriptNodeEditor(parent)
    qtbot.addWidget(editor)
    editor.kind.setCurrentIndex(6)
    editor.name.setText("JSON")
    target, fields = editor.file_fields[3]
    target["location"].setCurrentIndex(
        target["location"].findData(d.FileLocation.WORKING_DIRECTORY)
    )
    target["path"].setText("settings.json")
    fields["key"].setText("enabled")
    fields["value"].setText("true")
    result = editor.get_node()
    assert result.value is True
    assert result.target.path == "settings.json"
    fields["value"].setText("NaN")
    with pytest.raises(ValueError):
        editor.get_node()
