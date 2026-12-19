from datetime import UTC, datetime

from qfluentwidgets import FluentStyleSheet, renderQss

from snappy.domain import script_definitions as d
from snappy.model.script_management.definition_draft import DefinitionDraft
from snappy.model.script_management.definition_store import DefinitionStore
from snappy.model.script_management.script_editing import ScriptEditingSession
from snappy.view import script_editor
from snappy.view.script_editor import ScriptEditor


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
                target=d.FileTarget(d.FileLocation.LOCAL, "/tmp/a.txt"),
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
    assert editor.node_list.item(0).text() == "Play · Manual start"
    assert editor.save()
    assert editor.isVisible()
    assert not session.dirty
    editor.name.setText("Changed")
    assert session.dirty and editor.windowTitle().endswith("*")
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
    editor.choose_directory.click()
    assert session.script.working_directory == str(tmp_path)
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *args: "")
    editor.choose_directory.click()
    assert session.script.working_directory == str(tmp_path)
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
