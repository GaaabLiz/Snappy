"""Verify local scripts, post-operation dispatch, and the Fluent wizard."""

import json
from dataclasses import replace
from pathlib import Path
from shutil import which
from tempfile import TemporaryDirectory

import pytest
from pylizlib.core.os.snap import SnapDirAssociation, Snapshot, SnapshotCatalogue, SnapshotSettings
from pylizlib.qt.processes import CommandError, ShellRunner
from pylizlib.qtfw.ui.selection import ReferenceDialog
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget

from snappy.application import i18n
from snappy.domain.scripts import (
    Command,
    CreateBackup,
    IniReplacement,
    JsonReplacement,
    LiteralReplacement,
    RegexReplacement,
    ReplaceLocation,
    ReplaceText,
    RunCommands,
    Script,
    ScriptConfiguration,
    ScriptEvent,
    Shell,
    ShellProfile,
    Trigger,
    Variable,
)
from snappy.model.script_management.actions import replace_text
from snappy.model.script_management.service import ScriptService, _shell_command
from snappy.model.script_management.storage import ScriptStore
from snappy.view.scripts import ScriptsPage
from snappy.view.scripts_wizard_dialog import ScriptWizard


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


@pytest.mark.parametrize(
    ("path", "rule", "message"),
    [
        ("settings.txt", RegexReplacement("[", "new"), "Invalid regular expression"),
        ("settings.txt", IniReplacement("One", "key", "value"), "Choose a .ini file"),
    ],
)
def test_script_storage_validates_replacement_rules(tmp_path, path, rule, message):
    store = ScriptStore(tmp_path / "Scripts")
    script = Script("replace", "Replace", ReplaceText(str((tmp_path / path).resolve()), rule))

    with pytest.raises(ValueError, match=message):
        store.save(ScriptConfiguration(scripts=(script,)), expected=store.load())
    assert not store.config_path.exists()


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
            ReplaceText(
                "config.ini", LiteralReplacement("old", "new"), folder_b, ReplaceLocation.TRIGGER
            ),
            Trigger.SNAPSHOT_INSTALLED,
            catalogue_path=str(catalogue.path_catalogue),
            snapshot_id=snapshot.id,
        )
        bad = replace(
            script,
            id="bad",
            name="Missing file",
            action=ReplaceText(
                "missing", LiteralReplacement("old", "new"), folder_b, ReplaceLocation.TRIGGER
            ),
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
def test_shell_output_variables_exit_and_timeout(qapp, tmp_path):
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
    shell.run(_shell_command(command, {"NAME": "a value; $(literal)"}, tmp_path), output.append)
    assert "".join(output) == "a value; $(literal)"
    with pytest.raises(CommandError) as failed:
        shell.run(
            _shell_command(replace(command, text="exit 9"), {"NAME": ""}, tmp_path), output.append
        )
    assert failed.value.code == 9
    with pytest.raises(CommandError, match="timeout"):
        shell.run(
            _shell_command(
                replace(command, text="while :; do :; done", timeout_seconds=1),
                {"NAME": ""},
                tmp_path,
            ),
            output.append,
        )


@pytest.mark.parametrize(
    ("language", "next_label", "save_label"),
    [("en", "Next", "Save"), ("it", "Avanti", "Salva")],
)
def test_fluent_wizard(qtbot, tmp_path, monkeypatch, language, next_label, save_label):
    monkeypatch.setattr(i18n, "_current_language", language)
    parent = QWidget()
    parent.resize(900, 750)
    qtbot.addWidget(parent)
    parent.show()
    command = Command("one", "Print", Shell.POSIX, str(tmp_path / "sh"), "echo hi")
    wizard = ScriptWizard(ScriptConfiguration(commands=(command,)), tmp_path, [], parent)
    wizard.show()
    assert wizard.yesButton.text() == next_label
    wizard.identity.name.setText("Manual script")
    qtbot.mouseClick(wizard.identity.kind.cards["shell"], Qt.MouseButton.LeftButton)
    assert wizard.identity.kind.value() == "shell"
    assert not wizard.launch.mode.cards["automatic"].isEnabled()
    assert not wizard.launch.enabled.isVisible()
    wizard.yesButton.click()
    assert not wizard.launch.enabled.isVisible()
    wizard.yesButton.click()
    assert wizard.stack.currentIndex() == 2
    assert (
        wizard.action_step.shell_action.isVisible() and not wizard.setup.command_panel.isVisible()
    )
    wizard.yesButton.click()
    assert (
        wizard.setup.command_panel.isVisible() and not wizard.action_step.shell_action.isVisible()
    )
    wizard.setup.sequence.ids.append(command.id)
    wizard.setup.sequence.reload()
    wizard.yesButton.click()
    assert wizard.stack.currentIndex() == 4
    assert wizard.yesButton.text() == save_label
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
        "Execution history",
        "Import script",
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
        page.cards["auto"].edit_action.trigger()
    assert edit.args == ["auto"]
    with qtbot.waitSignal(page.remove_requested) as remove:
        page.cards["manual"].remove_action.trigger()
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
    assert wizard.identity.name_error.isVisible()
    assert wizard.identity.name_error.text() == "Enter a script name."

    wizard.identity.name.setText("Replace configuration")
    wizard.yesButton.click()
    qtbot.mouseClick(wizard.launch.mode.cards["automatic"], Qt.MouseButton.LeftButton)
    assert wizard.launch.mode.value() == "automatic"
    assert wizard.launch.trigger_settings.isVisible() and wizard.launch.enabled.isVisible()
    wizard.launch.enabled.select("disabled")
    wizard.launch.filters.scope.select("all")
    wizard.yesButton.click()
    assert wizard.stack.currentIndex() == 2
    assert wizard.action_step.action.isVisible() and not wizard.setup.text_panel.isVisible()
    wizard.action_step.action.select("backup")
    assert not wizard.setup.backup_panel.isVisible()
    wizard.yesButton.click()
    assert wizard.setup.backup_panel.isVisible() and not wizard.action_step.action.isVisible()
    wizard.back.click()
    wizard.action_step.action.select("replace")
    wizard.yesButton.click()
    assert wizard.setup.text_panel.isVisible()
    wizard.setup.text_panel.location.select(ReplaceLocation.SNAPSHOT)
    assert wizard.setup.catalogue_scope_note.isVisible()
    assert str(catalogue_path) in wizard.setup.catalogue_scope_note.text()
    assert wizard.launch.filters.scope.value() == "current"
    assert not wizard.launch.filters.scope.cards["all"].isEnabled()
    wizard.setup.text_panel.location.select(ReplaceLocation.TRIGGER)
    assert wizard.setup.catalogue_scope_note.isHidden()
    assert wizard.launch.filters.scope.value() == "all"
    assert wizard.launch.filters.scope.cards["all"].isEnabled()
    wizard.setup.text_panel.location.select(ReplaceLocation.SNAPSHOT)
    wizard.back.click()
    wizard.back.click()
    assert wizard.launch.filters.scope_note.isVisible()
    wizard.yesButton.click()
    wizard.yesButton.click()
    wizard.setup.text_panel.target_snapshot.select(snapshot.id)
    wizard.setup.text_panel.folder_scope.select("one")
    assert wizard.setup.text_panel.folder.value is None
    wizard.setup.text_panel.folder.select("folder-b")
    wizard.setup.text_panel.relative.setText("settings.ini")
    wizard.setup.text_panel.replacement_editor.load(LiteralReplacement("old", "new"))
    wizard.yesButton.click()
    assert wizard.stack.currentIndex() == 4
    wizard.back.click()
    assert wizard.stack.currentIndex() == 3 and wizard.setup.text_panel.folder.value == "folder-b"
    wizard.yesButton.click()
    wizard.yesButton.click()

    script = wizard.result_config.scripts[0]
    assert script.trigger == Trigger.SNAPSHOT_INSTALLED
    assert not script.enabled
    assert not script.snapshot_id
    assert script.catalogue_path == str(catalogue_path)
    enabled = replace(script, enabled=True)
    event = ScriptEvent(Trigger.SNAPSHOT_INSTALLED, catalogue_path, snapshot.id)
    assert enabled.matches(event)
    assert not enabled.matches(replace(event, catalogue_path=tmp_path / "Other catalogue"))
    assert script.action == ReplaceText(
        "settings.ini",
        LiteralReplacement("old", "new"),
        "folder-b",
        ReplaceLocation.SNAPSHOT,
        snapshot.id,
    )

    editor = ScriptWizard(wizard.result_config, catalogue_path, [snapshot], parent, script)
    assert editor.identity.name.text() == script.name
    assert editor.launch.mode.value() == "automatic"
    assert editor.setup.text_panel.target_snapshot.value == snapshot.id
    assert editor.setup.text_panel.folder.value == "folder-b"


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


@pytest.mark.parametrize(
    ("first_only", "expected"), [(True, "new-a\r\nold-b\r\n"), (False, "new-a\r\nnew-b\r\n")]
)
def test_regex_replacement_with_backreferences_preserves_encoding(tmp_path, first_only, expected):
    target = tmp_path.resolve() / "settings.conf"
    target.write_bytes(b"\xfe\xff" + "old-a\r\nold-b\r\n".encode("utf-16-be"))
    rule = RegexReplacement(r"(?m)^old-(?P<name>\w+)$", r"new-\g<name>", first_only)
    replace_text(ReplaceText(str(target), rule), None)
    assert target.read_bytes() == b"\xfe\xff" + expected.encode("utf-16-be")


@pytest.mark.parametrize(
    ("extension", "source", "rule", "expected"),
    [
        (
            "ini",
            "# keep\n[One]\nPort : old\n; notes\n[Two]\nPort = untouched\n",
            IniReplacement("One", "Port", "new%value"),
            "# keep\n[One]\nPort : new%value\n; notes\n[Two]\nPort = untouched\n",
        ),
        (
            "json",
            '{\n  "nested": {"port": 7},\n  "port" : "old",\n  "other": 1.234567890123456789\n}\n',
            JsonReplacement("port", "0.1234567890123456789"),
            (
                '{\n  "nested": {"port": 7},\n  "port" : 0.1234567890123456789,\n'
                '  "other": 1.234567890123456789\n}\n'
            ),
        ),
    ],
)
def test_formatters_change_only_the_target_value(tmp_path, extension, source, rule, expected):
    target = tmp_path.resolve() / f"settings.{extension}"
    target.write_text(source)
    replace_text(ReplaceText(str(target), rule), None)
    assert target.read_text() == expected


def test_invalid_replacements_leave_original_files_byte_identical(tmp_path):
    target = tmp_path.resolve() / "settings.json"
    original = b'{"a": 1, "a": 2}'
    target.write_bytes(original)
    for rule in (
        RegexReplacement("[", "new"),
        RegexReplacement("(a)", r"\2"),
        RegexReplacement("no match", "new"),
        IniReplacement("One", "key", "changed"),
        JsonReplacement("a", "false"),
    ):
        with pytest.raises(ValueError):
            replace_text(ReplaceText(str(target), rule), None)
        assert target.read_bytes() == original

    target.write_text('{"existing": 1}')
    with pytest.raises(ValueError, match="The JSON key does not exist: missing"):
        replace_text(ReplaceText(str(target), JsonReplacement("missing", "true")), None)
    assert target.read_text() == '{"existing": 1}'

    target.write_bytes(b"\x00\x01\x02\x03")
    with pytest.raises(ValueError, match="text file"):
        replace_text(ReplaceText(str(target), LiteralReplacement("x", "y")), None)


def test_load_version_one_replacements_and_round_trip_new_modes(tmp_path):
    path = tmp_path.resolve()
    store = ScriptStore(path)
    legacy_path = str(path / "old.txt")
    store.config_path.write_text(
        json.dumps(
            {
                "version": 1,
                "variables": [],
                "commands": [],
                "scripts": [
                    {
                        "id": "legacy",
                        "name": "Legacy",
                        "trigger": None,
                        "action": {
                            "type": "replace_text",
                            "path": legacy_path,
                            "find": "old",
                            "replacement": "new",
                        },
                    }
                ],
            }
        )
    )
    current = store.load()
    assert current.scripts[0].action == ReplaceText(legacy_path, LiteralReplacement("old", "new"))

    new = [
        Script(str(i), str(i), ReplaceText(str(path / filename), rule))
        for i, (filename, rule) in enumerate(
            (
                ("regex.txt", RegexReplacement("word", "new", False)),
                ("ini.ini", IniReplacement("section", "key", "value")),
                ("json.json", JsonReplacement("key", "null")),
            )
        )
    ]
    expected = replace(current, scripts=(*current.scripts, *new))
    store.save(expected, expected=current)
    assert store.load() == expected


def test_wizard_changes_replacement_fields_and_reopens_the_saved_configuration(qtbot, tmp_path):
    parent = QWidget()
    parent.resize(750, 650)
    qtbot.addWidget(parent)
    parent.show()
    catalogue = tmp_path / "Catalogue"
    wizard = ScriptWizard(ScriptConfiguration(), catalogue, [], parent)
    wizard.show()
    wizard.identity.name.setText("Replace configuration")
    wizard.yesButton.click()
    wizard.yesButton.click()
    wizard.action_step.action.select("replace")
    wizard.yesButton.click()
    assert wizard.stack.currentIndex() == 3

    editor = wizard.setup.text_panel.replacement_editor
    assert editor.literal.isVisible()
    qtbot.mouseClick(editor.modes.cards["regex"], Qt.MouseButton.LeftButton)
    assert editor.regex_panel.isVisible() and not editor.literal.isVisible()
    pattern, template = editor.regex.fields
    pattern.setPlainText("(old)")
    template.setPlainText(r"new-\1")
    assert editor.first_only.isChecked()
    editor.first_only.click()
    assert editor.rule() == RegexReplacement("(old)", r"new-\1", False)

    qtbot.mouseClick(editor.modes.cards["formatter"], Qt.MouseButton.LeftButton)
    formatter = editor.formatter
    assert formatter.section_row.isVisible() and formatter.ini_panel.isVisible()
    assert not formatter.json_panel.isVisible() and not editor.regex_panel.isVisible()
    formatter.section.setText("General")
    formatter.key.setText("theme")
    formatter.ini_value.setText("dark")
    assert editor.rule() == IniReplacement("General", "theme", "dark")

    qtbot.mouseClick(formatter.formats.cards["json"], Qt.MouseButton.LeftButton)
    assert formatter.json_panel.isVisible() and not formatter.section_row.isVisible()
    formatter.json_value.setPlainText('"dark"')
    wizard.setup.text_panel.file.setText(str(tmp_path / "settings.ini"))
    wizard.yesButton.click()
    assert wizard.stack.currentIndex() == 3
    assert wizard.error.isVisible()
    target = tmp_path / "settings.json"
    wizard.setup.text_panel.file.setText(str(target))
    wizard.yesButton.click()
    assert wizard.stack.currentIndex() == 4
    wizard.yesButton.click()
    assert wizard.result_config is not None
    script = wizard.result_config.scripts[0]
    assert script.action == ReplaceText(str(target), JsonReplacement("theme", '"dark"'))

    reopened = ScriptWizard(wizard.result_config, catalogue, [], parent, script)
    assert reopened.setup.text_panel.replacement_editor.modes.value() == "formatter"
    assert reopened.setup.text_panel.replacement_editor.formatter.formats.value() == "json"
    assert reopened.setup.text_panel.replacement_editor.rule() == script.action.rule


def test_automatic_filters_round_trip_and_dispatch(tmp_path):
    root = tmp_path.resolve()
    catalogue = SnapshotCatalogue(
        root / "catalogue", SnapshotSettings(backup_path=root / "backups")
    )
    store = ScriptStore(root / "Scripts")
    scripts = (
        Script(
            "selected",
            "Selected",
            CreateBackup(),
            Trigger.SNAPSHOT_CREATED,
            snapshot_ids=("one", "two"),
        ),
        Script(
            "tagged",
            "Tagged",
            CreateBackup(),
            Trigger.SNAPSHOT_CREATED,
            snapshot_tags=("production", "testing"),
        ),
    )
    config = ScriptConfiguration(scripts=scripts)
    store.save(config, expected=store.load())
    assert store.load() == config
    service = ScriptService(store)

    for key, tags in (("one", []), ("three", ["testing"]), ("four", ["other"])):
        event = ScriptEvent(Trigger.SNAPSHOT_CREATED, catalogue.path_catalogue, key)
        service.perform(
            catalogue,
            event,
            lambda: catalogue.create_snapshot(snap_id=key, name=key, directory_paths=[], tags=tags),
        )
    assert {run.script_name for run in store.history()} == {"Selected", "Tagged"}
    assert len(store.history()) == 2
    assert all(run.success for run in store.history())


def test_snapshot_picker_keeps_checks_when_filtering(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = ReferenceDialog(
        "Select snapshots", [("one", "First"), ("two", "Second")], parent, checked=("one",)
    )
    dialog.search.setText("second")
    assert dialog.filtered.rowCount() == 1
    assert dialog.filtered.setData(
        dialog.filtered.index(0, 0), Qt.CheckState.Checked, Qt.ItemDataRole.CheckStateRole
    )
    assert dialog.validate()
    assert dialog.checked == ("one", "two")


def test_replacement_targets_are_independent_of_the_trigger(tmp_path):
    root = tmp_path.resolve()
    first, second, missing = (root / name for name in ("first", "second", "missing"))
    for folder in (first, second, missing):
        folder.mkdir()
    for folder in (first, second):
        (folder / "test.ini").write_text("old")
    rule = LiteralReplacement("old", "new")
    event = ScriptEvent(
        Trigger.SNAPSHOT_INSTALLED,
        root / "catalogue",
        "installed",
        associations=(("first", first), ("second", second), ("missing", missing)),
    )
    replace_text(ReplaceText("test.ini", rule, location=ReplaceLocation.TRIGGER), event)
    assert [(folder / "test.ini").read_text() for folder in (first, second)] == ["new", "new"]
    assert not (missing / "test.ini").exists()

    (first / "test.ini").write_text("old")
    replace_text(ReplaceText(str(first / "test.ini"), rule), event)
    assert (first / "test.ini").read_text() == "new"


def test_replacement_specific_snapshot_can_target_one_folder(tmp_path):
    root = tmp_path.resolve()
    catalogue = SnapshotCatalogue(root / "catalogue")
    first, second = (root / name for name in ("first", "second"))
    for folder in (first, second):
        folder.mkdir()
        (folder / "test.ini").write_text("old")
    snapshot = catalogue.create_snapshot(
        snap_id="target", name="Target", directory_paths=[first, second]
    )
    folder_id = next(
        item.folder_id for item in snapshot.directories if Path(item.original_path) == second
    )
    action = ReplaceText(
        "test.ini",
        LiteralReplacement("old", "new"),
        folder_id,
        ReplaceLocation.SNAPSHOT,
        snapshot.id,
    )
    with pytest.raises(ValueError, match="The target files changed"):
        replace_text(action, None, catalogue=catalogue, confirmed_paths=(first / "test.ini",))

    replace_text(action, None, catalogue=catalogue, confirmed_paths=(second / "test.ini",))
    assert (first / "test.ini").read_text() == "old"
    assert (second / "test.ini").read_text() == "new"


def test_cli_output_is_streamed_persisted_and_visible_in_run_details(tmp_path, qtbot):
    from sqlite3 import connect
    from zipfile import ZipFile

    from pylizlib.core.log.run_logs import RunLogStore

    from snappy.view.script_execution import ScriptRunDetails

    executable = which("sh")
    if executable is None:
        pytest.skip("POSIX shell is unavailable")
    root = tmp_path.resolve()
    store = ScriptStore(root)
    with connect(root / "history.db") as db:
        db.execute(
            "CREATE TABLE runs (date TEXT, script_name TEXT, trigger TEXT, "
            "duration REAL, success INTEGER, code INTEGER, reason TEXT)"
        )
        db.execute("INSERT INTO runs VALUES ('yesterday', 'Previous', NULL, 1, 1, NULL, '')")

    command = Command(
        "one", "Print", Shell.POSIX, executable, "printf 'hello'; printf 'diagnostic' >&2; exit 7"
    )
    first = Command("first", "First", Shell.POSIX, executable, "printf 'first'")
    skipped = Command("last", "Last", Shell.POSIX, executable, "printf 'must not run'")
    script = Script("test", "CLI", RunCommands((first.id, command.id, skipped.id)))
    service = ScriptService(store)
    parent = QWidget()
    qtbot.addWidget(parent)
    window = ScriptRunDetails(script.name, parent, logs_root=root / "Logs")
    run = service.run(
        SnapshotCatalogue(root / "catalogue"),
        ScriptConfiguration(commands=(first, command, skipped), scripts=(script,)),
        script,
    )

    assert window.isHidden()
    assert not window.isModal()
    assert "hello" in run.output and "diagnostic" in run.output and run.code == 7
    latest, legacy = store.history()
    assert latest == run
    assert legacy.script_name == "Previous" and not legacy.output
    window.show_result(latest)
    window.show()
    assert window.isVisible()
    assert window.metrics[1].text() == "7"
    assert [entry[2] for entry in latest.command_runs] == ["completed", "failed", "cancelled"]
    qtbot.waitUntil(lambda: window.console.toPlainText() == "first")
    window.command_selector.setCurrentIndex(1)
    qtbot.waitUntil(lambda: window.console.toPlainText() == "hello")
    window.stream_selector.setCurrentIndex(1)
    qtbot.waitUntil(lambda: window.console.toPlainText() == "diagnostic")
    window.stream_selector.setCurrentIndex(2)
    assert window.console.toPlainText() == ""
    window.command_selector.setCurrentIndex(2)
    window.stream_selector.setCurrentIndex(0)
    assert window.console.toPlainText() == ""
    assert window.export.isEnabled()
    log_store = RunLogStore(root / "Logs")
    logs = log_store.paths(latest.log_id)
    assert logs["stdout"].read_bytes() == b"firsthello"
    assert logs["stderr"].read_bytes() == b"diagnostic"
    assert logs["stdin"].read_bytes() == b""
    archive = root / "logs.zip"
    log_store.export(latest.log_id, archive)
    with ZipFile(archive) as exported:
        assert set(exported.namelist()) == {"stdin.log", "stdout.log", "stderr.log"}
        assert exported.read("stdout.log") == b"firsthello"
        assert exported.read("stderr.log") == b"diagnostic"
    single_log = root / "error.log"
    log_store.export(latest.log_id, single_log, "stderr")
    assert single_log.read_bytes() == b"diagnostic"
    window.close()


def test_shell_discovery_keeps_custom_and_ignored_profiles(tmp_path, monkeypatch):
    from snappy.model.script_management import shells

    executable = tmp_path / "bash"
    executable.write_text("")
    executable.chmod(0o700)
    ignored = ShellProfile("Ignored", str(tmp_path / "ignored"), Shell.POSIX)
    Path(ignored.executable).write_text("")
    Path(ignored.executable).chmod(0o700)
    custom = ShellProfile("Custom", str(tmp_path / "custom"), Shell.POSIX)
    discovered = ShellProfile("Bash", str(executable), Shell.POSIX)
    profiles = [custom]

    def save(updated):
        profiles[:] = updated

    monkeypatch.setattr(shells, "shell_profiles", lambda: profiles.copy())
    monkeypatch.setattr(shells, "save_shells", save)
    monkeypatch.setattr(shells, "discover_installed_shells", lambda: [discovered, ignored])
    monkeypatch.setattr(shells.app_settings, "get", lambda _: [ignored.executable])
    shells.discover_shells()
    shells.discover_shells()
    assert profiles == [custom, discovered]


def test_command_editor_uses_configured_shells(qtbot, monkeypatch):
    from snappy.view import scripts_commands as command_editor
    from snappy.view import setting_custom as shell_settings

    profiles = [
        ShellProfile("My shell", "/bin/sh", Shell.POSIX),
        ShellProfile("My PowerShell", "/opt/bin/pwsh", Shell.POWERSHELL),
    ]
    monkeypatch.setattr(command_editor, "shell_profiles", lambda: profiles)
    monkeypatch.setattr(shell_settings, "shell_profiles", lambda: profiles)
    parent = QWidget()
    qtbot.addWidget(parent)
    card = shell_settings._ScriptsShellSettingsCard(parent)
    dialog = command_editor.CommandEditor(parent, [])
    assert len(card.widgets) == 3
    parent.show()
    dialog.show()
    assert not dialog.shell.grab().isNull()
    assert dialog.shell.count() == 2
    dialog.shell.setCurrentIndex(1)
    dialog.name.setText("Example")
    dialog.text.setPlainText("echo example")
    assert dialog.validate()
    assert dialog.get_command().executable == "/opt/bin/pwsh"
    assert dialog.get_command().shell is Shell.POWERSHELL


def test_command_editor_highlights_arguments_and_inserts_environment_reference(qtbot, monkeypatch):
    from snappy.view import scripts_commands as command_editor
    from snappy.view import scripts_commands as command_input

    profiles = [
        ShellProfile("Bash", "/bin/bash", Shell.POSIX),
        ShellProfile("PowerShell", "/opt/bin/pwsh", Shell.POWERSHELL),
    ]
    monkeypatch.setattr(command_editor, "shell_profiles", lambda: profiles.copy())
    monkeypatch.setenv("SNAPPY_TEST_VISIBLE", "value-not-in-the-picker")
    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = command_editor.CommandEditor(
        parent, [Variable("PROJECT", "path"), Variable("OTHER", "ignored")]
    )

    dialog.variables.completer.activated.emit("PROJECT")
    assert dialog.variables.selected == ["PROJECT"]
    assert dialog.variables.chips.count() == 1
    assert dialog.variables.model.stringList() == ["OTHER"]
    dialog.text.setPlainText('echo "Hello world"')
    dialog.text.highlighter.rehighlight()
    assert [item.length for item in dialog.text.document().firstBlock().layout().formats()] == [
        4,
        13,
    ]

    captured = []
    real_picker = command_input.VariablePicker

    class Picker:
        def __init__(self, available, passed, parent):
            picker = real_picker(available, passed, parent)
            captured.append(picker)
            self.selected = "SNAPPY_VAR_PROJECT"

        def exec(self):
            return True

    monkeypatch.setattr(command_input, "VariablePicker", Picker)
    dialog.shell.setCurrentIndex(1)
    dialog.text.setPlainText("echo ")
    cursor = dialog.text.textCursor()
    cursor.movePosition(cursor.MoveOperation.End)
    dialog.text.setTextCursor(cursor)
    dialog.text._choose_variable()
    assert dialog.text.toPlainText() == "echo $env:SNAPPY_VAR_PROJECT"
    picker = captured[0]
    snappy_rows, system_rows = picker.filters
    assert snappy_rows.rowCount() == 2
    assert snappy_rows.index(0, 0).data() == "SNAPPY_VAR_PROJECT"
    assert snappy_rows.index(1, 0).data(Qt.ItemDataRole.ToolTipRole) == "Not passed to the command"
    assert not snappy_rows.index(0, 0).data(Qt.ItemDataRole.DecorationRole).isNull()
    picker.tabs.items["system"].click()
    assert picker.pages.currentIndex() == 1
    picker.search.setText("SNAPPY_TEST_VISIBLE")
    assert system_rows.rowCount() == 1
    assert picker.validate() and picker.selected == "SNAPPY_TEST_VISIBLE"

    dialog.variables.chips.itemAt(0).widget().click()
    assert dialog.variables.selected == []
    assert command_input.ShellCommandInput.variable_reference("HOME", profiles[0]) == "${HOME}"
    cmd = ShellProfile("CMD", "cmd.exe", Shell.CMD)
    assert command_input.ShellCommandInput.variable_reference("TEMP", cmd) == "%TEMP%"


def test_command_editor_creates_and_passes_a_global_variable(qtbot, monkeypatch, tmp_path):
    from snappy.controller.scripts import ScriptsController
    from snappy.view import scripts_commands as command_editor

    store = ScriptStore(tmp_path)
    controller = ScriptsController.__new__(ScriptsController)
    from PySide6.QtCore import QObject

    QObject.__init__(controller)
    controller.store = store
    controller.config = store.load()
    parent = QWidget()
    qtbot.addWidget(parent)

    class VariableDialog(command_editor.VariableEditor):
        def exec(self):
            self.key.setText("NEW_VAR")
            self.value.setText("value")
            return True

    monkeypatch.setattr(command_editor, "VariableEditor", VariableDialog)
    editor = command_editor.CommandEditor(parent, [], save_variable=controller._create_variable)
    editor.variables.create_button.click()
    assert store.load().variables == (Variable("NEW_VAR", "value"),)
    assert editor.variables.selected == ["NEW_VAR"]


def test_replacement_preserves_save_during_metadata_copy(tmp_path, monkeypatch):
    from pylizlib.core.os.filesystem import text_replacement

    target = tmp_path.resolve() / "settings.txt"
    target.write_text("old")
    original_copystat = text_replacement.shutil.copystat

    def save_then_copy(*args, **kwargs):
        target.write_text("external save")
        return original_copystat(*args, **kwargs)

    monkeypatch.setattr(text_replacement.shutil, "copystat", save_then_copy)
    with pytest.raises(ValueError, match="The target file changed"):
        replace_text(ReplaceText(str(target), LiteralReplacement("old", "new")), None)
    assert target.read_text() == "external save"


def test_replacement_keeps_destination_and_original_if_interrupted_at_publication(
    tmp_path, monkeypatch
):
    from pylizlib.core.os.filesystem import text_replacement

    target = tmp_path.resolve() / "settings.txt"
    target.write_text("old")
    exchange = text_replacement.exchange_file

    def stop_after_exchange(path, pending, previous):
        assert path.read_text() == "old"
        exchange(path, pending, previous)
        raise SystemExit(47)

    monkeypatch.setattr(text_replacement, "exchange_file", stop_after_exchange)
    with pytest.raises(SystemExit):
        replace_text(ReplaceText(str(target), LiteralReplacement("old", "new")), None)
    assert target.read_text() == "new"
    backups = list(target.parent.glob(".snappy-replacement-*/settings.txt"))
    assert [backup.read_text() for backup in backups] == ["old"]


def test_replacement_validates_every_target_before_publishing(tmp_path):
    root = tmp_path.resolve()
    directories = (root / "one", root / "two")
    for directory, contents in zip(directories, ("old", "different"), strict=True):
        directory.mkdir()
        (directory / "settings.txt").write_text(contents)
    event = ScriptEvent(
        Trigger.SNAPSHOT_INSTALLED,
        root,
        associations=(("one", directories[0]), ("two", directories[1])),
    )
    action = ReplaceText(
        "settings.txt", LiteralReplacement("old", "new"), location=ReplaceLocation.TRIGGER
    )
    with pytest.raises(ValueError, match="The text to replace must appear exactly once"):
        replace_text(action, event)
    assert (directories[0] / "settings.txt").read_text() == "old"
    assert (directories[1] / "settings.txt").read_text() == "different"


@pytest.mark.skipif(which("sh") is None, reason="POSIX shell is unavailable")
def test_shell_timeout_stops_processes_started_by_the_command(qapp, tmp_path):
    from time import sleep

    root = tmp_path.resolve()
    command = Command(
        "one",
        "Child",
        Shell.POSIX,
        str(which("sh")),
        "(sleep 1.4; printf done > child.txt) & wait",
        timeout_seconds=1,
    )
    with pytest.raises(CommandError, match="timeout"):
        ShellRunner().run(_shell_command(command, {}, root))
    sleep(0.55)
    assert not (root / "child.txt").exists()


def test_script_history_protects_new_and_existing_files(tmp_path):
    import os
    import stat

    from snappy.domain.scripts import RunRecord

    if os.name != "posix":
        pytest.skip("Unix file permissions")
    store = ScriptStore(tmp_path)
    run = RunRecord("today", "CLI", None, 1, True, output="private")
    store.record(run)
    db = tmp_path / "history.db"
    assert stat.S_IMODE(db.stat().st_mode) == 0o600
    db.chmod(0o644)
    assert store.history() == [run]
    assert stat.S_IMODE(db.stat().st_mode) == 0o600


def test_history_reads_summaries_without_loading_output(tmp_path):
    import sqlite3
    from contextlib import closing

    from snappy.domain.scripts import RunRecord

    store = ScriptStore(tmp_path)
    run = RunRecord("today", "CLI", None, 1, True, output="large" * 10_000)
    store.record(run)
    with closing(sqlite3.connect(tmp_path / "history.db")) as writer:
        writer.execute("BEGIN IMMEDIATE")
        [(run_id, summary)] = store.history_summaries()
        assert summary.script_name == "CLI" and summary.output == ""
        assert store.history_details(run_id) == run


def test_duplicate_trigger_matches_source_and_receives_new_snapshot(tmp_path, monkeypatch):
    from snappy.model.script_management import service as script_service

    root = tmp_path.resolve()
    catalogue = SnapshotCatalogue(root / "catalogue")
    original = catalogue.create_snapshot(snap_id="source", name="Source", directory_paths=[])
    store = ScriptStore(root / "Scripts")
    script = Script(
        "duplicate",
        "Backup copy",
        CreateBackup(),
        Trigger.SNAPSHOT_DUPLICATED,
        snapshot_ids=(original.id,),
    )
    store.save(ScriptConfiguration(scripts=(script,)), expected=store.load())
    observed = []
    monkeypatch.setattr(
        script_service, "create_backup", lambda _, _action, event: observed.append(event)
    )
    event = ScriptEvent(
        Trigger.SNAPSHOT_DUPLICATED,
        catalogue.path_catalogue,
        original.id,
        source_snapshot_id=original.id,
    )
    ScriptService(store).perform(catalogue, event, lambda: catalogue.duplicate_by_id(original.id))
    assert len(observed) == 1
    assert observed[0].snapshot_id != original.id
    assert observed[0].snapshot_name == "Source Copy"
    assert observed[0].source_snapshot_id == original.id


def test_command_highlighting_handles_unfinished_arguments():
    from snappy.view.scripts_commands import ArgumentHighlighter

    unfinished = "x" * 8000 + '"'
    assert list(ArgumentHighlighter._argument_spans(unfinished)) == [(0, len(unfinished))]
    assert list(ArgumentHighlighter._argument_spans('echo "😀 text"')) == [(0, 4), (5, 9)]


@pytest.mark.skipif(which("sh") is None, reason="POSIX shell is unavailable")
def test_cli_exposes_only_selected_snappy_variables(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("SNAPPY_VAR_OMITTED", "inherited")
    monkeypatch.setenv("SNAPPY_VAR_PASSED", "old")
    output = []
    command = Command(
        "one",
        "Environment",
        Shell.POSIX,
        str(which("sh")),
        'printf "%s/%s" "$SNAPPY_VAR_PASSED" "${SNAPPY_VAR_OMITTED-unset}"',
        ("PASSED",),
    )
    ShellRunner().run(_shell_command(command, {"PASSED": "configured"}, tmp_path), output.append)
    assert "".join(output) == "configured/unset"


def test_regex_can_match_a_literal_crlf(tmp_path):
    target = tmp_path.resolve() / "settings.txt"
    target.write_bytes(b"first\r\nsecond\r\n")
    action = ReplaceText(str(target), RegexReplacement(r"\r\n", " | "))
    replace_text(action, None)
    assert target.read_bytes() == b"first | second\r\n"


def test_shell_discovery_survives_an_unwritable_settings_file(monkeypatch, tmp_path):
    from snappy.model.script_management import shells

    executable = tmp_path / "sh"
    executable.write_text("")
    executable.chmod(0o700)
    profile = ShellProfile("Shell", str(executable), Shell.POSIX)
    monkeypatch.setattr(shells, "discover_installed_shells", lambda: [profile])
    monkeypatch.setattr(shells.app_settings, "get", lambda _: [])

    def readonly(_):
        raise PermissionError("Read-only settings")

    monkeypatch.setattr(shells, "save_shells", readonly)
    shells.discover_shells()


def test_replacement_does_not_publish_when_another_file_changes_during_preparation(
    tmp_path, monkeypatch
):
    from pylizlib.core.os.filesystem import text_replacement

    root = tmp_path.resolve()
    first, second = root / "a", root / "b"
    for folder in (first, second):
        folder.mkdir()
        (folder / "test.txt").write_text("old")
    original_copystat = text_replacement.shutil.copystat

    def change_second(source, *args, **kwargs):
        original_copystat(source, *args, **kwargs)
        if source == second / "test.txt":
            source.write_text("external save")

    monkeypatch.setattr(text_replacement.shutil, "copystat", change_second)
    event = ScriptEvent(
        Trigger.SNAPSHOT_INSTALLED, root, associations=(("first", first), ("second", second))
    )
    action = ReplaceText(
        "test.txt", LiteralReplacement("old", "new"), location=ReplaceLocation.TRIGGER
    )
    with pytest.raises(ValueError, match="The target file changed"):
        replace_text(action, event)
    assert (first / "test.txt").read_text() == "old"
    assert (second / "test.txt").read_text() == "external save"


def test_replacement_rejects_hard_linked_targets_before_publishing(tmp_path):
    import os

    root = tmp_path.resolve()
    first, second = root / "a", root / "b"
    first.mkdir()
    second.mkdir()
    (first / "test.txt").write_text("old")
    os.link(first / "test.txt", second / "test.txt")
    event = ScriptEvent(
        Trigger.SNAPSHOT_INSTALLED, root, associations=(("first", first), ("second", second))
    )
    action = ReplaceText(
        "test.txt", LiteralReplacement("old", "new"), location=ReplaceLocation.TRIGGER
    )
    with pytest.raises(ValueError, match="linked to the same data"):
        replace_text(action, event)
    assert (first / "test.txt").read_text() == "old"
    assert (second / "test.txt").read_text() == "old"


def test_post_update_script_runs_before_other_catalogue_writers(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    from pylizlib.core.os.snap.storage.coordination import SnapshotBusyError

    from snappy.model.script_management import service as module

    root = tmp_path.resolve()
    catalogue = SnapshotCatalogue(root / "catalogue")
    concurrent = SnapshotCatalogue(catalogue.path_catalogue)
    snapshot = catalogue.create_snapshot(snap_id="example", name="Original", directory_paths=[])
    store = ScriptStore(root / "Scripts")
    script = Script("backup", "Backup", CreateBackup(), Trigger.LOCAL_FOLDERS_UPDATED)
    store.save(ScriptConfiguration(scripts=(script,)), expected=store.load())
    observed = []

    def backup(cat, _action, event):
        observed.append(cat.get_by_id(event.snapshot_id).name)

    monkeypatch.setattr(module, "create_backup", backup)

    def update():
        catalogue.update_snapshot_with_result(snapshot.id, name="Updated")
        with ThreadPoolExecutor(max_workers=1) as pool:
            other = pool.submit(concurrent.update_snapshot_with_result, snapshot.id, name="Other")
            with pytest.raises(SnapshotBusyError):
                other.result(timeout=3)

    event = ScriptEvent(Trigger.LOCAL_FOLDERS_UPDATED, catalogue.path_catalogue, snapshot.id)
    ScriptService(store).perform(catalogue, event, update)
    assert observed == ["Updated"]


def test_backup_deletion_warns_if_catalogue_tags_are_unavailable(tmp_path):
    root = tmp_path.resolve()
    catalogue = SnapshotCatalogue(root / "catalogue")
    store = ScriptStore(root / "Scripts")
    tagged = Script(
        "tagged",
        "Tagged",
        CreateBackup("other"),
        Trigger.BACKUP_DELETED,
        snapshot_tags=("production",),
    )
    store.save(ScriptConfiguration(scripts=(tagged,)), expected=store.load())
    service = ScriptService(store)
    warnings = []
    service.warning.connect(warnings.append)
    event = ScriptEvent(Trigger.BACKUP_DELETED, catalogue.path_catalogue, "missing")
    assert service.perform(catalogue, event, lambda: "deleted") == "deleted"
    assert not store.history()
    assert len(warnings) == 1
    assert "snapshot is unavailable in the catalogue" in warnings[0]


def test_replacement_retains_late_writes_to_the_previous_file(tmp_path):
    import os

    if os.name == "nt":
        pytest.skip("Open handles are subject to Windows file-sharing flags.")
    target = tmp_path.resolve() / "settings.txt"
    target.write_text("old")
    recovery_paths = []
    with target.open("r+b") as editor:
        replace_text(
            ReplaceText(str(target), LiteralReplacement("old", "new")),
            None,
            recovery_paths=recovery_paths,
        )
        editor.seek(0)
        editor.write(b"late external save")
        editor.truncate()
    assert target.read_text() == "new"
    [previous] = recovery_paths
    assert previous.parent.parent == target.parent
    assert previous.parent.name.startswith(".snappy-replacement-")
    assert previous.read_text() == "late external save"


def test_regex_preserves_crlf_when_replacing_lines():
    from snappy.model.script_management.replacement_rules import updated_text

    action = ReplaceText("settings.txt", RegexReplacement(r"(?m)^item=.*$", "item=new"))
    assert updated_text("item=old\r\nother=keep\r\n", action) == "item=new\r\nother=keep\r\n"


def test_shell_profiles_round_trip_through_library_domain(monkeypatch, tmp_path):
    from snappy.model.script_management import shells

    stored = []
    monkeypatch.setattr(shells.app_settings, "get", lambda _: stored)
    monkeypatch.setattr(
        shells.app_settings,
        "set",
        lambda _, value: stored.__setitem__(slice(None), value),
    )
    profiles = [ShellProfile("Local shell", str(tmp_path / "sh"), Shell.POSIX)]

    shells.save_shells(profiles)

    assert shells.shell_profiles() == profiles
    assert stored == [
        {"name": "Local shell", "executable": str(tmp_path / "sh"), "family": Shell.POSIX}
    ]


def test_shell_profiles_skip_invalid_saved_entries(monkeypatch, tmp_path):
    from snappy.model.script_management import shells

    valid = {"name": "Shell", "executable": str(tmp_path / "sh"), "family": Shell.POSIX}
    monkeypatch.setattr(
        shells.app_settings,
        "get",
        lambda _: [
            {"name": "", "executable": valid["executable"], "family": "sh"},
            {"name": "Relative", "executable": "sh", "family": "sh"},
            {"name": "Unknown", "executable": valid["executable"], "family": "unknown"},
            valid,
        ],
    )

    assert shells.shell_profiles() == [ShellProfile("Shell", valid["executable"], Shell.POSIX)]


def test_manual_archive_excludes_recovery_but_safety_backup_retains_it(tmp_path):
    from zipfile import ZipFile

    from pylizlib.core.os.snap import BackupType, SnapshotManager

    from snappy.model.catalogue_commands import create_manual_backup

    root = tmp_path.resolve()
    source = root / "files"
    source.mkdir()
    target = source / "file.txt"
    target.write_text("current")
    recovery = source / ".snappy-replacement-example"
    recovery.mkdir()
    (recovery / "file.txt").write_text("previous")
    backups = root / "backups"
    settings = SnapshotSettings(
        backup_path=backups, local_source_excluded_directory_prefixes=(".snappy-replacement-",)
    )
    catalogue = SnapshotCatalogue(root / "catalogue", settings)
    snapshot = catalogue.create_snapshot(
        snap_id="example", name="Example", directory_paths=[source]
    )
    backup_type = BackupType.ASSOCIATED_DIRECTORIES
    manual = create_manual_backup(catalogue, snapshot, backup_type, expected_backup_path=backups)
    safety = SnapshotManager(snapshot, catalogue.path_catalogue, settings).create_backup(
        backups,
        "beforeInstall",
        backup_type,
    )
    with ZipFile(manual) as archive:
        assert not any(recovery.name in item for item in archive.namelist())
    with ZipFile(safety) as archive:
        assert any(recovery.name in item for item in archive.namelist())


def test_scoped_script_accepts_an_alias_of_its_catalogue(tmp_path):
    root = tmp_path.resolve()
    catalogue = root / "Catalogue"
    catalogue.mkdir()
    alias = root / "Catalogue alias"
    try:
        alias.symlink_to(catalogue, target_is_directory=True)
    except OSError:
        pytest.skip("Directory symlinks are unavailable")
    script = Script(
        "a", "Backup", CreateBackup(), Trigger.SNAPSHOT_CREATED, catalogue_path=str(catalogue)
    )
    assert script.matches(ScriptEvent(Trigger.SNAPSHOT_CREATED, alias, "demo"))
    assert not script.matches(ScriptEvent(Trigger.SNAPSHOT_CREATED, root, "demo"))


def test_replacement_reports_when_a_conflict_is_found_after_publication(tmp_path, monkeypatch):
    from pylizlib.core.os.filesystem import text_replacement

    target = tmp_path.resolve() / "settings.txt"
    target.write_text("old")
    original_exchange = text_replacement.exchange_file

    def save_at_exchange(path, pending, previous):
        path.write_text("external save")
        original_exchange(path, pending, previous)

    monkeypatch.setattr(text_replacement, "exchange_file", save_at_exchange)
    with pytest.raises(ValueError, match="The replacement was already published"):
        replace_text(ReplaceText(str(target), LiteralReplacement("old", "new")), None)
    assert target.read_text() == "new"
    assert [
        item.read_text() for item in target.parent.glob(".snappy-replacement-*/settings.txt")
    ] == ["external save"]


def test_trigger_history_write_does_not_hold_catalogue_lock(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    root = tmp_path.resolve()
    catalogue = SnapshotCatalogue(root / "catalogue")
    snapshot = catalogue.create_snapshot(snap_id="example", name="Example", directory_paths=[])
    target = root / "file.txt"
    target.write_text("old")
    action = ReplaceText(str(target), LiteralReplacement("old", "new"))
    script = Script("a", "Replace", action, Trigger.SNAPSHOT_EDITED)
    store = ScriptStore(root / "Scripts")
    store.save(ScriptConfiguration(scripts=(script,)), expected=store.load())
    observed = []

    def record(run):
        with ThreadPoolExecutor(max_workers=1) as pool:
            result = pool.submit(catalogue.get_by_id, snapshot.id).result(timeout=3)
        observed.append((run.success, result.id))

    monkeypatch.setattr(store, "record", record)
    ScriptService(store).perform(
        catalogue,
        ScriptEvent(Trigger.SNAPSHOT_EDITED, catalogue.path_catalogue, snapshot.id),
        lambda: None,
    )
    assert observed == [(True, snapshot.id)]
    assert target.read_text() == "new"


@pytest.mark.parametrize("flush_fails", [False, True])
def test_replacement_restores_directory_created_during_publication(
    tmp_path, monkeypatch, flush_fails
):
    import os

    from pylizlib.core.os.filesystem import text_replacement

    target = tmp_path.resolve() / "settings.txt"
    target.write_text("old")
    original_exchange = text_replacement.exchange_file

    def replace_with_directory(path, pending, previous):
        monkeypatch.setattr(text_replacement, "exchange_file", original_exchange)
        path.rename(path.with_suffix(".old"))
        path.mkdir()
        (path / "local.txt").write_text("local data")
        original_exchange(path, pending, previous)
        if flush_fails:

            def failed_sync(_path):
                raise OSError("directory flush failed")

            monkeypatch.setattr(text_replacement, "sync_directory", failed_sync)

    if os.name == "nt":
        pytest.skip("This test exercises POSIX exchange of different entry types.")
    monkeypatch.setattr(text_replacement, "exchange_file", replace_with_directory)
    error = (
        (OSError, "directory flush failed")
        if flush_fails
        else (ValueError, "The target file changed")
    )
    with pytest.raises(error[0], match=error[1]):
        replace_text(ReplaceText(str(target), LiteralReplacement("old", "new")), None)
    assert (target / "local.txt").read_text() == "local data"
    assert not list(target.parent.glob(".snappy-replacement-*"))


def test_replacement_rejects_output_over_the_limit(tmp_path, monkeypatch):
    from snappy.model.script_management import actions, replacement_rules

    monkeypatch.setattr(replacement_rules, "MAX_REPLACEMENT_SIZE", 32)
    monkeypatch.setattr(actions, "MAX_REPLACEMENT_SIZE", 32)
    target = tmp_path.resolve() / "settings.txt"
    target.write_text("x" * 16)
    action = ReplaceText(str(target), RegexReplacement("x", "abc", first_only=False))
    with pytest.raises(ValueError, match="limited"):
        replace_text(action, None)
    assert target.read_text() == "x" * 16


def test_trigger_uses_configuration_saved_while_waiting_for_catalogue(tmp_path, monkeypatch):
    from contextlib import contextmanager

    from snappy.model.script_management import service

    root = tmp_path.resolve()
    catalogue = SnapshotCatalogue(root / "catalogue")
    target = root / "file.txt"
    target.write_text("old")
    store = ScriptStore(root / "Scripts")
    action = ReplaceText(str(target), LiteralReplacement("old", "new"))
    config = ScriptConfiguration(scripts=(Script("a", "Replace", action, Trigger.SNAPSHOT_EDITED),))
    store.save(config, expected=store.load())
    original_access = service.catalogue_access

    @contextmanager
    def wait_for_access(path, **kwargs):
        store.save(ScriptConfiguration(), expected=config)
        with original_access(path, **kwargs):
            yield

    monkeypatch.setattr(service, "catalogue_access", wait_for_access)
    worker = ScriptService(store)
    event = ScriptEvent(Trigger.SNAPSHOT_EDITED, catalogue.path_catalogue, "example")
    assert worker.perform(catalogue, event, lambda: "finished") == "finished"
    assert target.read_text() == "old"


@pytest.mark.parametrize("operation", ["restore", "install"])
def test_unbacked_replacement_preserves_script_recovery(operation):
    from tempfile import TemporaryDirectory

    from pylizlib.core.os.snap import BackupType

    from snappy.model.catalogue_commands import create_manual_backup

    # macOS treats its default temporary tree under /var as a critical destination.
    project = Path(__file__).resolve().parents[2]
    with TemporaryDirectory(prefix=".scripts-test-", dir=project) as tmp:
        root = Path(tmp)
        local = root / "files"
        local.mkdir()
        target = local / "file.txt"
        target.write_text("captured")
        settings = SnapshotSettings(
            backup_path=root / "backups",
            local_source_excluded_directory_prefixes=(".snappy-replacement-",),
        )
        catalogue = SnapshotCatalogue(root / "catalogue", settings)
        snapshot = catalogue.create_snapshot(
            snap_id="example", name="Example", directory_paths=[local]
        )
        if operation == "restore":
            archive = create_manual_backup(
                catalogue,
                snapshot,
                BackupType.ASSOCIATED_DIRECTORIES,
                expected_backup_path=settings.backup_path,
            )
        recovery = local / ".snappy-replacement-test"
        recovery.mkdir()
        previous = recovery / target.name
        previous.write_text("only previous copy")
        target.write_text("current")

        with pytest.raises((OSError, ValueError), match="recovery directory"):
            if operation == "restore":
                catalogue.restore_backup_from_plan(catalogue.get_restore_plan(archive))
            else:
                catalogue.install(snapshot)
        assert previous.read_text() == "only previous copy"
        assert target.read_text() == "current"


def test_replacement_plan_rejects_a_different_file_at_same_path(tmp_path):
    from snappy.model.script_management.actions import plan_replacement

    root = tmp_path.resolve()
    target = root / "settings.txt"
    target.write_text("old original")
    action = ReplaceText(str(target), LiteralReplacement("old", "new"))
    plan = plan_replacement(action, SnapshotCatalogue(root / "catalogue"))
    other = root / "other.txt"
    other.write_text("old replacement")
    other.replace(target)
    with pytest.raises(ValueError, match="The target file changed"):
        replace_text(action, None, confirmed_targets=plan)
    assert target.read_text() == "old replacement"


def test_replacement_preserves_group_on_posix(tmp_path):
    import os

    if os.name != "posix":
        pytest.skip("This test exercises POSIX ownership.")
    target = tmp_path.resolve() / "settings.txt"
    target.write_text("old")
    original_group = target.stat().st_gid
    alternate = next((group for group in os.getgroups() if group != original_group), None)
    if alternate is None:
        pytest.skip("The test account has no supplementary group.")
    os.chown(target, -1, alternate)
    target.chmod(0o640)
    replace_text(ReplaceText(str(target), LiteralReplacement("old", "new")), None)
    assert target.stat().st_gid == alternate
    assert target.stat().st_mode & 0o777 == 0o640


@pytest.mark.parametrize("operation", ["merge", "verified_removal"])
def test_removal_and_merge_preserve_local_recovery_data(operation):
    import os
    from tempfile import TemporaryDirectory
    from zipfile import ZipFile

    from pylizlib.core.os.snap.operation import SnapshotOperationPhase, run_snapshot_operation

    if operation == "verified_removal" and os.name != "posix":
        pytest.skip("This test keeps a POSIX editor handle open through the directory rename.")
    project = Path(__file__).resolve().parents[2]
    with TemporaryDirectory(prefix=".scripts-test-", dir=project) as tmp:
        root = Path(tmp)
        local = root / "files"
        recovery = local / ".snappy-replacement-example"
        recovery.mkdir(parents=True)
        target = recovery / "settings.txt"
        target.write_text("captured")
        settings = SnapshotSettings(backup_path=root / "backups")
        catalogue = SnapshotCatalogue(root / "catalogue", settings)
        snapshot = catalogue.create_snapshot(
            snap_id="example", name="Example", directory_paths=[local]
        )
        settings.local_source_excluded_directory_prefixes = (".snappy-replacement-",)
        target.write_text("current")
        if operation == "merge":
            with pytest.raises(ValueError, match="recovery directory"):
                catalogue.install(snapshot, clear_destination=False)
            assert target.read_text() == "current"
            return

        with target.open("r+") as editor:

            def save_after_verification(update):
                if update.phase == SnapshotOperationPhase.FINALIZING:
                    editor.seek(0)
                    editor.write("late write")
                    editor.truncate()
                    editor.flush()

            archive = run_snapshot_operation(
                lambda: catalogue.remove_associated_paths(
                    snapshot.id, expected_paths=[local], verify_backup=True
                ),
                on_update=save_after_verification,
            )
        assert not local.exists()
        (retained,) = root.glob(".pyliz-removal-recovery-*")
        assert (retained / recovery.name / target.name).read_text() == "late write"
        with ZipFile(archive) as backup:
            member = next(name for name in backup.namelist() if name.endswith("/settings.txt"))
            assert backup.read(member) == b"current"


def test_script_bundle_round_trip_validates_dependencies(tmp_path, monkeypatch):
    import sys

    from snappy.model.script_management import bundle

    executable = str(Path(sys.executable).absolute())
    monkeypatch.setattr(
        bundle, "shell_profiles", lambda: [ShellProfile("Shell", executable, Shell.POSIX)]
    )
    command = Command("one", "Command", Shell.POSIX, executable, "echo hello", ("KEY",))
    variable = Variable("KEY", "value")
    script = Script("source", "Example", RunCommands(("one",)))
    config = ScriptConfiguration((variable, Variable("UNUSED", "other")), (command,), (script,))
    path = tmp_path / "example.snappyscript"
    bundle.export_script(path, config, script)
    assert path.read_bytes().startswith(b"SNAPPY\0")
    catalogue = SnapshotCatalogue(tmp_path / "catalogue")
    imported = bundle.import_script(path, ScriptConfiguration(), catalogue)
    assert imported.variables == (variable,)
    assert imported.commands == (command,)
    assert imported.scripts[0].action == script.action
    assert imported.scripts[0].id != script.id
    with pytest.raises(ValueError, match="different value"):
        bundle.import_script(path, ScriptConfiguration((Variable("KEY", "different"),)), catalogue)
    path.write_bytes(path.read_bytes()[:-2])
    with pytest.raises(ValueError, match="invalid or incomplete"):
        bundle.import_script(path, ScriptConfiguration(), catalogue)


def test_execution_history_filters_and_opens_original_row(qtbot, monkeypatch):
    from PySide6.QtWidgets import QWidget
    from qfluentwidgets import ComboBox

    from snappy.view import script_execution as page
    from snappy.view.common.table import SnappyTableWidget

    parent = QWidget()
    qtbot.addWidget(parent)
    opened = []

    def inspect(dialog):
        selector = dialog.findChild(ComboBox)
        table = dialog.findChild(SnappyTableWidget)
        assert table.rowCount() == 3
        selector.setCurrentIndex(2)
        assert table.rowCount() == 1
        assert table.item(0, 0).text() == "second script"
        table.cellDoubleClicked.emit(0, 0)

    monkeypatch.setattr(page.ExecutionHistoryDialog, "exec", inspect)
    page.ExecutionHistoryDialog(
        parent,
        "History",
        ["Script"],
        [["first run"], ["second script"], ["older run"]],
        groups=[("id-a", "First"), ("id-b", "Second"), ("id-a", "First")],
        open_row=lambda index, _: opened.append(index),
    ).exec()
    assert opened == [1]


@pytest.mark.parametrize("stop_source", ["card", "quit"])
def test_cli_card_stops_an_active_execution(qtbot, monkeypatch, tmp_path, stop_source):
    from threading import get_ident
    from time import monotonic
    from types import SimpleNamespace

    from PySide6.QtCore import QObject, Qt, QTimer, Signal
    from PySide6.QtWidgets import QWidget

    from snappy.controller import scripts

    executable = which("sh")
    if executable is None:
        pytest.skip("POSIX shell is unavailable")
    root = tmp_path.resolve()
    catalogue = SnapshotCatalogue(root / "catalogue")
    store = ScriptStore(root / "Scripts")
    first = Command("one", "First", Shell.POSIX, executable, "printf ready; sleep 20")
    second = Command("two", "Second", Shell.POSIX, executable, "printf unexpected > next.txt")
    script = Script("cli", "Live script", RunCommands((first.id, second.id), str(root)))
    config = ScriptConfiguration(commands=(first, second), scripts=(script,))
    store.save(config, expected=store.load())

    class Dashboard(QObject):
        signal_on_updated_data_available = Signal()
        signal_on_catalogue_invalidated = Signal()
        snap_catalogue = catalogue
        operation_active = False

        def get_cached_data(self):
            return None

    monkeypatch.setattr(scripts, "PATH_SCRIPTS", store.path)
    monkeypatch.setattr(scripts, "confirm_operation", lambda *_: True)
    monkeypatch.setattr(scripts, "notify", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(scripts, "app_settings", SimpleNamespace(get=lambda _: False))

    parent = QWidget()
    qtbot.addWidget(parent)
    controller = scripts.ScriptsController(Dashboard(), parent)
    cli_threads = []
    run_command = controller.service.shell.run

    def track_thread(*args, **kwargs):
        cli_threads.append(get_ident())
        return run_command(*args, **kwargs)

    monkeypatch.setattr(controller.service.shell, "run", track_thread)
    qtbot.addWidget(controller.view)
    controller.view.resize(850, 500)
    controller.view.show()
    card = controller.view.cards[script.id]
    card.expand_button.setChecked(True)
    qtbot.mouseClick(card.run_button, Qt.MouseButton.LeftButton)
    assert not card.expand_button.isChecked() and card.run_button.isHidden()
    assert card.stop_button.isVisible()
    assert not hasattr(card, "monitor_button")
    assert not store.history()
    qtbot.waitUntil(lambda: bool(cli_threads))
    assert cli_threads[0] != get_ident()

    # The first command is silent after its initial output and still running.
    ticks = []
    heartbeat = QTimer(parent)
    heartbeat.setInterval(20)
    heartbeat.timeout.connect(lambda: ticks.append(monotonic()))
    heartbeat.start()
    qtbot.waitUntil(lambda: len(ticks) >= 8, timeout=1000)
    heartbeat.stop()
    assert ticks[-1] - ticks[0] < 0.6
    assert controller.cli_running

    with qtbot.waitSignal(controller.cli_finished, timeout=6000):
        if stop_source == "quit":
            controller._stop_cli_on_quit()
            assert controller._cli_runner.thread_pool.activeThreadCount() == 0
        else:
            card.stop_button.click()
        assert controller._active_run.stop_requested.is_set()
    result = store.history()[0]
    assert result.cancelled
    assert [entry[2] for entry in result.command_runs] == ["cancelled", "cancelled"]
    assert store.history_summaries()[0][1].cancelled
    assert not (root / "next.txt").exists()
    qtbot.waitUntil(lambda: controller.view.cards[script.id].run_button.isVisible())
    card = controller.view.cards[script.id]
    assert card.stop_button.isHidden()


def test_script_appearance_distinguishes_action_modes_and_triggers():
    from qfluentwidgets import FluentIcon

    from snappy.application.palette import AppColor
    from snappy.view.util.scripts_appearance import ScriptAppearanceResolver

    actions = [
        ReplaceText("settings", rule, location=location)
        for rule in (
            LiteralReplacement("a", "b"),
            RegexReplacement("a", "b"),
            RegexReplacement("a", "b", first_only=False),
            IniReplacement("section", "key", "value"),
            JsonReplacement("key", "1"),
        )
        for location in ReplaceLocation
    ]
    actions.extend(
        CreateBackup(snapshot_id, local) for snapshot_id in ("", "id") for local in (False, True)
    )
    appearances = [
        ScriptAppearanceResolver.resolve(action, trigger)
        for action in actions
        for trigger in (None, *Trigger)
    ]
    shell = ScriptAppearanceResolver.resolve(RunCommands(("shell",)))
    assert shell.icon is FluentIcon.COMMAND_PROMPT
    assert shell.color is AppColor.SCRIPT_PURPLE
    assert shell not in appearances
    assert len(set(appearances)) == len(appearances)


def test_script_log_retention_keeps_recent_runs_and_expired_summaries(tmp_path, qtbot):
    from datetime import datetime, timedelta, timezone

    from pylizlib.core.log.run_logs import RunLogStore

    from snappy.domain.scripts import RunRecord
    from snappy.view.script_execution import ScriptRunDetails

    store = ScriptStore(tmp_path)
    root = tmp_path / "Logs"
    log_store = RunLogStore(root)
    now = datetime.now(timezone.utc)
    for name, age in (("Expired", 31), ("Recent", 29)):
        with log_store.capture() as logs, logs.open_command(0) as write:
            write("stdout", b"console output")
            log_id = logs.identifier
        store.record(
            RunRecord(
                (now - timedelta(days=age)).isoformat(),
                name,
                None,
                1,
                True,
                output="console output",
                log_id=log_id,
            )
        )
    with log_store.capture() as active:
        store.expire_logs(0)
        recent, expired = store.history()
        assert (root / expired.log_id / "stdout.log").is_file()
        store.expire_logs(30)
        assert not (root / expired.log_id).exists()
        assert (root / active.identifier).is_dir()

    assert (root / recent.log_id / "stdout.log").is_file()
    assert store.history() == [recent, replace(expired, output="")]
    parent = QWidget()
    qtbot.addWidget(parent)
    window = ScriptRunDetails(expired.script_name, parent, logs_root=root)
    window.show_result(store.history()[1])
    assert not window.export.isEnabled()
    assert "no longer available" in window.console.placeholderText()


def test_script_notification_setting_only_hides_automatic_success(monkeypatch):
    from types import SimpleNamespace

    from qfluentwidgets import InfoBarIcon

    from snappy.controller import scripts
    from snappy.domain.scripts import RunRecord

    controller = SimpleNamespace(config=ScriptConfiguration(), _active_run=None, parent_window=None)
    icons = []
    monkeypatch.setattr(scripts.app_settings, "get", lambda _: False)
    monkeypatch.setattr(scripts, "notify", lambda _, icon, *args, **kwargs: icons.append(icon))
    automatic = RunRecord("2026-01-01T12:00:00+00:00", "Auto", Trigger.SNAPSHOT_INSTALLED, 1, True)

    for run in (automatic, replace(automatic, success=False), replace(automatic, trigger=None)):
        scripts.ScriptsController._notify_result(controller, run)
    assert icons == [InfoBarIcon.ERROR, InfoBarIcon.SUCCESS]


def test_command_editor_persists_interactive_and_profile_options(qtbot, tmp_path):
    from snappy.view.scripts_commands import CommandEditor

    executable = which("bash")
    if executable is None:
        pytest.skip("Bash is unavailable.")
    command = Command(
        "bash",
        "Bash",
        Shell.POSIX,
        executable,
        "echo hello",
        interactive=True,
        load_profile=True,
    )
    store = ScriptStore(tmp_path)
    config = ScriptConfiguration(commands=(command,))
    store.save(config, expected=store.load())
    assert store.load().commands == (command,)
    from PySide6.QtWidgets import QWidget

    parent = QWidget()
    qtbot.addWidget(parent)
    editor = CommandEditor(parent, (), command)
    assert editor.execution_mode.currentData() is True
    assert editor.load_profile.isChecked()
    assert editor.get_command() == command


def test_script_terminal_renders_output_and_forwards_input(qtbot):
    from pylizlib.qt.terminal import TerminalSession
    from PySide6.QtCore import Qt

    from snappy.view.script_terminal import ScriptTerminal

    session = TerminalSession()
    window = ScriptTerminal(session, None)
    qtbot.addWidget(window)
    window.show()
    session.output.put_nowait(b"Password: ")
    qtbot.waitUntil(lambda: "Password:" in window.console.toPlainText())
    qtbot.keyClicks(window.console, "secret")
    qtbot.keyClick(window.console, Qt.Key.Key_Return)
    assert "".join(session.input.get_nowait() for _ in range(7)) == "secret\r"
    assert "secret" not in window.console.toPlainText()
    session.finished.set()
    qtbot.waitUntil(lambda: not window.timer.isActive())


def test_mixed_script_waits_for_terminal_and_persists_final_history(qtbot, tmp_path):
    executable = which("sh")
    if executable is None:
        pytest.skip("POSIX shell is unavailable.")
    root = tmp_path.resolve()
    store = ScriptStore(root / "Scripts")
    prompt = Command(
        "prompt",
        "Prompt",
        Shell.POSIX,
        executable,
        'test -t 0 && read -r value && printf "%s" "$value" > answer.txt',
        interactive=True,
    )
    verify = Command(
        "verify",
        "Verify",
        Shell.POSIX,
        executable,
        'test "$(cat answer.txt)" = expected && printf "verified"',
    )
    script = Script("mixed", "Mixed", RunCommands((prompt.id, verify.id), str(root)))
    config = ScriptConfiguration(commands=(prompt, verify), scripts=(script,))
    service = ScriptService(store)
    sessions = []

    def respond(session):
        assert not store.history()
        sessions.append(session)
        session.send("expected\r")

    service.terminal_requested.connect(respond)
    run = service.run(SnapshotCatalogue(root / "catalogue"), config, script)
    assert run.success and "verified" in run.output
    assert len(sessions) == 1 and sessions[0].finished.is_set()
    assert [entry[2] for entry in run.command_runs] == ["completed", "completed"]
    assert store.history() == [run]
