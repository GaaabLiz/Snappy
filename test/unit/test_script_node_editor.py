from datetime import UTC, datetime

import pytest
from PySide6.QtWidgets import QWidget

from snappy.core.scripts import domain as d
from snappy.view.scripts.nodes.form import ScriptNodeForm


def test_manual_and_command_nodes_keep_identity(qtbot):
    now = datetime.now(UTC)
    command = d.Command("cmd", "Echo", "Ada", now, now, "echo hi", "sh", "/bin/sh")
    parent = QWidget()
    qtbot.addWidget(parent)
    editor = ScriptNodeForm(parent, (command,), d.RunCommand("node", "Run", command_id="cmd"))
    result = editor.get_node()
    assert result.id == "node"
    assert result.command_id == "cmd"


def test_json_node_preserves_native_value(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    editor = ScriptNodeForm(parent, node=d.SetJson("json", "JSON"))
    editor.name.setText("JSON")
    target, fields = editor.file_fields[d.SetJson]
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


def test_invalid_target_is_reported_in_node_panel(qtbot, monkeypatch):
    parent = QWidget()
    qtbot.addWidget(parent)
    parent.show()
    editor = ScriptNodeForm(parent, node=d.ReplaceText("replace", "Replace"))
    editor.show()
    editor.name.setText("Replace")
    target, fields = editor.file_fields[d.ReplaceText]
    target["location"].setCurrentIndex(
        target["location"].findData(d.FileLocation.WORKING_DIRECTORY)
    )
    target["path"].setText("../outside.txt")
    fields["find"].setText("old")
    warnings = []
    monkeypatch.setattr(editor, "show_error", lambda *args: warnings.append(args))
    assert not editor.validate()
    assert editor.isVisible()
    assert warnings
    editor.close()
    qtbot.waitUntil(lambda: not editor.isVisible())


def test_local_file_picker_keeps_path_when_cancelled(qtbot, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QFileDialog

    parent = QWidget()
    qtbot.addWidget(parent)
    editor = ScriptNodeForm(parent, node=d.ReplaceText("replace", "Replace"))
    target, _ = editor.file_fields[d.ReplaceText]
    path = str(tmp_path / "settings.txt")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (path, ""))
    editor._choose_local_file(target["path"])
    assert target["path"].text() == path
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: ("", ""))
    editor._choose_local_file(target["path"])
    assert target["path"].text() == path


def test_snapshot_selection_appends_without_duplicates(qtbot, monkeypatch):
    from snappy.view.scripts.nodes import form as script_node_editor

    parent = QWidget()
    qtbot.addWidget(parent)
    editor = ScriptNodeForm(
        parent,
        node=d.AutomaticTrigger("event", "Event"),
        catalogues={"catalogue": frozenset({"one", "two"})},
    )
    editor.snapshot_ids.setText("one")
    monkeypatch.setattr(script_node_editor, "choose_item", lambda *args: "two")
    editor._choose_identity(editor.snapshot_ids, "snapshot", True)
    editor._choose_identity(editor.snapshot_ids, "snapshot", True)
    assert editor.snapshot_ids.text() == "one, two"
    monkeypatch.setattr(script_node_editor, "choose_item", lambda *args: "catalogue")
    editor._choose_identity(editor.catalogue, "catalogue", False)
    assert editor.catalogue.text() == "catalogue"


def test_long_node_form_scrolls_inside_small_editor(qtbot):
    from qfluentwidgets import SingleDirectionScrollArea

    parent = QWidget()
    parent.resize(760, 580)
    qtbot.addWidget(parent)
    parent.show()
    editor = ScriptNodeForm(parent, node=d.ReplaceText("replace", "Replace"))
    editor.show()
    scroll = editor.findChild(SingleDirectionScrollArea)
    assert scroll.isVisible()
    target, _ = editor.file_fields[d.ReplaceText]
    assert target["path"].height() >= 25
    editor.close()
    qtbot.waitUntil(lambda: not editor.isVisible())


def test_local_backup_previous_versions_setting_is_editable(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    node = d.CreateBackup(
        "backup",
        "Backup",
        source=d.TargetSource.LOCAL_FOLDER,
        include_previous_versions=True,
    )
    editor = ScriptNodeForm(parent, node=node)

    assert editor.backup_include_previous_versions.isChecked()
    first = editor.get_node()
    assert isinstance(first, d.CreateBackup) and first.include_previous_versions is True
    editor.backup_include_previous_versions.setChecked(False)
    second = editor.get_node()
    assert isinstance(second, d.CreateBackup) and second.include_previous_versions is False
