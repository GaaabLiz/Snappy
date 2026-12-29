import os
import shutil
from datetime import UTC, datetime
from threading import Thread

import pytest
from pylizlib.core.os.shells import Shell, ShellProfile

from snappy.controller.scripts.controller import ScriptController
from snappy.core.scripts import domain as d
from snappy.core.scripts.definitions.store import DefinitionChange
from snappy.core.snap import SnapshotCatalogue
from snappy.model.scripts.events import CatalogueEventRequest


@pytest.fixture(autouse=True)
def fail_on_unexpected_runtime_dialog(monkeypatch):
    from snappy.controller.scripts.workspace import ScriptWorkspaceController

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


def test_fresh_profile_runs_event_once_and_updates_workspace(qtbot, tmp_path):
    shell, command_text = _echo_shell()
    root = tmp_path
    profile = root / "profile"
    profile.mkdir()
    catalogue = SnapshotCatalogue(root / "catalogue")
    runtime = ScriptController(profile, catalogue, shells=(shell,))
    assert runtime.model.service.current_catalogue is catalogue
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
    runtime.model.store.save_many(tuple(DefinitionChange(item, None) for item in (command, script)))
    runtime.workspace.refresh()
    qtbot.waitUntil(lambda: len(runtime.workspace.view.cards) == 1, timeout=5000)
    errors, results = [], []
    runtime.model.delivery.failed.connect(lambda *args: errors.append(args))
    runtime.model.service.finished.connect(lambda run_id, result: results.append(result))
    request = CatalogueEventRequest(d.EventType.SNAPSHOT_CREATED, catalogue.path_catalogue, "snap")

    def execute():
        try:
            runtime.model.bridge.perform(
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
    assert len(runtime.model.history.entries()) == 1
    runtime.model.delivery.pool.waitForDone(5000)
    runtime.workspace.pool.waitForDone(5000)
    runtime.model.service.pool.pool.waitForDone(5000)
    replacement_catalogue = SnapshotCatalogue(root / "replacement-catalogue")
    runtime.model.update_environment(replacement_catalogue, shells=(), snapshots=())
    assert runtime.model.service.current_catalogue is replacement_catalogue


def test_event_delivery_waits_for_startup_recovery(qtbot, tmp_path):
    from snappy.model.scripts.delivery import EventDelivery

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
    from snappy.model.scripts.delivery import EventDelivery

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

    from snappy.core.scripts.definitions.store import DefinitionStore
    from snappy.core.scripts.history.store import ExecutionHistory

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
    runtime = ScriptController(profile, catalogue)
    qtbot.addWidget(runtime.workspace.view)
    qtbot.waitUntil(lambda: runtime.workspace.view.isEnabled(), timeout=5000)
    assert runtime.model.history.entries()[0].status == "interrupted"
    assert '"running"' in runtime.model.history.entries()[0].results
    assert not runtime.model.service.active_ids()
    runtime.workspace.pool.waitForDone(5000)
    runtime.model.delivery.pool.waitForDone(5000)
    runtime.model.service.pool.pool.waitForDone(5000)


def test_local_mixed_script_editor_play_and_event(qtbot, monkeypatch, tmp_path):
    from snappy.core.scripts.definitions.draft import DefinitionDraft
    from snappy.core.scripts.editing.session import ScriptEditingSession
    from snappy.view.scripts.editor import dialog as script_editor
    from snappy.view.scripts.editor.dialog import ScriptEditor

    monkeypatch.setattr(script_editor, "choose_three", lambda *args: 2)
    monkeypatch.setattr(script_editor, "show_message", lambda *args: pytest.fail(str(args[-1])))
    shell, command_text = _echo_shell()
    root = tmp_path
    profile = root / "profile"
    profile.mkdir()
    catalogue = SnapshotCatalogue(root / "catalogue")
    runtime = ScriptController(profile, catalogue, shells=(shell,))
    qtbot.addWidget(runtime.workspace.view)
    qtbot.waitUntil(runtime.workspace.view.isEnabled, timeout=5000)
    now = datetime.now(UTC)
    command = d.Command(
        "cmd", "Echo", "Ada", now, now, command_text, shell.family.value, shell.executable
    )
    runtime.model.store.save_many((DefinitionChange(command, None),))
    script = d.Script("job", "", "Ada", now, now, (), automatic_enabled=True)
    session = ScriptEditingSession(DefinitionDraft(runtime.model.store), script)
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
            len(runtime.model.history.entries()) == 1
            and runtime.model.history.entries()[0].status == "succeeded"
        ),
        timeout=8000,
    )
    request = CatalogueEventRequest(d.EventType.SNAPSHOT_CREATED, catalogue.path_catalogue, "snap")
    failures = []

    def source():
        try:
            runtime.model.bridge.perform(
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
            len(runtime.model.history.entries()) == 2
            and all(item.status == "succeeded" for item in runtime.model.history.entries())
        ),
        timeout=8000,
    )
    worker.join(5)
    assert not failures
    assert {item.trigger_id for item in runtime.model.history.entries()} == {"play", "auto"}
    runtime.workspace.pool.waitForDone(5000)
    runtime.model.delivery.pool.waitForDone(5000)
    runtime.model.service.pool.pool.waitForDone(5000)


@pytest.mark.parametrize("initial_failure", [False, True])
def test_runtime_delivers_events_after_partial_or_retried_recovery(
    qtbot,
    tmp_path,
    monkeypatch,
    initial_failure,
):
    from snappy.controller.scripts.workspace import ScriptWorkspaceController
    from snappy.core.scripts.definitions.store import DefinitionStore
    from snappy.core.scripts.history.store import ExecutionHistory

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
    runtime = ScriptController(profile, catalogue)
    qtbot.addWidget(runtime.workspace.view)
    qtbot.waitUntil(lambda: bool(errors), timeout=5000)
    context = d.EventContext(d.EventType.SNAPSHOT_CREATED, "cat", d.SnapshotContext("snap", "Name"))
    if initial_failure:
        assert not runtime.workspace.view.isEnabled()
        with pytest.raises(ValueError, match="Temporary recovery failure"):
            runtime.model.delivery.publish(context)
        runtime.model.start_maintenance()
    qtbot.waitUntil(runtime.workspace.view.isEnabled, timeout=5000)

    accepted = []
    runtime.model.delivery.accepted.connect(lambda *args: accepted.append(args))
    runtime.model.delivery.publish(context)
    qtbot.waitUntil(lambda: bool(accepted) and not runtime.model.service.active_ids(), timeout=5000)
    assert len(accepted) == 1
    assert runtime.model.delivery.pending_count() == 0
    if not initial_failure:
        entries = {entry.id: entry for entry in history.entries()}
        assert entries[interrupted_id].status == "running"
    assert runtime.workspace.pool.waitForDone(5000)
    assert runtime.model.delivery.pool.waitForDone(5000)
    assert runtime.model.service.pool.pool.waitForDone(5000)


def test_runtime_reports_history_write_failure_instead_of_success_notification(
    qtbot,
    tmp_path,
    monkeypatch,
):
    from PySide6.QtWidgets import QWidget
    from qfluentwidgets import InfoBarIcon

    from snappy.application.i18n import tr
    from snappy.core.scripts.history.store import HistoryLease
    from snappy.view.scripts import notifications as runtime_module

    profile = tmp_path / "profile"
    profile.mkdir()
    catalogue = SnapshotCatalogue(tmp_path / "catalogue")
    parent = QWidget()
    qtbot.addWidget(parent)
    notices = []
    monkeypatch.setattr(runtime_module, "notify", lambda *args, **kw: notices.append((args, kw)))
    runtime = ScriptController(profile, catalogue, parent=parent)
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
    runtime.model.store.save(script, expected_revision=None)

    def fail_history(self, execution):
        raise OSError("history is temporarily unwritable")

    monkeypatch.setattr(HistoryLease, "finish", fail_history)
    outcomes = []
    runtime.model.service.finished.connect(lambda _, execution: outcomes.append(execution))
    runtime.workspace.play(script.id)

    qtbot.waitUntil(lambda: bool(outcomes), timeout=5000)
    assert outcomes[0].status is d.ExecutionStatus.SUCCEEDED
    assert runtime.model.history.entries()[0].status == "running"
    assert len(notices) == 1
    (_, icon, title, body), options = notices[0]
    assert icon is InfoBarIcon.WARNING
    assert title == tr("Execution history could not be saved")
    assert tr("Script completed") in body
    assert "OSError" in body
    assert options["duration"] == -1
    assert not runtime._history_errors
    assert runtime.workspace.pool.waitForDone(5000)
    assert runtime.model.service.pool.pool.waitForDone(5000)
