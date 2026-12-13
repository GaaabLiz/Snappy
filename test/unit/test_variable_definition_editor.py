from datetime import UTC, datetime

from PySide6.QtWidgets import QWidget

from snappy.domain.script_definitions import PreviousValue, Variable, VariableType
from snappy.view.variable_definition_editor import VariableDefinitionEditor


def test_create_empty_string_and_future_path(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    editor = VariableDefinitionEditor(parent)
    qtbot.addWidget(editor)
    editor.key.setText("TARGET")
    assert editor.validate() and editor.get_variable().value == ""
    editor.kind.setCurrentIndex(2)
    editor.value.setText("/future/file")
    assert editor.get_variable().value == "/future/file"


def test_type_change_filters_previous_values(qtbot):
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
    assert editor.suggestions.count() == 2
    editor.suggestions.setCurrentIndex(1)
    assert editor.value.text() == "3"
    assert editor.get_variable().value == 3
    editor.value.setText("wrong")
    assert not editor.validate()
    assert variable.value == "hello"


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
