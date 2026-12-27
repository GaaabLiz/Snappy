import os
import shutil
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

import pytest
from pylizlib.core.os.shells import Shell, ShellProfile
from pylizlib.core.os.snap import SnapshotCatalogue

from snappy.domain import script_definitions as d
from snappy.model.script_management.definition_store import DefinitionChange
from snappy.model.script_management.event_bridge import CatalogueEventRequest
from snappy.model.script_management.runtime import ScriptRuntime


@pytest.fixture(autouse=True)
def fail_on_unexpected_runtime_dialog(monkeypatch):
    from snappy.controller.script_workspace import ScriptWorkspaceController

    def unexpected_error(_controller, error):
        pytest.fail(f"Unexpected script workspace error: {error}")

    monkeypatch.setattr(ScriptWorkspaceController, "_error", unexpected_error)


def _echo_shell():
    if os.name == "nt":
        executable, family, text = shutil.which("cmd.exe"), Shell.CMD, "echo hello"
    else:
        executable, family, text = shutil.which("sh"), Shell.POSIX, "printf hello"
    if not executable:
        pytest.skip(f"{family.value} is unavailable")
    return ShellProfile("Test", executable, family), text


def test_fresh_profile_runs_event_once_and_updates_workspace(qtbot):
    shell, command_text = _echo_shell()
    project = Path(__file__).resolve().parents[2]
    with TemporaryDirectory(prefix=".script-runtime-test-", dir=project) as temp:
        root = Path(temp)
        profile = root / "profile"
        profile.mkdir()
        catalogue = SnapshotCatalogue(root / "catalogue")
        runtime = ScriptRuntime(profile, catalogue, shells=(shell,))
        assert runtime.service.current_catalogue is catalogue
        qtbot.addWidget(runtime.workspace.view)
        qtbot.waitUntil(runtime.workspace.view.isEnabled, timeout=5000)
        now = datetime.now(UTC)
        command = d.Command(
            "cmd", "Echo", "Ada", now, now, command_text, shell.family.value, shell.executable
        )
        trigger = d.AutomaticTrigger("auto", "Auto", event=d.EventType.SNAPSHOT_CREATED)
        script = d.Script(
            "job",
            "Job",
            "Ada",
            now,
            now,
            (trigger, d.RunCommand("node", "Echo", command_id="cmd")),
            automatic_enabled=True,
        )
        runtime.store.save_many(tuple(DefinitionChange(item, None) for item in (command, script)))
        runtime.workspace.refresh()
        qtbot.waitUntil(lambda: len(runtime.workspace.view.cards) == 1, timeout=5000)
        errors, results = [], []
        runtime.delivery.failed.connect(lambda *args: errors.append(args))
        runtime.service.finished.connect(lambda run_id, result: results.append(result))
        request = CatalogueEventRequest(
            d.EventType.SNAPSHOT_CREATED, catalogue.path_catalogue, "snap"
        )

        def execute():
            try:
                runtime.bridge.perform(
                    catalogue,
                    request,
                    lambda: catalogue.create_snapshot(
                        snap_id="snap", name="Original", directory_paths=[]
                    ),
                )
            except Exception as error:
                errors.append(error)

        worker = Thread(target=execute)
        worker.start()
        qtbot.waitUntil(lambda: bool(results) or bool(errors), timeout=8000)
        worker.join(5)
        assert not errors
        assert len(results) == 1 and results[0].status == d.ExecutionStatus.SUCCEEDED
        assert results[0].results[0].output.strip() == "hello"
        assert len(runtime.history.entries()) == 1
        runtime.delivery.pool.waitForDone(5000)
        runtime.workspace.pool.waitForDone(5000)
        runtime.service.pool.pool.waitForDone(5000)
        replacement_catalogue = SnapshotCatalogue(root / "replacement-catalogue")
        runtime.update_environment(replacement_catalogue, shells=(), snapshots=())
        assert runtime.service.current_catalogue is replacement_catalogue


def test_event_delivery_waits_for_startup_recovery(qtbot, tmp_path):
    from snappy.model.script_management.event_delivery import EventDelivery

    class Store:
        def snapshot(self):
            raise ValueError("selection occurred")

    class Service:
        pass

    delivery = EventDelivery(Store(), Service())
    delivery.pause()
    errors = []
    delivery.failed.connect(lambda *args: errors.append(args))
    context = d.EventContext(d.EventType.SNAPSHOT_CREATED, "cat", d.SnapshotContext("id", "Name"))
    delivery.publish(context)
    qtbot.waitUntil(lambda: delivery.pending_count() == 1, timeout=5000)
    qtbot.wait(20)
    assert not errors
    delivery.resume()
    qtbot.waitUntil(lambda: bool(errors), timeout=5000)
    assert delivery.pending_count() == 0
    delivery.pool.waitForDone(5000)


def test_failed_startup_rejects_queued_and_future_events(qtbot):
    from snappy.model.script_management.event_delivery import EventDelivery

    delivery = EventDelivery(object(), object())
    delivery.pause()
    errors = []
    delivery.failed.connect(lambda *args: errors.append(args))
    context = d.EventContext(d.EventType.SNAPSHOT_CREATED, "cat", d.SnapshotContext("id", "Name"))
    delivery.publish(context)
    qtbot.waitUntil(lambda: delivery.pending_count() == 1, timeout=5000)
    qtbot.wait(20)
    delivery.disable("Recovery required")
    assert delivery.pending_count() == 0
    assert errors
    with pytest.raises(ValueError, match="Recovery"):
        delivery.publish(context)


def test_fresh_runtime_recovers_unfinished_run_without_replaying(qtbot, tmp_path):
    from uuid import uuid4

    from snappy.model.script_management.definition_store import DefinitionStore
    from snappy.model.script_management.execution_history import ExecutionHistory

    profile = tmp_path / "profile"
    profile.mkdir()
    store = DefinitionStore(profile)
    history = ExecutionHistory(store.history_path)
    now = datetime.now(UTC)
    script = d.Script(
        "job",
        "Job",
        "Ada",
        now,
        now,
        (d.ManualTrigger("play", "Play"), d.RunCommand("node", "Command", command_id="cmd")),
    )
    run = d.Execution(
        uuid4().hex,
        script,
        "play",
        now,
        results=(d.ActionResult("node", "Command", d.ActionStatus.RUNNING),),
    )
    history.begin(run).close()
    catalogue = SnapshotCatalogue(tmp_path / "catalogue")
    runtime = ScriptRuntime(profile, catalogue)
    qtbot.addWidget(runtime.workspace.view)
    qtbot.waitUntil(lambda: runtime.workspace.view.isEnabled(), timeout=5000)
    assert runtime.history.entries()[0].status == "interrupted"
    assert '"running"' in runtime.history.entries()[0].results
    assert not runtime.service.active_ids()
    runtime.workspace.pool.waitForDone(5000)
    runtime.delivery.pool.waitForDone(5000)
    runtime.service.pool.pool.waitForDone(5000)


def test_local_mixed_script_editor_play_and_event(qtbot, monkeypatch):
    from snappy.model.script_management.definition_draft import DefinitionDraft
    from snappy.model.script_management.script_editing import ScriptEditingSession
    from snappy.view import script_editor
    from snappy.view.script_editor import ScriptEditor

    monkeypatch.setattr(script_editor, "choose_three", lambda *args: 2)
    monkeypatch.setattr(script_editor, "show_message", lambda *args: pytest.fail(str(args[-1])))
    shell, command_text = _echo_shell()
    project = Path(__file__).resolve().parents[2]
    with TemporaryDirectory(prefix=".script-workflow-test-", dir=project) as temp:
        root = Path(temp)
        profile = root / "profile"
        profile.mkdir()
        catalogue = SnapshotCatalogue(root / "catalogue")
        runtime = ScriptRuntime(profile, catalogue, shells=(shell,))
        qtbot.addWidget(runtime.workspace.view)
        qtbot.waitUntil(runtime.workspace.view.isEnabled, timeout=5000)
        now = datetime.now(UTC)
        command = d.Command(
            "cmd", "Echo", "Ada", now, now, command_text, shell.family.value, shell.executable
        )
        runtime.store.save_many((DefinitionChange(command, None),))
        script = d.Script("job", "", "Ada", now, now, (), automatic_enabled=True)
        session = ScriptEditingSession(DefinitionDraft(runtime.store), script)
        editor = ScriptEditor(runtime.workspace.view, session)
        editor.saved.connect(runtime.workspace.refresh)
        editor.name.setText("Mixed")
        session.put_node(d.ManualTrigger("play", "Play"))
        session.put_node(d.AutomaticTrigger("auto", "Auto", event=d.EventType.SNAPSHOT_CREATED))
        session.put_node(d.RunCommand("node", "Echo", command_id="cmd"))
        editor._refresh()
        assert editor.save()
        assert [node.id for node in session.script.nodes] == ["play", "auto", "node"]
        editor.close()
        qtbot.waitUntil(lambda: len(runtime.workspace.view.cards) == 1, timeout=5000)
        next(iter(runtime.workspace.view.cards.values())).play_button.click()
        qtbot.waitUntil(
            lambda: (
                len(runtime.history.entries()) == 1
                and runtime.history.entries()[0].status == "succeeded"
            ),
            timeout=8000,
        )
        request = CatalogueEventRequest(
            d.EventType.SNAPSHOT_CREATED, catalogue.path_catalogue, "snap"
        )
        failures = []

        def source():
            try:
                runtime.bridge.perform(
                    catalogue,
                    request,
                    lambda: catalogue.create_snapshot(
                        snap_id="snap", name="Original", directory_paths=[]
                    ),
                )
            except Exception as error:
                failures.append(error)

        worker = Thread(target=source)
        worker.start()
        qtbot.waitUntil(
            lambda: (
                len(runtime.history.entries()) == 2
                and all(item.status == "succeeded" for item in runtime.history.entries())
            ),
            timeout=8000,
        )
        worker.join(5)
        assert not failures
        assert {item.trigger_id for item in runtime.history.entries()} == {"play", "auto"}
        runtime.workspace.pool.waitForDone(5000)
        runtime.delivery.pool.waitForDone(5000)
        runtime.service.pool.pool.waitForDone(5000)


@pytest.mark.parametrize("initial_failure", [False, True])
def test_runtime_delivers_events_after_partial_or_retried_recovery(
    qtbot,
    tmp_path,
    monkeypatch,
    initial_failure,
):
    from snappy.controller.script_workspace import ScriptWorkspaceController
    from snappy.model.script_management.definition_store import DefinitionStore
    from snappy.model.script_management.execution_history import ExecutionHistory

    errors = []
    monkeypatch.setattr(
        ScriptWorkspaceController, "_error", lambda self, error: errors.append(error)
    )
    profile = tmp_path / "profile"
    profile.mkdir()
    store = DefinitionStore(profile)
    history = ExecutionHistory(store.history_path)
    now = datetime.now(UTC)
    trigger = d.AutomaticTrigger("auto", "Automatic", event=d.EventType.SNAPSHOT_CREATED)
    script = d.Script(
        "job",
        "Job",
        "Ada",
        now,
        now,
        (trigger, d.ShowAlert("alert", "Alert", message="Done")),
        automatic_enabled=True,
    )
    store.save(script, expected_revision=None)
    interrupted_id = "a" * 32

    if initial_failure:
        recover = ExecutionHistory.recover_interrupted

        def fail_once(self):
            monkeypatch.setattr(ExecutionHistory, "recover_interrupted", recover)
            raise OSError("Temporary recovery failure")

        monkeypatch.setattr(ExecutionHistory, "recover_interrupted", fail_once)
    else:
        history.begin(d.Execution(interrupted_id, script, trigger.id, now)).close()
        history._lock_path(interrupted_id).unlink()

    catalogue = SnapshotCatalogue(tmp_path / "catalogue")
    runtime = ScriptRuntime(profile, catalogue)
    qtbot.addWidget(runtime.workspace.view)
    qtbot.waitUntil(lambda: bool(errors), timeout=5000)
    context = d.EventContext(d.EventType.SNAPSHOT_CREATED, "cat", d.SnapshotContext("snap", "Name"))
    if initial_failure:
        assert not runtime.workspace.view.isEnabled()
        with pytest.raises(ValueError, match="Temporary recovery failure"):
            runtime.delivery.publish(context)
        runtime.start_maintenance()
    qtbot.waitUntil(runtime.workspace.view.isEnabled, timeout=5000)

    accepted = []
    runtime.delivery.accepted.connect(lambda *args: accepted.append(args))
    runtime.delivery.publish(context)
    qtbot.waitUntil(lambda: bool(accepted) and not runtime.service.active_ids(), timeout=5000)
    assert len(accepted) == 1
    assert runtime.delivery.pending_count() == 0
    if not initial_failure:
        entries = {entry.id: entry for entry in history.entries()}
        assert entries[interrupted_id].status == "running"
    assert runtime.workspace.pool.waitForDone(5000)
    assert runtime.delivery.pool.waitForDone(5000)
    assert runtime.service.pool.pool.waitForDone(5000)


def test_runtime_reports_history_write_failure_instead_of_success_notification(
    qtbot,
    tmp_path,
    monkeypatch,
):
    from PySide6.QtWidgets import QWidget
    from qfluentwidgets import InfoBarIcon

    from snappy.application.i18n import tr
    from snappy.model.script_management import runtime as runtime_module
    from snappy.model.script_management.execution_history import HistoryLease

    profile = tmp_path / "profile"
    profile.mkdir()
    catalogue = SnapshotCatalogue(tmp_path / "catalogue")
    parent = QWidget()
    qtbot.addWidget(parent)
    notices = []
    monkeypatch.setattr(runtime_module, "notify", lambda *args, **kw: notices.append((args, kw)))
    runtime = ScriptRuntime(profile, catalogue, parent=parent)
    qtbot.addWidget(runtime.workspace.view)
    qtbot.waitUntil(runtime.workspace.view.isEnabled, timeout=5000)
    now = datetime.now(UTC)
    script = d.Script(
        "job",
        "Job",
        "Ada",
        now,
        now,
        (d.ManualTrigger("play", "Play"), d.ShowAlert("alert", "Alert", message="Done")),
    )
    runtime.store.save(script, expected_revision=None)

    def fail_history(self, execution):
        raise OSError("history is temporarily unwritable")

    monkeypatch.setattr(HistoryLease, "finish", fail_history)
    outcomes = []
    runtime.service.finished.connect(lambda _, execution: outcomes.append(execution))
    runtime.workspace.play(script.id)

    qtbot.waitUntil(lambda: bool(outcomes), timeout=5000)
    assert outcomes[0].status is d.ExecutionStatus.SUCCEEDED
    assert runtime.history.entries()[0].status == "running"
    assert len(notices) == 1
    (_, icon, title, body), options = notices[0]
    assert icon is InfoBarIcon.WARNING
    assert title == tr("Execution history could not be saved")
    assert tr("Script completed") in body
    assert "OSError" in body
    assert options["duration"] == -1
    assert not runtime._history_errors
    assert runtime.workspace.pool.waitForDone(5000)
    assert runtime.service.pool.pool.waitForDone(5000)
