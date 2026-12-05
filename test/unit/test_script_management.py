"""Verify local scripts, post-operation dispatch, and the Fluent wizard."""

from dataclasses import replace
from pathlib import Path
from shutil import which
from tempfile import TemporaryDirectory

import pytest
from pylizlib.core.os.snap import SnapDirAssociation, Snapshot, SnapshotCatalogue, SnapshotSettings
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget

from snappy.application import i18n
from snappy.model.script_management.actions import CommandError, ShellRunner, replace_text
from snappy.model.script_management.domain import (
    Command,
    CreateBackup,
    LiteralReplacement,
    ReplaceText,
    RunCommands,
    Script,
    ScriptConfiguration,
    ScriptEvent,
    Shell,
    Trigger,
    Variable,
)
from snappy.model.script_management.service import ScriptService
from snappy.model.script_management.storage import ScriptStore
from snappy.view.script_management.page import ScriptsPage
from snappy.view.script_management.selection import ReferenceDialog
from snappy.view.script_management.wizard import ScriptWizard


@pytest.fixture(autouse=True)
def english_messages(monkeypatch):
    monkeypatch.setattr(i18n, "_current_language", "en")


def test_script_storage_preserves_references_and_rejects_stale_edits(tmp_path):
    store = ScriptStore(tmp_path / "Scripts")
    empty = store.load()
    command = Command("one", "Print", Shell.POSIX, str(tmp_path / "sh"), "echo hi", ("NAME",))
    script = Script("script", "Run", RunCommands(("one", "one")))
    config = ScriptConfiguration((Variable("NAME", "value"),), (command,), (script,))
    store.save(config, expected=empty)
    assert store.load() == config
    with pytest.raises(ValueError, match="changed"):
        store.save(config, expected=empty)
    with pytest.raises(ValueError, match="existing command"):
        store.save(replace(config, commands=()), expected=config)
    with pytest.raises(ValueError, match="only run manually"):
        store.save(
            replace(config, scripts=(replace(script, trigger=Trigger.SNAPSHOT_CREATED),)),
            expected=config,
        )


def test_literal_replacement_preserves_bom_and_rejects_ambiguous_or_protected_files(tmp_path):
    root = tmp_path.resolve()
    target = root / "file.ini"
    target.write_bytes(b"\xef\xbb\xbfmode=old\r\npath=old\r\n")
    action = ReplaceText(str(target), LiteralReplacement("mode=old\n", "mode=new\n"))
    replace_text(action, None)
    assert target.read_bytes() == b"\xef\xbb\xbfmode=new\r\npath=old\r\n"
    with pytest.raises(ValueError, match="outside"):
        replace_text(replace(action, rule=LiteralReplacement("new", "")), None, protected=(root,))
    target.write_bytes(b"aaa")
    with pytest.raises(ValueError, match="exactly once"):
        replace_text(replace(action, rule=LiteralReplacement("aa", "")), None)
    assert target.read_bytes() == b"aaa"


def test_installation_dispatch_uses_confirmed_association_and_reports_secondary_failure():
    project = Path(__file__).resolve().parents[2]
    with TemporaryDirectory(prefix=".scripts-test-", dir=project) as tmp:
        root = Path(tmp)
        local_a, local_b = root / "a", root / "b"
        local_a.mkdir()
        local_b.mkdir()
        for source in (local_a, local_b):
            (source / "config.ini").write_text("mode=old", encoding="utf-8")
        catalogue = SnapshotCatalogue(root / "catalogue", SnapshotSettings())
        snapshot = catalogue.create_snapshot(
            snap_id="demo", name="Example", directory_paths=[local_a, local_b]
        )
        plan = catalogue.get_installation_plan(snapshot.id, clear_destination=True)
        folder_b = next(key for key, path in plan.associations if path == local_b)
        store = ScriptStore(root / "Scripts")
        script = Script(
            "change",
            "Change second folder",
            ReplaceText("config.ini", LiteralReplacement("old", "new"), folder_b),
            Trigger.SNAPSHOT_INSTALLED,
            catalogue_path=str(catalogue.path_catalogue),
            snapshot_id=snapshot.id,
        )
        bad = replace(
            script,
            id="bad",
            name="Missing file",
            action=ReplaceText("missing", LiteralReplacement("old", "new"), folder_b),
        )
        store.save(ScriptConfiguration(scripts=(script, bad)), expected=store.load())
        service = ScriptService(store)
        warnings = []
        service.warning.connect(warnings.append)
        event = ScriptEvent(
            Trigger.SNAPSHOT_INSTALLED,
            catalogue.path_catalogue,
            snapshot.id,
            snapshot.name,
            plan.associations,
        )

        def install():
            return catalogue.install_with_result(snapshot.id, expected_plan=plan)

        service.perform(catalogue, event, install)
        assert (local_a / "config.ini").read_text() == "mode=old"
        assert (local_b / "config.ini").read_text() == "mode=new"
        assert catalogue.compare_snapshot_with_local(snapshot.id).associations[1].modified
        assert [run.success for run in store.history()] == [False, True]
        assert "Missing file" in warnings[0]

        def fail():
            raise RuntimeError("installation failed")

        with pytest.raises(RuntimeError, match="installation failed"):
            service.perform(catalogue, event, fail)
        assert len(store.history()) == 2

        current = store.load()
        store.save(
            replace(
                current, scripts=tuple(replace(item, enabled=False) for item in current.scripts)
            ),
            expected=current,
        )
        service.perform(catalogue, event, install)
        assert (local_b / "config.ini").read_text() == "mode=old"
        assert len(store.history()) == 2


def test_backup_created_by_a_script_does_not_dispatch_another_event():
    project = Path(__file__).resolve().parents[2]
    with TemporaryDirectory(prefix=".scripts-test-", dir=project) as tmp:
        root = Path(tmp)
        backup_path = root / "backups"
        catalogue = SnapshotCatalogue(root / "catalogue", SnapshotSettings(backup_path=backup_path))
        snapshot = catalogue.create_snapshot(snap_id="demo", name="Example", directory_paths=[])
        script = Script("archive", "Archive snapshot", CreateBackup(), Trigger.BACKUP_CREATED)
        store = ScriptStore(root / "Scripts")
        store.save(ScriptConfiguration(scripts=(script,)), expected=store.load())
        service = ScriptService(store)
        event = ScriptEvent(Trigger.BACKUP_CREATED, catalogue.path_catalogue, snapshot.id)

        manual_archive = backup_path / "existing.zip"
        assert service.perform(catalogue, event, lambda: manual_archive) == manual_archive
        assert len(list(backup_path.glob("*.zip"))) == 1
        assert [run.success for run in store.history()] == [True]


@pytest.mark.skipif(which("sh") is None, reason="POSIX shell is unavailable")
def test_shell_output_variables_exit_and_timeout(tmp_path):
    shell = ShellRunner()
    command = Command(
        "one",
        "Print",
        Shell.POSIX,
        str(which("sh")),
        'printf "%s" "$SNAPPY_VAR_NAME"',
        ("NAME",),
    )
    output = []
    shell.run(command, {"NAME": "a value; $(literal)"}, tmp_path, output.append)
    assert "".join(output) == "a value; $(literal)"
    with pytest.raises(CommandError) as failed:
        shell.run(replace(command, text="exit 9"), {"NAME": ""}, tmp_path, output.append)
    assert failed.value.code == 9
    with pytest.raises(CommandError, match="timeout"):
        shell.run(
            replace(command, text="while :; do :; done", timeout_seconds=1),
            {"NAME": ""},
            tmp_path,
            output.append,
        )


def test_fluent_wizard(qtbot, tmp_path):
    parent = QWidget()
    parent.resize(900, 750)
    qtbot.addWidget(parent)
    parent.show()
    command = Command("one", "Print", Shell.POSIX, str(tmp_path / "sh"), "echo hi")
    wizard = ScriptWizard(ScriptConfiguration(commands=(command,)), tmp_path, [], parent)
    wizard.show()
    wizard.name.setText("Manual script")
    qtbot.mouseClick(wizard.kind.cards["shell"], Qt.MouseButton.LeftButton)
    assert wizard.kind.value() == "shell"
    assert not wizard.mode.cards["automatic"].isEnabled()
    assert not wizard.enabled.isVisible()
    wizard.yesButton.click()
    assert not wizard.enabled.isVisible()
    wizard.yesButton.click()
    assert wizard.stack.currentIndex() == 2
    assert wizard.shell_action.isVisible() and not wizard.command_panel.isVisible()
    wizard.yesButton.click()
    assert wizard.command_panel.isVisible() and not wizard.shell_action.isVisible()
    wizard.sequence.ids.append(command.id)
    wizard.sequence.reload()
    wizard.yesButton.click()
    assert wizard.stack.currentIndex() == 4
    wizard.yesButton.click()
    assert wizard.result_config is not None
    assert wizard.result_config.scripts[0].enabled
    assert wizard.result_config.scripts[0].action == RunCommands(("one",))


def test_scripts_page_groups_cards_and_routes_actions_by_id(qtbot, tmp_path):
    page = ScriptsPage()
    page.resize(900, 650)
    qtbot.addWidget(page)
    page.show()

    command = Command("one", "Prepare environment", Shell.POSIX, str(tmp_path / "sh"), "echo hi")
    automatic = Script("auto", "Archive", CreateBackup(), Trigger.SNAPSHOT_INSTALLED)
    custom = Script("custom", "Prepare local project", RunCommands(("one",)))
    manual = Script("manual", "Archive", CreateBackup("demo"), enabled=False)
    page.update_scripts(
        ScriptConfiguration(commands=(command,), scripts=(custom, automatic, manual)),
        tmp_path,
        [Snapshot("demo", "Example snapshot", "")],
    )

    assert page.bar.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextBesideIcon
    assert [button.text() for button in page.bar.commandButtons] == [
        "Create script",
        "Manage variables",
        "Manage commands",
    ]
    assert page.automatic.card_layout.count() == 1
    assert page.custom.card_layout.count() == 2
    assert page.automatic.card_layout.itemAt(0).widget() is page.cards["auto"]
    assert page.custom.card_layout.itemAt(0).widget() is page.cards["custom"]
    assert page.cards["auto"].title.text() == page.cards["manual"].title.text() == "Archive"
    assert not page.cards["auto"].run_button.isEnabled()
    assert page.cards["manual"].run_button.isEnabled()
    assert page.cards["manual"].enable_switch is None
    assert page.cards["manual"].subtitle.text() == "Create snapshot backup"
    assert page.cards["custom"].subtitle.text() == "Custom CLI script"
    with qtbot.waitSignal(page.enabled_requested) as toggled:
        page.cards["auto"].enable_switch.setChecked(False)
    assert toggled.args == ["auto", False]
    page.cards["auto"].sync_switch()

    with qtbot.waitSignal(page.run_requested) as run:
        page.cards["custom"].run_button.click()
    assert run.args == ["custom"]
    with qtbot.waitSignal(page.edit_requested) as edit:
        page.cards["auto"].edit_button.click()
    assert edit.args == ["auto"]
    with qtbot.waitSignal(page.remove_requested) as remove:
        page.cards["manual"].remove_button.click()
    assert remove.args == ["manual"]

    page.set_running(True)
    assert not page.cards["custom"].run_button.isEnabled()
    page.set_running(False)
    assert page.cards["custom"].run_button.isEnabled()

    card = page.cards["auto"]
    assert card.details.isHidden()
    card.expand_button.click()
    assert card.expand_button.isChecked() and not card.details.isHidden()
    assert page.cards["custom"].details.isHidden()
    card.expand_button.click()
    assert card.details.isHidden() and not card.expand_button.isChecked()
    card.expand_button.click()
    page.update_scripts(ScriptConfiguration(scripts=(automatic,)), tmp_path, [])
    assert not page.cards["auto"].details.isHidden()

    page.update_scripts(ScriptConfiguration(), tmp_path, [])
    assert not page.cards
    assert page.automatic.empty.isVisible() and page.custom.empty.isVisible()


def test_script_wizard_card_navigation_keeps_the_automatic_target(qtbot, tmp_path):
    parent = QWidget()
    parent.resize(750, 650)
    qtbot.addWidget(parent)
    parent.show()
    snapshot = Snapshot("demo", "Example", "")
    snapshot.directories = [
        SnapDirAssociation(0, str(tmp_path / "first"), "folder-a"),
        SnapDirAssociation(1, str(tmp_path / "second"), "folder-b"),
    ]
    catalogue_path = tmp_path / "Catalogue"
    wizard = ScriptWizard(ScriptConfiguration(), catalogue_path, [snapshot], parent)
    wizard.show()
    wizard.yesButton.click()
    assert wizard.stack.currentIndex() == 0
    assert wizard.error.isVisible()

    wizard.name.setText("Replace configuration")
    wizard.yesButton.click()
    qtbot.mouseClick(wizard.mode.cards["automatic"], Qt.MouseButton.LeftButton)
    assert wizard.mode.value() == "automatic"
    assert wizard.trigger_settings.isVisible() and wizard.enabled.isVisible()
    wizard.enabled.setChecked(False)
    wizard.yesButton.click()
    assert wizard.stack.currentIndex() == 2
    assert wizard.action.isVisible() and not wizard.text_panel.isVisible()
    wizard.action.select("backup")
    assert not wizard.backup_panel.isVisible()
    wizard.yesButton.click()
    assert wizard.backup_panel.isVisible() and not wizard.action.isVisible()
    wizard.back.click()
    wizard.action.select("replace")
    wizard.yesButton.click()
    assert wizard.text_panel.isVisible()
    wizard.target_snapshot.select(snapshot.id)
    assert wizard.folder.value is None
    wizard.folder.select("folder-b")
    wizard.relative.setText("settings.ini")
    wizard.replacement_editor.load(LiteralReplacement("old", "new"))
    wizard.yesButton.click()
    assert wizard.stack.currentIndex() == 4
    wizard.back.click()
    assert wizard.stack.currentIndex() == 3 and wizard.folder.value == "folder-b"
    wizard.yesButton.click()
    wizard.yesButton.click()

    script = wizard.result_config.scripts[0]
    assert script.trigger == Trigger.SNAPSHOT_INSTALLED
    assert not script.enabled
    assert script.snapshot_id == snapshot.id
    assert script.action == ReplaceText(
        "settings.ini", LiteralReplacement("old", "new"), "folder-b"
    )

    editor = ScriptWizard(wizard.result_config, catalogue_path, [snapshot], parent, script)
    assert editor.name.text() == script.name
    assert editor.mode.value() == "automatic"
    assert editor.target_snapshot.value == snapshot.id
    assert editor.folder.value == "folder-b"


def test_wizard_reference_picker_filters_and_selects_by_stable_id(qtbot):
    parent = QWidget()
    parent.resize(720, 600)
    qtbot.addWidget(parent)
    parent.show()
    dialog = ReferenceDialog(
        "Select snapshot", [("one", "Development"), ("two", "Production")], parent
    )
    dialog.show()
    dialog.search.setText("missing")
    assert not dialog.yesButton.isEnabled()
    dialog.search.setText("prod")
    assert dialog.filtered.rowCount() == 1
    assert dialog.yesButton.isEnabled()
    assert dialog.validate()
    assert dialog.selected == "two"
