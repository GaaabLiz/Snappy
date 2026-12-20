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
