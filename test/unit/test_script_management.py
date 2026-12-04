"""Verify local scripts, post-operation dispatch, and the Fluent wizard."""

from dataclasses import replace
from pathlib import Path
from shutil import which
from tempfile import TemporaryDirectory

import pytest
from pylizlib.core.os.snap import SnapshotCatalogue, SnapshotSettings
from PySide6.QtWidgets import QWidget

from snappy.application import i18n
from snappy.model.script_management.actions import CommandError, ShellRunner, replace_text
from snappy.model.script_management.domain import (
    Command,
    CreateBackup,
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
    action = ReplaceText(str(target), "mode=old\n", "mode=new\n")
    replace_text(action, None)
    assert target.read_bytes() == b"\xef\xbb\xbfmode=new\r\npath=old\r\n"
    with pytest.raises(ValueError, match="outside"):
        replace_text(replace(action, find="new"), None, protected=(root,))
    target.write_bytes(b"aaa")
    with pytest.raises(ValueError, match="exactly once"):
        replace_text(replace(action, find="aa"), None)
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
            ReplaceText("config.ini", "old", "new", folder_b),
            Trigger.SNAPSHOT_INSTALLED,
            catalogue_path=str(catalogue.path_catalogue),
            snapshot_id=snapshot.id,
        )
        bad = replace(
            script,
            id="bad",
            name="Missing file",
            action=ReplaceText("missing", "old", "new", folder_b),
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


def test_fluent_wizard_and_page(qtbot, tmp_path):
    parent = QWidget()
    parent.resize(900, 750)
    qtbot.addWidget(parent)
    parent.show()
    script = Script("backup", "Archive", CreateBackup("snapshot"))
    page = ScriptsPage()
    qtbot.addWidget(page)
    page.update_scripts([script])
    assert page.table.item(0, 0).text() == "Archive"

    command = Command("one", "Print", Shell.POSIX, str(tmp_path / "sh"), "echo hi")
    wizard = ScriptWizard(ScriptConfiguration(commands=(command,)), tmp_path, [], parent)
    wizard.show()
    wizard.name.setText("Manual script")
    wizard.kind.setCurrentIndex(1)
    assert not wizard.mode.items[1].isEnabled
    wizard.yesButton.click()
    wizard.yesButton.click()
    wizard.sequence._add()
    wizard.yesButton.click()
    assert wizard.stack.currentIndex() == 3
    wizard.yesButton.click()
    assert wizard.result_config is not None
    assert wizard.result_config.scripts[0].action == RunCommands(("one",))
