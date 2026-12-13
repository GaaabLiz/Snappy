from datetime import UTC, datetime

from PySide6.QtWidgets import QWidget

from snappy.domain import script_definitions as d
from snappy.model.script_management.definition_draft import DefinitionDraft
from snappy.model.script_management.definition_store import DefinitionStore
from snappy.view.dependency_review import DependencyReviewDialog

NOW = datetime(2026, 1, 1, tzinfo=UTC)
VAR = d.Variable("ROOT", d.VariableType.STRING, "Ada", NOW, NOW, value="")
CMD = d.Command("cmd", "Prepare", "Ada", NOW, NOW, "echo hi", "sh", "/bin/sh", ("ROOT",))
SCRIPT = d.Script(
    "job",
    "Job",
    "Ada",
    NOW,
    NOW,
    (d.ManualTrigger("play", "Play"), d.RunCommand("run", "Run", command_id="cmd")),
)


def test_preview_blocks_missing_dependencies_without_writes(qtbot, tmp_path):
    store = DefinitionStore(tmp_path)
    draft = DefinitionDraft(store)
    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = DependencyReviewDialog(parent, SCRIPT, draft, commands=(CMD,), variables=(VAR,))
    assert not dialog.validate()
    draft.put(CMD)
    draft.put(VAR)
    assert dialog.validate()
    assert not store.snapshot().definitions


def test_dependency_scheduled_for_removal_is_not_reused(qtbot, tmp_path):
    from snappy.model.script_management.definition_store import definition_key

    store = DefinitionStore(tmp_path)
    variable = store.save(VAR, expected_revision=None)
    draft = DefinitionDraft(store)
    draft.remove(variable.key)
    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = DependencyReviewDialog(parent, CMD, draft)
    assert not dialog.validate()
    assert dialog.decisions[0].identity == "ROOT"
    assert definition_key(VAR) in draft.removals


def test_shared_value_difference_is_visible(qtbot, tmp_path):
    from dataclasses import replace

    draft = DefinitionDraft(DefinitionStore(tmp_path))
    draft.put(VAR)
    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = DependencyReviewDialog(parent, CMD, draft, variables=(replace(VAR, value="shared"),))
    assert "shared" in dialog.list.item(0).text()
    assert "Local value" in dialog.list.item(0).text()


def test_cancel_review_restores_initial_draft(qtbot, tmp_path):
    store = DefinitionStore(tmp_path)
    draft = DefinitionDraft(store)
    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = DependencyReviewDialog(parent, SCRIPT, draft, commands=(CMD,))
    draft.put(CMD)
    assert draft.changes
    dialog.reject()
    qtbot.waitUntil(lambda: not draft.changes, timeout=1000)
    assert not store.snapshot().definitions


def test_conflicting_command_can_be_copied_with_new_reference(qtbot, tmp_path, monkeypatch):
    from dataclasses import replace

    from PySide6.QtWidgets import QMessageBox

    from snappy.model.script_management.definition_store import definition_key

    draft = DefinitionDraft(DefinitionStore(tmp_path))
    draft.put(CMD)
    draft.put(VAR)
    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = DependencyReviewDialog(
        parent, SCRIPT, draft, commands=(replace(CMD, text="echo imported"),)
    )
    dialog.list.setCurrentRow(0)
    monkeypatch.setattr(QMessageBox, "exec", lambda self: 0)
    monkeypatch.setattr(
        QMessageBox,
        "clickedButton",
        lambda self: next(
            button
            for button in self.buttons()
            if self.buttonRole(button) == QMessageBox.ButtonRole.ActionRole
        ),
    )
    dialog._resolve_selected()
    copied_id = dialog.resource.nodes[1].command_id
    assert copied_id != CMD.id
    assert draft.changes[definition_key(replace(CMD, id=copied_id))].text == "echo imported"
    assert draft.changes[definition_key(CMD)] == CMD


def test_shared_variable_requires_explicit_confirmation(qtbot, tmp_path, monkeypatch):
    from dataclasses import replace

    from snappy.view import dependency_review as module

    draft = DefinitionDraft(DefinitionStore(tmp_path))
    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = DependencyReviewDialog(parent, CMD, draft, variables=(replace(VAR, value=None),))
    assert not dialog.validate()
    dialog.list.setCurrentRow(0)

    class VariableEditor:
        def __init__(self, parent, incoming):
            assert incoming.value is None

        def exec(self):
            return True

        def get_variable(self):
            return VAR

    monkeypatch.setattr(module, "VariableDefinitionEditor", VariableEditor)
    dialog._resolve_selected()
    assert dialog.validate()
    assert not draft.store.snapshot().definitions
