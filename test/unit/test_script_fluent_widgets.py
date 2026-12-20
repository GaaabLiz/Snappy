"""Guard the Scripts page, cards, and editors against unstyled controls."""

from datetime import UTC, datetime

from PySide6.QtWidgets import QSplitter, QWidget
from qfluentwidgets import (
    ComboBox,
    CommandBar,
    LineEdit,
    SimpleCardWidget,
    RadioButton,
    SwitchButton,
    TextEdit,
    TransparentDropDownPushButton,
)

from snappy.domain import script_definitions as d
from snappy.view.script_card import ScriptCard
from snappy.view.script_editor import ScriptEditor
from snappy.view.script_node_editor import ScriptNodeEditor
from snappy.view.script_workspace import ScriptWorkspace
from test.unit.test_script_editor import make_session


def test_workspace_and_cards_use_fluent_page_template(qtbot):
    now = datetime.now(UTC)
    script = d.Script(
        "job",
        "Build",
        "Ada",
        now,
        now,
        (d.ManualTrigger("play", "Play"), d.AutomaticTrigger("auto", "Auto")),
        automatic_enabled=True,
    )
    view = ScriptWorkspace()
    qtbot.addWidget(view)
    view.update_scripts((script,))

    assert isinstance(view.bar, CommandBar)
    assert isinstance(view.create_button, TransparentDropDownPushButton)
    assert isinstance(view.cards["job"], ScriptCard)
    assert isinstance(view.cards["job"], SimpleCardWidget)
    assert isinstance(view.cards["job"].enable_switch, SwitchButton)
    assert view.history_dialog is None


def test_script_and_node_editors_use_fluent_controls(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr("snappy.view.script_editor.choose_three", lambda *args: 2)
    _, session = make_session(tmp_path)
    editor = ScriptEditor(None, session)
    qtbot.addWidget(editor)
    assert isinstance(editor.splitter, QSplitter)
    assert isinstance(editor.name, LineEdit)
    assert isinstance(editor.description, TextEdit)
    assert isinstance(editor.notes, TextEdit)
    assert isinstance(editor.icon, ComboBox)
    assert isinstance(editor.color, ComboBox)
    assert isinstance(editor.automatic_choices.checkedButton(), RadioButton)
    assert len(editor.canvas.cards) == 2

    parent = QWidget()
    qtbot.addWidget(parent)
    node = ScriptNodeEditor(parent)
    qtbot.addWidget(node)
    assert isinstance(node.node_form.kind, ComboBox)
    assert isinstance(node.node_form.name, LineEdit)
    assert isinstance(node.node_form.backup_source, ComboBox)
    editor.close()
