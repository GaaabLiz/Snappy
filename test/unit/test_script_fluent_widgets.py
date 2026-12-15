"""Guard the script workspace against regressions to unstyled controls."""

from PySide6.QtWidgets import QWidget
from qfluentwidgets import CheckBox, ComboBox, LineEdit, ListWidget, PushButton, SegmentedWidget

from snappy.view.script_editor import ScriptEditor
from snappy.view.script_node_editor import ScriptNodeEditor
from snappy.view.script_workspace import ScriptWorkspace
from test.unit.test_script_editor import make_session


def test_workspace_uses_fluent_controls(qtbot):
    view = ScriptWorkspace()
    qtbot.addWidget(view)
    assert isinstance(view.script_list, ListWidget)
    assert isinstance(view.run_list, ListWidget)
    assert isinstance(view.automatic, CheckBox)
    assert all(isinstance(getattr(view, name), PushButton) for name in ("create", "play", "stop"))


def test_script_and_node_editors_use_fluent_controls(qtbot, tmp_path, monkeypatch):
    _, session = make_session(tmp_path)
    editor = ScriptEditor(None, session)
    qtbot.addWidget(editor)
    assert isinstance(editor.tabs, SegmentedWidget)
    assert isinstance(editor.name, LineEdit)
    assert isinstance(editor.node_list, ListWidget)
    editor.tabs.setCurrentItem("nodes")
    assert editor.pages.currentIndex() == 1
    editor.tabs.setCurrentItem("information")
    assert editor.pages.currentIndex() == 0

    parent = QWidget()
    qtbot.addWidget(parent)
    node = ScriptNodeEditor(parent)
    qtbot.addWidget(node)
    assert isinstance(node.kind, ComboBox)
    assert isinstance(node.name, LineEdit)
    assert isinstance(node.backup_source, ComboBox)
    monkeypatch.setattr("snappy.view.script_editor.choose_three", lambda *args: 2)
    editor.close()
