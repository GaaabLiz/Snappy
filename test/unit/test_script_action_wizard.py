"""Exercise the action wizard through the same controls used by the editor."""

from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QWidget
from qfluentwidgets import ListWidget

from snappy.domain import script_definitions as d
from snappy.model.script_management.definition_store import (
    ActionCatalogueOption,
    ActionSnapshotOption,
    definition_key,
)
from snappy.view import definition_manager, script_action_fields
from snappy.view.script_action_wizard import ScriptActionWizard
from test.unit.test_script_definitions import CMD
from test.unit.test_script_editor import make_session


@pytest.mark.parametrize(
    ("action_type", "values"),
    [
        (d.ReplaceText, {"find": "old", "replacement": "new"}),
        (d.ReplaceRegex, {"pattern": "old.*", "replacement": "new"}),
        (d.SetIni, {"section": "app", "key": "version", "value": "2"}),
        (d.SetJson, {"key": "version", "value": '{"number": 2}'}),
    ],
)
def test_file_action_steps_pick_snapshot_and_folder_by_name(
    qtbot, tmp_path, monkeypatch, action_type, values
):
    _, session = make_session(tmp_path)
    parent = QWidget()
    qtbot.addWidget(parent)
    snapshot = ActionSnapshotOption("snap-01", "Release backup", (("folder-01", "/work/app"),))
    catalogue = ActionCatalogueOption("cat-01", "Team catalogue", (snapshot,))
    wizard = ScriptActionWizard(parent, session.draft, catalogues=(catalogue,))
    qtbot.addWidget(wizard)
    wizard.type_cards[action_type].radio.setChecked(True)
    wizard.forward_button.click()
    assert wizard.pages.currentWidget() is wizard.details_page
    wizard.name.setText("Update release")
    wizard.description.setPlainText("Configuration update")
    wizard.forward_button.click()
    assert wizard.pages.currentWidget() is wizard.target_page
    target = wizard.target
    target.location.group.button(2).setChecked(True)

    labels = []

    def choose(dialog):
        entries = dialog.findChild(ListWidget)
        entries.setCurrentRow(0)
        labels.append(entries.currentItem().text())
        return 1

    monkeypatch.setattr(script_action_fields.FormDialog, "exec", choose)
    target.references.catalogue.button.click()
    target.references.snapshot.button.click()
    target.folder.button.click()
    assert labels == ["Team catalogue", "Release backup", "/work/app"]
    target.path.setText("config")
    wizard.forward_button.click()
    assert wizard.pages.currentWidget() is wizard.configure_page
    for key, text in values.items():
        widget = wizard.values[key]
        if isinstance(widget, script_action_fields.LineEdit):
            widget.setText(text)
        else:
            widget.setPlainText(text)
    wizard.forward_button.click()
    assert wizard.pages.currentWidget() is wizard.review_page
    assert "Release backup" in wizard.review_details.text()
    assert wizard.result_action is None
    wizard.forward_button.click()
    assert isinstance(wizard.result_action, action_type)
    assert wizard.result_action.target.folder_id == "folder-01"
    assert wizard.result_action.target.snapshot_id == "snap-01"


@pytest.mark.parametrize("confirm_action", [False, True])
def test_command_picker_can_create_and_select_from_the_script_draft(
    qtbot, tmp_path, monkeypatch, confirm_action
):
    _, session = make_session(tmp_path)
    parent = QWidget()
    qtbot.addWidget(parent)
    wizard = ScriptActionWizard(parent, session.draft)
    qtbot.addWidget(wizard)
    wizard.type_cards[d.RunCommand].radio.setChecked(True)
    wizard.forward_button.click()
    wizard.name.setText("Build project")

    def choose(dialog):
        assert dialog.select_command and not dialog.validate()
        dialog._add()
        dialog._command_choices.buttons()[0].setChecked(True)
        assert dialog.validate()
        return 1

    monkeypatch.setattr(definition_manager.DefinitionManagerDialog, "exec", choose)
    monkeypatch.setattr(
        definition_manager.DefinitionManagerDialog,
        "_editor",
        lambda *args, **kwargs: SimpleNamespace(exec=lambda: True, get_definition=lambda: CMD),
    )
    monkeypatch.setattr(
        definition_manager,
        "DependencyReviewDialog",
        lambda *args: SimpleNamespace(exec=lambda: True),
    )
    wizard.command_button.click()
    assert wizard.command_name.text() == CMD.name
    assert definition_key(CMD) in session.draft.changes
    wizard.forward_button.click()
    assert wizard.pages.currentWidget() is wizard.review_page
    if confirm_action:
        wizard.forward_button.click()
        assert wizard.result_action.command_id == CMD.id
        assert definition_key(CMD) in session.draft.changes
    else:
        wizard.reject()
        assert wizard.result_action is None
        assert definition_key(CMD) not in session.draft.changes


def test_backup_has_dedicated_source_and_type_choices(qtbot, tmp_path):
    _, session = make_session(tmp_path)
    parent = QWidget()
    qtbot.addWidget(parent)
    wizard = ScriptActionWizard(parent, session.draft)
    qtbot.addWidget(wizard)
    wizard.type_cards[d.CreateBackup].radio.setChecked(True)
    wizard.forward_button.click()
    wizard.name.setText("Archive local folders")
    wizard.forward_button.click()
    assert wizard.pages.currentWidget() is wizard.configure_page
    wizard.backup_source.group.button(1).setChecked(True)
    wizard.backup_type.group.button(1).setChecked(True)
    assert wizard.backup_references.isHidden()
    wizard.forward_button.click()
    assert "Snapshot from the trigger" in wizard.review_details.text()
    wizard.forward_button.click()
    assert wizard.result_action.source is d.TargetSource.EVENT
    assert wizard.result_action.backup_type is d.BackupType.LOCAL_FOLDERS


def test_create_linked_alert_adds_cable_with_only_a_reference(qtbot, tmp_path, monkeypatch):
    from dataclasses import replace

    from PySide6.QtCore import Qt

    from snappy.view.script_editor import ScriptEditor

    _, session = make_session(tmp_path)
    source = d.InputNode("input", "String", value_type=d.NodeValueType.STRING)
    session.update(name="", nodes=(session.script.nodes[0], source))
    editor = ScriptEditor(None, session)
    qtbot.addWidget(editor)
    editor.show()
    monkeypatch.setattr("snappy.view.script_editor.choose_three", lambda *args: 2)

    def complete(wizard):
        wizard.show()
        wizard.type_cards[d.ShowAlert].radio.setChecked(True)
        wizard.forward_button.click()
        wizard.name.setText("Alert")
        wizard.forward_button.click()
        assert wizard.pages.currentWidget() is wizard.input_page
        wizard.input_mode.group.button(1).setChecked(True)
        wizard.forward_button.click()
        assert wizard.pages.currentWidget() is wizard.input_page
        assert wizard.source_node.count() == 1
        wizard.source_node.setCurrentIndex(0)
        wizard.forward_button.click()
        assert wizard.pages.currentWidget() is wizard.configure_page
        picker = wizard.input_pickers["message"]
        assert picker.isVisible()
        qtbot.mouseClick(picker, Qt.MouseButton.LeftButton)
        menu = picker.menu()
        qtbot.waitUntil(menu.isVisible)
        row = menu.view.item(0)
        assert "Value (value)" in row.text()
        assert row.text().endswith("String")
        qtbot.mouseClick(
            menu.view.viewport(),
            Qt.MouseButton.LeftButton,
            pos=menu.view.visualItemRect(row).center(),
        )
        assert wizard.alert_message.toPlainText() == "{{string}}"
        wizard.forward_button.click()
        assert wizard.pages.currentWidget() is wizard.review_page
        with qtbot.waitSignal(wizard.accepted):
            wizard.forward_button.click()
        return wizard.result()

    monkeypatch.setattr(ScriptActionWizard, "exec", complete)
    editor._add_action()
    node = session.script.nodes[-1]
    assert isinstance(node, d.ShowAlert)
    link = d.DataLink(source.id, node.id)
    assert session.script.data_links == (link,)
    assert link in editor.canvas.cables
    binding = d.FieldBinding(node.id, "message", (d.OutputReference(source.id, "value"),))
    assert session.script.field_bindings == (binding,)

    from snappy.view.script_node_editor import ScriptNodeEditor

    wizard = ScriptNodeEditor(
        editor,
        node=node,
        allowed_types=(d.ShowAlert,),
        script=replace(session.script, name=""),
    )
    qtbot.addWidget(wizard)
    wizard.next_button.click()
    assert wizard.node_form.message.toPlainText() == "{{string}}"
    wizard.next_button.click()
    assert wizard.step == 2


@pytest.mark.parametrize(
    ("action_type", "field_name", "data_type"),
    [
        (d.CreateBackup, "snapshot", d.NodeValueType.SNAPSHOT),
        (d.ReplaceText, "path", d.NodeValueType.PATH),
        (d.SetJson, "value", d.NodeValueType.NUMBER),
    ],
)
def test_create_action_with_typed_source(qtbot, tmp_path, action_type, field_name, data_type):
    _, session = make_session(tmp_path)
    source = d.InputNode("source", "Param", value_type=data_type)
    session.update(nodes=(session.script.nodes[0], source))
    parent = QWidget()
    qtbot.addWidget(parent)
    wizard = ScriptActionWizard(parent, session.draft, script=session.script)
    qtbot.addWidget(wizard)
    wizard.type_cards[action_type].radio.setChecked(True)
    wizard.forward_button.click()
    wizard.name.setText("Typed")
    wizard.forward_button.click()
    wizard.input_mode.group.button(1).setChecked(True)
    wizard.source_node.setCurrentIndex(0)
    wizard.forward_button.click()
    if action_type is d.ReplaceText:
        wizard.input_pickers["path"].menu().actions()[0].trigger()
        wizard.forward_button.click()
        wizard.values["find"].setText("old")
    elif action_type is d.SetJson:
        wizard.target.path.setText(str(tmp_path / "example.json"))
        wizard.forward_button.click()
        wizard.values["key"].setText("port")
        wizard.input_pickers["value"].menu().actions()[0].trigger()
    else:
        wizard.input_pickers["snapshot"].menu().actions()[0].trigger()
    wizard.forward_button.click()
    assert wizard.pages.currentWidget() is wizard.review_page
    wizard.forward_button.click()
    assert wizard.result_links == (d.DataLink(source.id, wizard.result_action.id),)
    assert wizard.result_bindings == (
        d.FieldBinding(
            wizard.result_action.id, field_name, (d.OutputReference(source.id, "value"),)
        ),
    )


def test_install_action_uses_named_current_catalogue_snapshot(qtbot, tmp_path):
    _, session = make_session(tmp_path)
    parent = QWidget()
    qtbot.addWidget(parent)
    catalogue = ActionCatalogueOption(
        "current", "Current", (ActionSnapshotOption("release", "Release"),)
    )
    wizard = ScriptActionWizard(
        parent, session.draft, catalogues=(catalogue,), script=session.script
    )
    qtbot.addWidget(wizard)
    wizard.type_cards[d.InstallSnapshot].radio.setChecked(True)
    wizard.forward_button.click()
    wizard.name.setText("Install release")
    wizard.forward_button.click()
    assert wizard.pages.currentWidget() is wizard.configure_page
    assert wizard.install_references.snapshot.options == {"release": "Release"}
    wizard.forward_button.click()
    assert wizard.pages.currentWidget() is wizard.configure_page
    wizard.install_references.snapshot.value = "release"
    wizard.forward_button.click()
    assert wizard.pages.currentWidget() is wizard.review_page
    assert wizard.review_details.text() == "Release"
    wizard.forward_button.click()
    assert wizard.result_action.catalogue_id == "current"
    assert wizard.result_action.snapshot_id == "release"


def test_zip_wizard_links_archive_and_sets_custom_destination(qtbot, tmp_path):
    _, session = make_session(tmp_path)
    source = d.InputNode("source", "Archive", value_type=d.NodeValueType.PATH)
    session.update(nodes=(session.script.nodes[0], source))
    parent = QWidget()
    qtbot.addWidget(parent)
    wizard = ScriptActionWizard(parent, session.draft, script=session.script)
    qtbot.addWidget(wizard)
    wizard.type_cards[d.ExtractZip].radio.setChecked(True)
    wizard.forward_button.click()
    wizard.name.setText("Extract")
    wizard.forward_button.click()
    wizard.input_mode.group.button(1).setChecked(True)
    wizard.source_node.setCurrentIndex(0)
    wizard.forward_button.click()
    wizard.input_pickers["archive"].menu().actions()[0].trigger()
    settings = wizard.zip_fields
    settings.destination.setCurrentIndex(settings.destination.findData(d.ZipDestination.CUSTOM))
    settings.custom_directory.setText(str(tmp_path))
    settings.replace_contents.setChecked(True)
    wizard.forward_button.click()
    assert wizard.pages.currentWidget() is wizard.review_page
    wizard.forward_button.click()
    action = wizard.result_action
    assert action.custom_directory == str(tmp_path)
    assert action.replace_contents
    assert wizard.result_bindings == (
        d.FieldBinding(action.id, "archive", (d.OutputReference(source.id, "value"),)),
    )
