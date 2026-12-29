from datetime import UTC, datetime

from PySide6.QtWidgets import QWidget

from snappy.core.scripts.domain import PreviousValue, Variable, VariableType
from snappy.view.scripts.definitions import variable as variable_definition_editor
from snappy.view.scripts.definitions.variable import VariableDefinitionEditor


def test_create_empty_string_and_future_path(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    editor = VariableDefinitionEditor(parent)
    qtbot.addWidget(editor)
    assert editor.previous_value_button.isHidden()
    editor.key.setText("TARGET")
    assert editor.validate() and editor.get_variable().value == ""
    editor.kind.setCurrentIndex(2)
    editor.value.setText("/future/file")
    assert editor.get_variable().value == "/future/file"


def test_type_change_filters_and_selects_previous_values(qtbot, monkeypatch):
    now = datetime(2026, 1, 1, tzinfo=UTC)
    variable = Variable(
        "ITEM",
        VariableType.STRING,
        "Ada",
        now,
        now,
        value="hello",
        history=(PreviousValue("hello", now), PreviousValue(3, now)),
    )
    parent = QWidget()
    qtbot.addWidget(parent)
    editor = VariableDefinitionEditor(parent, variable)
    qtbot.addWidget(editor)
    editor.kind.setCurrentIndex(1)

    class PreviousValueDialog:
        def __init__(self, _title, items, *_args, **_kwargs):
            self.items = tuple(items)
            self.selected = None

        def exec(self):
            self.selected = self.items[0][0]
            return True

    monkeypatch.setattr(variable_definition_editor, "ReferenceDialog", PreviousValueDialog)
    assert not editor.previous_value_button.isHidden()
    editor.previous_value_button.click()
    assert editor.value.text() == "3"
    assert editor.get_variable().value == 3
    editor.value.setText("wrong")
    assert not editor.validate()
    assert variable.value == "hello"


def test_number_field_rejects_non_numeric_input_and_accepts_lowercase_key(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    editor = VariableDefinitionEditor(parent)
    qtbot.addWidget(editor)
    editor.key.setText("serial")
    editor.kind.setCurrentIndex(1)
    editor.show()
    editor.value.setFocus()
    qtbot.keyClicks(editor.value, "56x.25")

    assert editor.value.text() == "56.25"
    assert editor.validate()
    variable = editor.get_variable()
    assert variable.key == "serial"
    assert variable.value == 56.25


def test_select_folder_path(qtbot, monkeypatch):
    from PySide6.QtWidgets import QFileDialog

    parent = QWidget()
    qtbot.addWidget(parent)
    editor = VariableDefinitionEditor(parent)
    editor.key.setText("TARGET")
    editor.kind.setCurrentIndex(2)
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *args: "/chosen/folder")
    editor._choose_folder()
    assert editor.get_variable().value == "/chosen/folder"


def test_shared_variable_omits_value_until_explicitly_included(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    editor = VariableDefinitionEditor(parent, shareable=True)
    editor.key.setText("COUNT")
    editor.kind.setCurrentIndex(1)
    assert editor.validate()
    assert editor.get_variable().value is None
    assert not editor.value.isEnabled()
    editor.include_value.setChecked(True)
    editor.value.setText("12")
    assert editor.validate()
    assert editor.get_variable().value == 12
    assert editor.get_variable().history == ()


def test_shared_existing_history_is_preserved_when_value_omitted(qtbot):
    now = datetime(2026, 1, 1, tzinfo=UTC)
    variable = Variable(
        "ITEM",
        VariableType.STRING,
        "Ada",
        now,
        now,
        value="value",
        history=(PreviousValue("old", now),),
    )
    parent = QWidget()
    qtbot.addWidget(parent)
    editor = VariableDefinitionEditor(parent, variable, shareable=True)
    assert editor.include_value.isChecked()
    editor.include_value.setChecked(False)
    result = editor.get_variable()
    assert result.value is None
    assert result.history == variable.history


def test_shared_value_change_does_not_add_implicit_history(qtbot):
    now = datetime(2026, 1, 1, tzinfo=UTC)
    variable = Variable("ITEM", VariableType.STRING, "Ada", now, now, value="old", history=())
    parent = QWidget()
    qtbot.addWidget(parent)
    editor = VariableDefinitionEditor(parent, variable, shareable=True)
    editor.value.setText("new")
    result = editor.get_variable()
    assert result.value == "new"
    assert result.history == ()
