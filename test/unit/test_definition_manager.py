from datetime import UTC, datetime

from PySide6.QtWidgets import QWidget

from snappy.domain import script_definitions as d
from snappy.model.script_management.definition_draft import DefinitionDraft
from snappy.model.script_management.definition_store import DefinitionKind, DefinitionStore
from snappy.view.definition_manager import DefinitionManagerDialog

NOW = datetime(2026, 1, 1, tzinfo=UTC)
VAR = d.Variable("ROOT", d.VariableType.STRING, "Ada", NOW, NOW, value="root")


def test_selection_and_cancelled_removal_are_isolated(qtbot, tmp_path):
    store = DefinitionStore(tmp_path)
    record = store.save(VAR, expected_revision=None)
    draft = DefinitionDraft(store)
    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = DefinitionManagerDialog(parent, draft, DefinitionKind.VARIABLE)
    assert not dialog.remove_button.isEnabled()
    dialog.list.setCurrentRow(0)
    assert dialog.remove_button.isEnabled()
    dialog._remove()
    assert store.get(record.key) == record
    assert record.key in draft.removals


def test_save_removes_selected_definition(qtbot, tmp_path):
    store = DefinitionStore(tmp_path)
    record = store.save(VAR, expected_revision=None)
    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = DefinitionManagerDialog(parent, DefinitionDraft(store), DefinitionKind.VARIABLE)
    dialog.list.setCurrentRow(0)
    dialog._remove()
    assert dialog.validate()
    assert store.get(record.key) is None


def test_cancel_command_discards_nested_variable(qtbot, tmp_path, monkeypatch):
    store = DefinitionStore(tmp_path)
    draft = DefinitionDraft(store)
    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = DefinitionManagerDialog(parent, draft, DefinitionKind.COMMAND)

    class CancelledEditor:
        def exec(self):
            return False

    def editor(resource=None, *, add_variable_draft=None):
        add_variable_draft(VAR)
        return CancelledEditor()

    monkeypatch.setattr(dialog, "_editor", editor)
    dialog._add()
    assert not draft.changes
    assert not store.snapshot().definitions


def test_adding_duplicate_variable_does_not_replace_existing(qtbot, tmp_path, monkeypatch):
    store = DefinitionStore(tmp_path)
    record = store.save(VAR, expected_revision=None)
    draft = DefinitionDraft(store)
    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = DefinitionManagerDialog(parent, draft, DefinitionKind.VARIABLE)

    class DuplicateEditor:
        def exec(self):
            return True

        def get_variable(self):
            return d.Variable("ROOT", d.VariableType.STRING, "Ada", NOW, NOW, value="replacement")

    monkeypatch.setattr(dialog, "_editor", lambda *args, **kwargs: DuplicateEditor())
    dialog._add()
    assert not draft.changes
    assert store.get(record.key) == record
