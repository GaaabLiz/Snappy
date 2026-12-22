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
    result = editor.get_node()
    assert result.id == "node"
    assert result.command_id == "cmd"


def test_json_node_preserves_native_value(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    editor = ScriptNodeEditor(parent)
    editor.node_form._select(editor.node_form.kind, d.SetJson)
    editor.node_form.name.setText("JSON")
    target, fields = editor.node_form.file_fields[d.SetJson]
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


def test_invalid_target_keeps_node_dialog_open(qtbot, monkeypatch):
    parent = QWidget()
    qtbot.addWidget(parent)
    parent.show()
    editor = ScriptNodeEditor(parent)
    editor.show()
    editor.node_form._select(editor.node_form.kind, d.ReplaceText)
    editor.node_form.name.setText("Replace")
    target, fields = editor.node_form.file_fields[d.ReplaceText]
    target["location"].setCurrentIndex(
        target["location"].findData(d.FileLocation.WORKING_DIRECTORY)
    )
    target["path"].setText("../outside.txt")
    fields["find"].setText("old")
    warnings = []
    monkeypatch.setattr(editor.node_form, "show_error", lambda *args: warnings.append(args))
    assert not editor.validate()
    assert editor.isVisible()
    assert warnings
    editor.reject()
    qtbot.waitUntil(lambda: not editor.isVisible())


def test_local_file_picker_keeps_path_when_cancelled(qtbot, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QFileDialog

    parent = QWidget()
    qtbot.addWidget(parent)
    editor = ScriptNodeEditor(parent)
    editor.node_form._select(editor.node_form.kind, d.ReplaceText)
    target, _ = editor.node_form.file_fields[d.ReplaceText]
    path = str(tmp_path / "settings.txt")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (path, ""))
    editor.node_form._choose_local_file(target["path"])
    assert target["path"].text() == path
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: ("", ""))
    editor.node_form._choose_local_file(target["path"])
    assert target["path"].text() == path


def test_snapshot_selection_appends_without_duplicates(qtbot, monkeypatch):
    from snappy.view import script_node_editor

    parent = QWidget()
    qtbot.addWidget(parent)
    editor = ScriptNodeEditor(parent, catalogues={"catalogue": frozenset({"one", "two"})})
    editor.node_form.snapshot_ids.setText("one")
    monkeypatch.setattr(script_node_editor, "choose_item", lambda *args: "two")
    editor.node_form._choose_identity(editor.node_form.snapshot_ids, "snapshot", True)
    editor.node_form._choose_identity(editor.node_form.snapshot_ids, "snapshot", True)
    assert editor.node_form.snapshot_ids.text() == "one, two"
    monkeypatch.setattr(script_node_editor, "choose_item", lambda *args: "catalogue")
    editor.node_form._choose_identity(editor.node_form.catalogue, "catalogue", False)
    assert editor.node_form.catalogue.text() == "catalogue"


def test_long_node_form_scrolls_inside_small_editor(qtbot):
    from qfluentwidgets import SingleDirectionScrollArea

    parent = QWidget()
    parent.resize(760, 580)
    qtbot.addWidget(parent)
    parent.show()
    editor = ScriptNodeEditor(parent)
    editor.show()
    editor.node_form._select(editor.node_form.kind, d.ReplaceText)
    editor._show_step(1)
    scroll = editor.findChild(SingleDirectionScrollArea)
    assert scroll.isVisible()
    target, _ = editor.node_form.file_fields[d.ReplaceText]
    assert target["path"].height() >= 25
    editor.reject()
    qtbot.waitUntil(lambda: not editor.isVisible())
