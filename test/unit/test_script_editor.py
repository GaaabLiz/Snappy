from datetime import UTC, datetime

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication
from qfluentwidgets import (
    CaptionLabel,
    FluentStyleSheet,
    StrongBodyLabel,
    renderQss,
)

from snappy.domain import script_definitions as d
from snappy.model.script_management.definition_draft import DefinitionDraft
from snappy.model.script_management.definition_store import DefinitionStore
from snappy.model.script_management.script_editing import ScriptEditingSession
from snappy.view import script_editor
from snappy.view.script_editor import ScriptEditor


@pytest.fixture(autouse=True)
def discard_unsaved_editor_on_teardown(monkeypatch):
    """Keep cleanup noninteractive even if an assertion fails before closing."""
    monkeypatch.setattr(script_editor, "choose_three", lambda *args: 2)


def make_session(tmp_path):
    now = datetime.now(UTC)
    script = d.Script(
        "job",
        "Job",
        "Ada",
        now,
        now,
        (
            d.ManualTrigger("play", "Play"),
            d.ReplaceText(
                "edit",
                "Edit",
                target=d.FileTarget(d.FileLocation.LOCAL, str(tmp_path / "a.txt")),
                find="old",
                replacement="new",
            ),
        ),
    )
    store = DefinitionStore(tmp_path)
    return store, ScriptEditingSession(DefinitionDraft(store), script)


def test_save_keeps_editor_open_and_refreshes_base(qtbot, tmp_path):
    store, session = make_session(tmp_path)
    editor = ScriptEditor(None, session)
    qtbot.addWidget(editor)
    editor.show()
    card = editor.canvas.cards["play"].widget()
    assert any(
        label.toolTip() == script_editor.tr("Manual start")
        for label in card.findChildren(StrongBodyLabel)
    )
    assert editor.canvas.cards["play"].y() == 0
    assert editor.canvas.cards["edit"].y() > editor.canvas.cards["play"].y()
    assert card.findChild(CaptionLabel, "nodeKindBadge").text() == "Trigger"
    action = editor.canvas.cards["edit"].widget()
    assert action.findChild(CaptionLabel, "nodeKindBadge").text() == "Action"
    assert editor.save()
    assert editor.isVisible()
    assert editor.windowModality() == Qt.WindowModality.ApplicationModal
    assert editor.header_title.text() == "Edit script"
    assert editor.header_name.toolTip() == session.script.name
    assert editor.cancel_button.text() == "Close"
    assert editor.save_status.text() == "Saved"
    header = editor.header_title.parentWidget()
    assert header.geometry().bottom() < editor.splitter.geometry().top()
    assert not session.dirty
    editor.name.setText("Changed")
    assert session.dirty and editor.windowTitle().endswith("*")
    assert editor.save_status.text() == "Unsaved changes"
    assert editor.save()
    assert store.snapshot().definitions[session.key].definition.name == "Changed"
    assert editor.isVisible()
    editor.close()


def test_close_cancel_and_discard(qtbot, tmp_path, monkeypatch):
    store, session = make_session(tmp_path)
    editor = ScriptEditor(None, session)
    qtbot.addWidget(editor)
    editor.show()
    monkeypatch.setattr(script_editor, "choose_three", lambda *args: 0)
    editor.close()
    assert editor.isVisible()
    monkeypatch.setattr(script_editor, "choose_three", lambda *args: 2)
    editor.close()
    assert not editor.isVisible()
    assert not store.snapshot().definitions


def test_conflicting_save_keeps_editor_and_draft(qtbot, tmp_path, monkeypatch):
    store, first_session = make_session(tmp_path)
    first_session.save()
    stale = ScriptEditingSession(DefinitionDraft(store), first_session.script)
    first_session.update(name="Published")
    first_session.save()
    editor = ScriptEditor(None, stale)
    qtbot.addWidget(editor)
    editor.show()
    editor.name.setText("Unsaved")
    warnings = []
    monkeypatch.setattr(script_editor, "show_message", lambda *args: warnings.append(args))
    assert not editor.save()
    assert warnings and editor.isVisible() and stale.script.name == "Unsaved"
    monkeypatch.setattr(script_editor, "choose_three", lambda *args: 2)
    editor.close()


def test_working_directory_picker_updates_draft(qtbot, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog

    _, session = make_session(tmp_path)
    editor = ScriptEditor(None, session)
    qtbot.addWidget(editor)
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *args: str(tmp_path))
    assert editor.directory_fields.isHidden()
    editor.directory_choices.button(1).setChecked(True)
    assert not editor.directory_fields.isHidden()
    assert editor.save_button.isEnabled()
    assert not editor.save()
    editor.choose_directory.click()
    assert session.script.working_directory == str(tmp_path)
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *args: "")
    editor.choose_directory.click()
    assert session.script.working_directory == str(tmp_path)
    editor.directory_choices.button(0).setChecked(True)
    assert editor.directory_fields.isHidden()
    assert session.script.working_directory == ""
    editor.error_choices.button(0).setChecked(True)
    editor.automatic_choices.button(1).setChecked(True)
    assert not session.script.stop_on_error and session.script.automatic_enabled
    monkeypatch.setattr(script_editor, "choose_three", lambda *args: 2)
    editor.close()


def test_editor_uses_fluent_dialog_surface(qtbot, tmp_path, monkeypatch):
    _, session = make_session(tmp_path)
    editor = ScriptEditor(None, session)
    qtbot.addWidget(editor)

    assert editor.styleSheet() == renderQss(FluentStyleSheet.DIALOG.content())
    assert "QDialog {" in editor.styleSheet()
    assert "background-color:" in editor.styleSheet()
    monkeypatch.setattr(script_editor, "choose_three", lambda *args: 2)
    editor.close()


def test_canvas_drag_and_menu_order_persist_in_script(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(script_editor, "choose_three", lambda *args: 2)
    from dataclasses import replace

    store, session = make_session(tmp_path)
    session.put_node(replace(session.script.nodes[1], id="second", name="Second"))
    editor = ScriptEditor(None, session)
    qtbot.addWidget(editor)
    editor.show()
    qtbot.waitExposed(editor)
    canvas = editor.canvas
    source = canvas.mapFromScene(canvas.cards["second"].sceneBoundingRect().center())
    destination = canvas.mapFromScene(canvas.cards["edit"].sceneBoundingRect().center())
    qtbot.mousePress(canvas.viewport(), Qt.MouseButton.LeftButton, pos=source)
    qtbot.mouseMove(canvas.viewport(), pos=destination)
    qtbot.mouseRelease(canvas.viewport(), Qt.MouseButton.LeftButton, pos=destination)
    assert [node.id for node in session.script.nodes] == ["play", "second", "edit"]
    assert canvas.cards["second"].y() < canvas.cards["edit"].y()
    edit = canvas.cards["edit"]
    pos = canvas.mapFromScene(edit.sceneBoundingRect().center())
    qtbot.mouseClick(canvas.viewport(), Qt.MouseButton.RightButton, pos=pos)
    qtbot.waitUntil(lambda: editor.node_menu is not None and editor.node_menu.isVisible())
    menu = editor.node_menu
    move_up = next(action for action in menu.actions() if action.text() == "Move up")
    menu.close()
    move_up.trigger()
    pos = canvas.mapFromScene(canvas.cards["edit"].sceneBoundingRect().center())
    qtbot.mouseDClick(canvas.viewport(), Qt.MouseButton.LeftButton, pos=pos)
    assert editor.rail_tabs.checkedId() == 1
    assert editor.node_pages.currentWidget().node.id == "edit"
    assert [node.id for node in session.script.nodes] == ["play", "edit", "second"]
    assert editor.save()
    assert store.snapshot().definitions[session.key].definition.nodes == session.script.nodes
    editor.close()


def test_empty_canvas_and_script_appearance(qtbot, tmp_path, monkeypatch):
    from snappy.model.script_management.serialization import (
        deserialize_resource,
        serialize_resource,
    )

    _, session = make_session(tmp_path)
    session.update(name="", nodes=())
    editor = ScriptEditor(None, session)
    qtbot.addWidget(editor)
    editor.show()
    assert editor.header_title.text() == "Create script"
    assert editor.header_name.isHidden()
    assert not editor.canvas.cards
    assert editor.save_button.isEnabled()
    assert not editor.save()
    assert not editor.details_section.body.isHidden()
    assert editor.appearance_section.body.isHidden()
    assert editor.execution_section.body.isHidden()
    assert editor.notes_section.body.isHidden()
    editor.notes_section.toggle.click()
    assert not editor.notes_section.body.isHidden()
    editor.name.setText("Deployment")
    editor.description.setPlainText("First line\nSecond line")
    editor.notes.setPlainText("Run after review")
    assert editor.icon.count() > 100
    editor.icon.setCurrentIndex(editor.icon.findData("fluent:EDIT"))
    editor.color.setCurrentIndex(editor.color.findData(d.ScriptColor.PURPLE))
    assert editor.save_button.isEnabled()
    assert editor.preview_name.text() == "Deployment"
    restored = deserialize_resource(serialize_resource(session.script))
    assert restored.icon == "fluent:EDIT"
    assert restored.color is d.ScriptColor.PURPLE
    assert restored.description == "First line\nSecond line"
    assert restored.notes == "Run after review"
    monkeypatch.setattr(script_editor, "choose_three", lambda *args: 2)
    editor.close()


def test_canvas_zoom_and_pan(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(script_editor, "choose_three", lambda *args: 2)
    _, session = make_session(tmp_path)
    editor = ScriptEditor(None, session)
    qtbot.addWidget(editor)
    editor.show()
    qtbot.waitExposed(editor)
    canvas = editor.canvas
    viewport = canvas.viewport()
    origin = QPoint(55, 55)
    local = QPointF(origin)
    absolute = QPointF(viewport.mapToGlobal(origin))
    wheel = QWheelEvent(
        local,
        absolute,
        QPoint(),
        QPoint(0, 120),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(viewport, wheel)
    assert canvas.transform().m11() > 1
    before = canvas.mapToScene(origin)
    target = origin + QPoint(40, 35)
    qtbot.mousePress(viewport, Qt.MouseButton.LeftButton, pos=origin)
    qtbot.mouseMove(viewport, pos=target)
    qtbot.mouseRelease(viewport, Qt.MouseButton.LeftButton, pos=target)
    assert canvas.mapToScene(origin) != before
    editor.close()


def test_editor_options_show_dependencies_from_its_draft(qtbot, tmp_path, monkeypatch):
    from dataclasses import replace

    from qfluentwidgets import TreeWidget

    from test.unit.test_script_definitions import CMD, VAR

    monkeypatch.setattr(script_editor, "choose_three", lambda *args: 2)
    _, session = make_session(tmp_path)
    session.draft.put(replace(CMD, variables=(VAR.key, "MISSING")))
    session.draft.put(VAR)
    session.put_node(d.RunCommand("one", "First", command_id=CMD.id))
    session.put_node(d.RunCommand("two", "Second", command_id=CMD.id))
    editor = ScriptEditor(None, session)
    qtbot.addWidget(editor)

    def verify(dialog):
        tree = dialog.findChild(TreeWidget)
        variables, commands = (tree.topLevelItem(index) for index in range(2))
        assert variables.text(0) == "Variables"
        assert {variables.child(index).text(0) for index in range(2)} == {VAR.key, "MISSING"}
        assert variables.child(1).text(1) == "Missing"
        assert commands.text(0) == "Commands"
        assert commands.childCount() == 1
        assert commands.child(0).text(0) == CMD.name
        return 0

    monkeypatch.setattr(script_editor.FormDialog, "exec", verify)
    action = next(
        action
        for action in editor.options_menu.actions()
        if action.text() == "View used commands and variables"
    )
    action.trigger()
    editor.close()


def test_save_reports_both_missing_node_types(qtbot, tmp_path, monkeypatch):
    store, session = make_session(tmp_path)
    session.update(name="New report", nodes=())
    editor = ScriptEditor(None, session)
    qtbot.addWidget(editor)
    errors = []
    monkeypatch.setattr(
        script_editor, "show_message", lambda _parent, title, text: errors.append((title, text))
    )
    monkeypatch.setattr(script_editor, "choose_three", lambda *args: 2)
    assert not editor.save()
    assert editor.rail_tabs.checkedId() == 2
    assert editor.issue_badge.text() == "2"
    assert not errors
    assert "Add at least one trigger" in editor.issue_layout.itemAt(1).widget().message.text()
    assert "Add at least one action" in editor.issue_layout.itemAt(2).widget().message.text()
    assert not store.snapshot().definitions
    editor.close()


def test_save_names_all_missing_and_incompatible_dependencies(qtbot, tmp_path, monkeypatch):
    from dataclasses import replace

    from snappy.model.script_management.definition_store import LocalEnvironment
    from test.unit.test_script_definitions import CMD

    _, session = make_session(tmp_path)
    session.draft.store.environment = LocalEnvironment(frozenset(), {})
    session.draft.put(replace(CMD, name="Imported build", variables=("PROJECT_DIR",)))
    session.put_node(d.RunCommand("build", "Build package", command_id=CMD.id))
    session.put_node(d.RunCommand("missing", "Upload package", command_id="missing"))
    editor = ScriptEditor(None, session)
    qtbot.addWidget(editor)
    errors = []
    monkeypatch.setattr(
        script_editor, "show_message", lambda _parent, _title, text: errors.append(text)
    )
    monkeypatch.setattr(script_editor, "choose_three", lambda *args: 2)
    assert not editor.save()
    assert all(
        fragment
        in " ".join(
            card.message.text()
            for card in editor.issues.findChildren(script_editor.ScriptIssueCard)
        )
        for fragment in ("Upload package", "Imported build", "PROJECT_DIR", "shell")
    )
    editor.close()


def test_add_manual_trigger_has_fixed_details(qtbot, tmp_path, monkeypatch):
    _, session = make_session(tmp_path)
    session.remove_node("play")
    editor = ScriptEditor(None, session)
    qtbot.addWidget(editor)
    monkeypatch.setattr(script_editor, "choose_three", lambda *args: 2)

    editor._add_manual_trigger()
    editor._add_manual_trigger()
    triggers = [node for node in session.script.nodes if isinstance(node, d.ManualTrigger)]
    assert len(triggers) == 1
    assert triggers[0].name == "Manual start"
    assert triggers[0].description == "Start it from the Scripts page."
    picker = script_editor.ScriptNodePicker(editor, has_manual_trigger=True)
    assert not picker.cards[d.ManualTrigger].isEnabled()
    editor.close()


def test_automatic_trigger_edits_in_the_node_tab(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(script_editor, "choose_three", lambda *args: 2)
    _, session = make_session(tmp_path)
    editor = ScriptEditor(None, session)
    qtbot.addWidget(editor)
    editor._add_automatic_trigger()
    trigger = session.script.nodes[-1]
    assert editor.rail_tabs.checkedId() == 0
    assert editor.selected_node_index == -1
    assert trigger.id not in editor._problems
    editor._select_node(trigger.id)
    form = editor.node_pages.currentWidget()
    form.name.setText("Archive")
    form.scope.setCurrentIndex(form.scope.findData(d.CatalogueScope.SELECTED))
    assert trigger.id in editor._problems
    form.catalogue.setText("library")
    form.snapshot_ids.setText("one, two")
    assert session.script.nodes[-1].name == "Archive"
    assert session.script.nodes[-1].snapshot_ids == ("one", "two")
    assert trigger.id not in editor._problems
