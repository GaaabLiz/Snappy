"""Exercise saving a shared template without blocking its editor."""

from PySide6.QtWidgets import QWidget

from snappy.core.scripts.editing.session import ScriptEditingSession
from snappy.core.scripts.repositories.edits import RepositoryEdit
from snappy.core.scripts.repositories.templates import RepositoryTemplateDraft
from snappy.view.scripts.editor import dialog as script_editor
from snappy.view.scripts.repositories import template as repository_template_editor
from snappy.view.scripts.repositories.template import RepositoryTemplateEditor
from test.unit.test_repository_edits import make_store
from test.unit.test_script_definitions import SCRIPT


def make_editor(qtbot, tmp_path):
    _, store = make_store(tmp_path)
    store.save((RepositoryEdit("scripts/example.json", None, SCRIPT),))
    snapshot = store.inspect()
    parent = QWidget()
    parent.resize(1000, 800)
    qtbot.addWidget(parent)
    session = ScriptEditingSession(RepositoryTemplateDraft(snapshot), SCRIPT)
    editor = RepositoryTemplateEditor(parent, session)
    editor._test_parent = parent
    editor.show()
    return store, editor


def test_template_save_retains_draft_on_failure_and_stays_open(qtbot, tmp_path, monkeypatch):
    store, editor = make_editor(qtbot, tmp_path)
    errors = []
    monkeypatch.setattr(
        repository_template_editor, "show_message", lambda *args: errors.append(args)
    )
    requests = []
    editor.save_requested.connect(requests.append)
    editor.name.setText("Draft name")
    assert not editor.save()
    assert not editor.isEnabled()
    editor.save_failed("Conflict")
    assert errors and editor.isEnabled() and editor.session.dirty
    assert editor.name.text() == "Draft name"
    assert not editor.save()
    store.save(tuple(requests[-1]))
    editor.saved_snapshot(store.inspect())
    assert editor.isVisible() and editor.isEnabled() and not editor.session.dirty
    editor.close()


def test_close_with_save_waits_for_publication(qtbot, tmp_path, monkeypatch):
    store, editor = make_editor(qtbot, tmp_path)
    monkeypatch.setattr(script_editor, "choose_three", lambda *args: 1)
    requests = []
    editor.save_requested.connect(requests.append)
    editor.name.setText("Saved before close")
    editor.close()
    assert editor.isVisible() and not editor.isEnabled()
    store.save(tuple(requests[-1]))
    editor.saved_snapshot(store.inspect())
    assert not editor.isVisible()
    assert store.inspect().content.scripts[0].name == "Saved before close"
