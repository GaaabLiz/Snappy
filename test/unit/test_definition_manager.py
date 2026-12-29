from datetime import UTC, datetime

import pytest
from PySide6.QtWidgets import QWidget

from snappy.core.scripts import domain as d
from snappy.core.scripts.definitions.draft import DefinitionDraft
from snappy.core.scripts.definitions.store import (
    DefinitionKind,
    DefinitionStore,
    LocalEnvironment,
)
from snappy.view.scripts.definitions.manager import DefinitionManagerDialog

NOW = datetime(2026, 1, 1, tzinfo=UTC)
VAR = d.Variable("ROOT", d.VariableType.STRING, "Ada", NOW, NOW, value="root")


def _remove_card(dialog, key):
    from qfluentwidgets import RoundMenu

    card = dialog.cards_layout.itemAt(dialog.keys.index(key)).widget()
    menu = card.findChild(RoundMenu)
    remove = next(action for action in menu.actions() if action.text() == "Remove")
    remove.trigger()


def test_card_removal_is_staged_until_dialog_acceptance(qtbot, tmp_path):
    store = DefinitionStore(tmp_path)
    record = store.save(VAR, expected_revision=None)
    draft = DefinitionDraft(store)
    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = DefinitionManagerDialog(parent, draft, DefinitionKind.VARIABLE)
    _remove_card(dialog, record.key)
    assert store.get(record.key) == record
    assert record.key in draft.removals


def test_definition_cards_share_header_and_search(qtbot, tmp_path):
    from qfluentwidgets import SubtitleLabel

    from snappy.view.common.page_layout import PageLayoutWidget

    parent = QWidget()
    parent.resize(1200, 800)
    qtbot.addWidget(parent)
    parent.show()
    draft = DefinitionDraft(DefinitionStore(tmp_path))
    draft.put(VAR)
    draft.put(d.Command("cmd", "Prepare", "Ada", NOW, NOW, "echo hello", "sh", "/bin/sh"))
    for kind, query in ((DefinitionKind.VARIABLE, "ROOT"), (DefinitionKind.COMMAND, "echo")):
        dialog = DefinitionManagerDialog(parent, draft, kind)
        qtbot.addWidget(dialog)
        dialog.show()
        page = dialog.findChild(PageLayoutWidget)
        assert page is not None
        assert dialog.findChildren(SubtitleLabel)
        assert [title for title in dialog.findChildren(SubtitleLabel) if not title.isHidden()] == (
            page.findChildren(SubtitleLabel)
        )
        assert dialog.cards_layout.count() == 1
        card = dialog.cards_layout.itemAt(0).widget()
        dialog.search.setText("unmatched")
        assert card.isHidden()
        assert dialog.cards_layout.count() == 1
        dialog.search.setText(query)
        assert isinstance(dialog.cards_layout.itemAt(0).widget(), type(card))
        dialog.hide()


def test_save_removes_selected_definition(qtbot, tmp_path):
    store = DefinitionStore(tmp_path)
    record = store.save(VAR, expected_revision=None)
    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = DefinitionManagerDialog(parent, DefinitionDraft(store), DefinitionKind.VARIABLE)
    _remove_card(dialog, record.key)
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


def test_nested_manager_accepts_without_publishing(qtbot, tmp_path):
    store = DefinitionStore(tmp_path)
    record = store.save(VAR, expected_revision=None)
    parent = QWidget()
    qtbot.addWidget(parent)
    draft = DefinitionDraft(store)
    dialog = DefinitionManagerDialog(parent, draft, DefinitionKind.VARIABLE, save_on_accept=False)
    _remove_card(dialog, record.key)
    assert dialog.validate()
    assert store.get(record.key) == record
    assert record.key in draft.removals


def test_cancel_nested_manager_restores_enclosing_draft(qtbot, tmp_path):
    environment = LocalEnvironment(frozenset({("sh", "/bin/sh")}), {})
    store = DefinitionStore(tmp_path, environment=environment)
    command = d.Command("cmd", "Prepare", "Ada", NOW, NOW, "echo hi", "sh", "/bin/sh")
    record = store.save(command, expected_revision=None)
    draft = DefinitionDraft(store)
    draft.put(d.Variable("OTHER", d.VariableType.STRING, "Ada", NOW, NOW, value="draft"))
    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = DefinitionManagerDialog(parent, draft, DefinitionKind.COMMAND, save_on_accept=False)
    _remove_card(dialog, record.key)
    assert record.key in draft.removals
    dialog.reject()
    qtbot.waitUntil(lambda: not draft.removals, timeout=1000)
    assert not draft.removals
    assert len(draft.changes) == 1
    assert store.get(record.key) == record


def test_cancel_dependency_review_keeps_previous_draft(qtbot, tmp_path, monkeypatch):
    from snappy.view.scripts.definitions import manager as module

    store = DefinitionStore(tmp_path)
    draft = DefinitionDraft(store)
    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = DefinitionManagerDialog(parent, draft, DefinitionKind.COMMAND)
    command = d.Command("cmd", "Prepare", "Ada", NOW, NOW, "echo hi", "sh", "/bin/sh")

    class Editor:
        def exec(self):
            return True

        def get_definition(self):
            return command

    class CancelledReview:
        def __init__(self, parent, resource, draft):
            draft.put(VAR)

        def exec(self):
            return False

    monkeypatch.setattr(dialog, "_editor", lambda *args, **kwargs: Editor())
    monkeypatch.setattr(module, "DependencyReviewDialog", CancelledReview)
    dialog._add()
    assert not draft.changes
    assert not store.snapshot().definitions


@pytest.mark.parametrize("disable", [True, False])
def test_automation_choice_in_manager(qtbot, tmp_path, monkeypatch, disable):
    from dataclasses import replace

    from snappy.core.scripts.definitions.store import DefinitionChange, LocalEnvironment
    from snappy.view.scripts.definitions import manager as definition_manager

    env = LocalEnvironment(frozenset({("sh", "/bin/sh")}), {})
    store = DefinitionStore(tmp_path, environment=env)
    command = d.Command("cmd", "Prepare", "Ada", NOW, NOW, "echo hi", "sh", "/bin/sh")
    script = d.Script(
        "job",
        "Job",
        "Ada",
        NOW,
        NOW,
        (d.AutomaticTrigger("auto", "Auto"), d.RunCommand("run", "Run", command_id="cmd")),
        automatic_enabled=True,
    )
    command_record, script_record = store.save_many(
        (DefinitionChange(command, None), DefinitionChange(script, None))
    )
    draft = DefinitionDraft(store)
    draft.put(replace(command, text="echo changed"))
    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = DefinitionManagerDialog(parent, draft, DefinitionKind.COMMAND)
    answer = 1 if disable else 2
    monkeypatch.setattr(definition_manager, "choose_three", lambda *args: answer)
    assert dialog.validate()
    assert store.get(command_record.key).definition.text == "echo changed"
    assert store.get(script_record.key).definition.automatic_enabled is (not disable)


def test_real_command_editor_callback_keeps_cancelled_variable_out_of_draft(
    qtbot, tmp_path, monkeypatch
):
    from snappy.view.scripts.definitions import manager as module

    draft = DefinitionDraft(DefinitionStore(tmp_path))
    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = DefinitionManagerDialog(parent, draft, DefinitionKind.COMMAND)

    class CancelledCommand:
        def __init__(self, parent, variables, resource, *, add_variable_draft, shareable):
            self.add_variable_draft = add_variable_draft

        def exec(self):
            self.add_variable_draft(VAR)
            return False

    monkeypatch.setattr(module, "CommandDefinitionEditor", CancelledCommand)
    dialog._add()
    assert not draft.changes


def test_import_origin_is_rechecked_after_automation_question(qtbot, tmp_path, monkeypatch):
    from snappy.core.scripts.definitions.draft import AutomationChoiceRequired
    from snappy.view.scripts.definitions import manager as definition_manager

    store = DefinitionStore(tmp_path)
    draft = DefinitionDraft(store)
    draft.put(VAR)
    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = DefinitionManagerDialog(parent, draft, DefinitionKind.VARIABLE)
    checks = []

    def check():
        checks.append(True)
        if len(checks) == 2:
            raise ValueError("Import source changed")

    def save(**kwargs):
        raise AutomationChoiceRequired(("script",))

    dialog.import_checks.append(check)
    monkeypatch.setattr(draft, "save", save)
    monkeypatch.setattr(definition_manager, "choose_three", lambda *args: 1)
    assert not dialog.validate()
    assert len(checks) == 2
    assert draft.changes


@pytest.mark.parametrize(
    ("kind", "definition"),
    [
        (DefinitionKind.VARIABLE, VAR),
        (
            DefinitionKind.COMMAND,
            d.Command("cmd", "Prepare", "Ada", NOW, NOW, "echo", "sh", "/bin/sh"),
        ),
    ],
)
def test_profile_definition_is_exportable_immediately(
    qtbot, tmp_path, monkeypatch, kind, definition
):
    from snappy.core.scripts.definitions.store import LocalEnvironment, definition_key
    from snappy.view.scripts.definitions.manager import DependencyReviewDialog

    environment = LocalEnvironment(frozenset({("sh", "/bin/sh")}), {})
    store = DefinitionStore(tmp_path, environment=environment)
    parent = QWidget()
    qtbot.addWidget(parent)
    manager = DefinitionManagerDialog(
        parent, DefinitionDraft(store), kind, publish_immediately=True
    )

    class Editor:
        def exec(self):
            return True

        def get_variable(self):
            return definition

        def get_definition(self):
            return definition

    monkeypatch.setattr(manager, "_editor", lambda *args, **kwargs: Editor())
    monkeypatch.setattr(DependencyReviewDialog, "exec", lambda self: True)
    manager._add()
    key = definition_key(definition)
    assert store.get(key).definition == definition
    assert key in manager.keys
    assert manager.yesButton.isHidden()
    assert manager.cancelButton.isHidden()
    with qtbot.waitSignal(manager.export_requested) as emitted:
        manager._export_key(key)
    assert emitted.args == [key]
