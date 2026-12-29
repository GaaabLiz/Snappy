import pytest
from PySide6.QtCore import Qt

from snappy.core.scripts import domain as d
from snappy.core.scripts.definitions.store import (
    ActionCatalogueOption,
    ActionSnapshotOption,
)
from snappy.view.scripts.editor import dialog as script_editor
from snappy.view.scripts.editor.dialog import ScriptEditor
from snappy.view.scripts.nodes.presentation import ACTION_CHOICES
from test.unit.test_script_editor import make_session


@pytest.fixture
def editor(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(script_editor, "choose_three", lambda *args: 2)
    _, session = make_session(tmp_path)
    catalogue = ActionCatalogueOption(
        "cat",
        "Catalogue",
        (ActionSnapshotOption("release", "Release", (("folder", "/local/folder"),)),),
    )
    widget = ScriptEditor(None, session, action_catalogues=(catalogue,))
    qtbot.addWidget(widget)
    widget.show()
    return widget


@pytest.mark.parametrize(
    ("node_type", "label"), [(node_type, label) for node_type, _, label, _ in ACTION_CHOICES]
)
def test_add_action_inserts_without_changing_tab_or_selection(
    editor, qtbot, monkeypatch, node_type, label
):
    editor._select_node("edit")
    editor._show_tab(0)

    def select(picker):
        assert not picker.yesButton.isEnabled()
        picker.search.setText(label)
        assert not picker.cards[node_type].isHidden()
        picker.cards[node_type].radio.setChecked(True)
        assert picker.yesButton.isEnabled()
        return True

    monkeypatch.setattr(script_editor.ScriptNodePicker, "exec", select)
    editor.add_node.click()
    node = editor.session.script.nodes[-1]
    assert type(node) is node_type
    assert editor.rail_tabs.checkedId() == 0
    assert editor.selected_node_index == 1
    assert node.id in editor.canvas.cards
    assert node.id in editor._problems
    center = editor.canvas.cards[node.id].sceneBoundingRect().center()
    editor.canvas.centerOn(center)
    qtbot.mouseClick(
        editor.canvas.viewport(), Qt.MouseButton.LeftButton, pos=editor.canvas.mapFromScene(center)
    )
    assert editor.rail_tabs.checkedId() == 1
    assert editor.node_pages.currentWidget().node.id == node.id


def test_json_draft_keeps_invalid_text_across_selection_and_blocks_save(editor):
    editor._add_action(d.SetJson, "Set JSON value")
    node = editor.session.script.nodes[-1]
    editor._select_node(node.id)
    form = editor.node_pages.currentWidget()
    target, fields = form.file_fields[d.SetJson]
    fields["value"].setText("{")
    assert len(editor._problems[node.id]) >= 3
    assert int(editor.issue_badge.text()) == len(editor._problems[node.id])
    assert not editor.save()
    assert editor.rail_tabs.checkedId() == 2
    editor.issue_layout.itemAt(1).widget().click()
    assert editor.node_pages.currentWidget() is form
    assert fields["value"].text() == "{"
    form._select(target["location"], d.FileLocation.WORKING_DIRECTORY)
    target["path"].setText("settings.json")
    fields["key"].setText("enabled")
    fields["value"].setText("true")
    assert node.id not in editor._problems
    assert editor.save()
    assert editor.session.script.nodes[-1].value is True


def test_select_snapshot_and_folder_by_name(editor, monkeypatch):
    from snappy.view.scripts.nodes import form as script_node_editor

    editor._select_node("edit")
    form = editor.node_pages.currentWidget()
    target, _ = form.file_fields[d.ReplaceText]
    form._select(target["location"], d.FileLocation.SNAPSHOT_FOLDER)
    labels = []

    def choose(_parent, _title, choices):
        labels.extend(choices)
        return choices[0]

    monkeypatch.setattr(script_node_editor, "choose_item", choose)
    for field, role in (
        ("catalogue_id", "catalogue"),
        ("snapshot_id", "snapshot"),
        ("folder_id", "folder"),
    ):
        form._choose_identity(target[field], role, False)
    target["path"].setText("settings.txt")
    assert labels == ["Catalogue · cat", "Release · release", "/local/folder · folder"]
    assert editor.session.script.nodes[-1].target == d.FileTarget(
        d.FileLocation.SNAPSHOT_FOLDER,
        "settings.txt",
        catalogue_id="cat",
        snapshot_id="release",
        folder_id="folder",
    )


def test_node_picker_modal_filters_and_cancels(editor, qtbot):
    picker_type = script_editor.ScriptNodePicker
    before = editor.session.script.nodes

    def interact():
        picker = editor.findChild(picker_type)
        try:
            assert picker.isVisible()
            assert picker.scroll_area.verticalScrollBar().maximum() > 0
            picker.cards[d.NodeValueType.STRING].radio.setChecked(True)
            assert picker.yesButton.isEnabled()
            picker.search.setText("nonexistent node")
            assert picker.empty.isVisible()
            assert not picker.yesButton.isEnabled()
            picker.search.clear()
            assert not picker.cards[d.NodeValueType.STRING].isHidden()
        finally:
            picker.cancelButton.click()

    from PySide6.QtCore import QTimer

    QTimer.singleShot(0, interact)
    editor.add_node.click()
    assert editor.session.script.nodes == before


def test_local_backup_configuration_switches_from_snapshot_to_absolute_folders(editor, tmp_path):
    editor._add_action(d.CreateBackup, "Create backup")
    node = editor.session.script.nodes[-1]
    editor._select_node(node.id)
    form = editor.node_pages.currentWidget()
    form.backup_source.setCurrentIndex(form.backup_source.findData(d.TargetSource.LOCAL_FOLDER))
    assert form.backup_type.isHidden()
    assert form.backup_local_folder.isVisible()
    assert not form.backup_include_previous_versions.isHidden()
    form.backup_local_folder.setText(str(tmp_path / "config"))
    form.backup_directory.setText(str(tmp_path / "archives"))
    assert editor.session.script.nodes[-1].source is d.TargetSource.LOCAL_FOLDER
    assert node.id not in editor._problems


def test_replacement_inspector_accepts_zip_directory_output(editor, tmp_path):
    editor._add_action(d.ExtractZip, "ZIP extraction")
    unzip = editor.session.script.nodes[-1]
    editor._add_action(d.ReplaceLocalEntry, "Replace file or folder")
    copy = editor.session.script.nodes[-1]
    editor._connect_data(unzip.id, copy.id)
    editor._select_node(copy.id)
    form = editor.node_pages.currentWidget()
    picker = form.binding_buttons["source_directory"]
    assert picker.isVisible()
    picker.menu().actions()[0].trigger()
    form.copy_relative.setText("config")
    form.copy_destination.setText(str(tmp_path / "config"))
    assert copy.id not in editor._problems
    assert editor.session.script.field_bindings[-1] == d.FieldBinding(
        copy.id, "source_directory", (d.OutputReference(unzip.id, "directory"),)
    )
