import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtCore import Qt
from qfluentwidgets import ComboBox, MessageBox

from snappy.application.app import AppSettings
from snappy.core.catalogue.custom_fields import CustomField
from snappy.core.snap import Snapshot
from snappy.model import setting
from snappy.model.catalogue import commands as catalogue_commands
from snappy.view.catalogue.editing.details import TabDetails
from snappy.view.settings.custom_fields import CustomFieldEditor, CustomFieldsDialog


def test_legacy_and_enum_settings_round_trip():
    serializer = AppSettings.snap_custom_data.serializer
    fields = serializer.deserialize(
        ["Owner", {"key": "Environment", "type": "enum", "values": ["Dev", "Prod"]}]
    )
    assert fields == (CustomField("Owner"), CustomField("Environment", "enum", ("Dev", "Prod")))
    assert serializer.serialize(fields) == [
        {"key": "Owner", "type": "text"},
        {"key": "Environment", "type": "enum", "values": ["Dev", "Prod"]},
    ]
    assert serializer.deserialize(serializer.serialize(fields)) == fields


def test_save_fields_publishes_to_disk_before_updating_profile(monkeypatch, qtbot, tmp_path):
    option = AppSettings.snap_custom_data
    path = tmp_path / "Settings.json"
    old_settings = {option.group: {option.name: ["Owner"], "Other setting": True}}
    path.write_text(json.dumps(old_settings))
    app = SimpleNamespace(file=path, toDict=lambda: old_settings, set=Mock())
    monkeypatch.setattr(setting, "app_settings", app)
    model = setting.SettingModel(None)
    fields = (CustomField("Environment", "enum", ("Dev", "Prod")),)

    with qtbot.waitSignal(model.custom_fields_saved) as saved:
        model.save_custom_fields(fields)

    assert saved.signal_triggered
    stored = json.loads(path.read_text())
    assert stored[option.group]["Other setting"]
    assert option.serializer.deserialize(stored[option.group][option.name]) == fields
    app.set.assert_called_once_with(option, fields, save=False)

    app.set.reset_mock()
    app.file = tmp_path
    with pytest.raises(OSError):
        model.save_custom_fields(())
    app.set.assert_not_called()
    assert json.loads(path.read_text()) == stored


def test_editor_requires_a_key_and_nonempty_enum_values(qtbot):
    editor = CustomFieldEditor({"Owner"})
    qtbot.addWidget(editor)
    editor.key.setText("Owner")
    editor.accept()
    assert editor.result_field is None
    editor.key.setText("Environment")
    editor.kind.setCurrentIndex(1)
    editor.accept()
    assert editor.result_field is None
    editor.option_input.setText("Prod")
    editor._add_option()
    editor.option_input.setText("Prod")
    editor._add_option()
    assert editor.options.count() == 1
    editor.option_input.clear()
    editor.accept()
    assert editor.result_field == CustomField("Environment", "enum", ("Prod",))


def test_definition_removal_is_staged_and_failed_save_retains_draft(qtbot):
    save = Mock(side_effect=OSError("Disk full"))
    dialog = CustomFieldsDialog((CustomField("Owner"),), save)
    qtbot.addWidget(dialog)
    assert not dialog.remove.isEnabled()
    dialog.table.selectRow(0)
    assert dialog.remove.isEnabled()
    dialog.remove.click()
    assert dialog.table.rowCount() == 0
    save.assert_not_called()
    dialog.accept()
    assert "Disk full" in dialog.error.text()
    assert dialog.result() == 0
    dialog.reject()
    save.assert_called_once_with(())


def test_enum_form_preserves_historical_data_and_supports_explicit_clear(qtbot, monkeypatch):
    fields = (CustomField("Environment", "enum", ("Dev", "Prod")), CustomField("Note"))
    new = TabDetails(custom_fields=fields)
    qtbot.addWidget(new)
    combo = new.custom_data_inputs["Environment"]
    assert isinstance(combo, ComboBox)
    assert new.get_custom_data() == {"Note": ""}
    combo.setCurrentIndex(combo.findData("Prod"))
    assert new.get_custom_data()["Environment"] == "Prod"

    snapshot = Snapshot("sample", "Sample", "", data={"Environment": "Legacy", "Hidden": "keep"})
    edit = TabDetails(snapshot, custom_fields=fields)
    qtbot.addWidget(edit)
    combo = edit.custom_data_inputs["Environment"]
    assert isinstance(combo, ComboBox)
    assert "Legacy" in combo.currentText()
    assert edit.get_custom_data()["Environment"] == "Legacy"

    catalogue = Mock()
    monkeypatch.setattr(catalogue_commands, "log_action", Mock())
    form = {
        "name": "Renamed",
        "desc": "",
        "tags": [],
        "custom_data": edit.get_custom_data(),
        "directories_changed": False,
        "directories": [],
    }
    catalogue_commands.edit_snapshot(catalogue, snapshot, form)
    assert catalogue.update_snapshot_with_result.call_args.kwargs["data_updates"] is None
    assert "data_remove" not in catalogue.update_snapshot_with_result.call_args.kwargs

    combo.setCurrentIndex(0)
    form["custom_data"] = edit.get_custom_data()
    form["custom_data_remove"] = edit.get_removed_custom_keys()
    catalogue_commands.edit_snapshot(catalogue, snapshot, form)
    assert catalogue.update_snapshot_with_result.call_args.kwargs["data_remove"] == ("Environment",)


def test_table_edits_definition_and_saves_order(qtbot, monkeypatch):
    save = Mock()
    dialog = CustomFieldsDialog((CustomField("Owner"),), save)
    qtbot.addWidget(dialog)

    def choose_field(editor):
        if not editor.key.isReadOnly():
            editor.key.setText("Environment")
        editor.kind.setCurrentIndex(1)
        editor.options.addItems(["Dev", "Prod"])
        editor.accept()
        return editor.result()

    monkeypatch.setattr(CustomFieldEditor, "exec", choose_field)
    dialog._edit_field()
    dialog.table.cellDoubleClicked.emit(0, 0)
    assert dialog.table.item(0, 2).text() == "Dev, Prod"
    assert dialog.table.item(1, 0).text() == "Environment"
    save.assert_not_called()
    dialog.accept()
    save.assert_called_once_with(
        (
            CustomField("Owner", "enum", ("Dev", "Prod")),
            CustomField("Environment", "enum", ("Dev", "Prod")),
        )
    )


def test_clicking_empty_tags_opens_a_parented_message(qtbot, monkeypatch):
    details = TabDetails(tags=[])
    qtbot.addWidget(details)
    parents = []

    def dismiss(box):
        parents.append(box.parentWidget())
        return 0

    monkeypatch.setattr(MessageBox, "exec", dismiss)
    qtbot.mouseClick(details.form_tags_input, Qt.MouseButton.LeftButton)
    assert parents == [details.window()]
