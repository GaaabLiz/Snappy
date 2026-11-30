"""Verify queued operation feedback and waiting cancellation with actual Qt workers."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from pylizlib.core.os.snap import SnapshotOperationPhase
from pylizlib.core.os.snap.storage.coordination import catalogue_access
from PySide6.QtCore import QThread

from snappy.application.app import AppSettings, app_settings
from snappy.model.dashboard import DashboardModel


@pytest.fixture
def dashboard(monkeypatch, tmp_path):
    """Give real Qt workers an isolated catalogue."""
    original_get = app_settings.get

    def get_setting(key):
        if key is AppSettings.catalogue_path:
            return str(tmp_path / "catalogue")
        return original_get(key)

    monkeypatch.setattr(app_settings, "get", get_setting)
    return DashboardModel()


@pytest.mark.parametrize("action", [False, True], ids=["refresh", "one-shot"])
def test_dashboard_receives_wait_feedback_on_gui_thread(qtbot, dashboard, action):
    model = dashboard
    entered, release = Event(), Event()
    events = []
    errors = []
    started = []
    results = []

    def hold_catalogue():
        with catalogue_access(model.snap_catalogue.path_catalogue):
            entered.set()
            assert release.wait(10)

    def observe(update):
        events.append((update.phase, QThread.currentThread()))

    model.signal_on_operation_update.connect(observe)
    model.signal_on_heavy_operation_error.connect(lambda *args: errors.append(args))
    model.signal_on_update_started.connect(started.append)
    with ThreadPoolExecutor(max_workers=1) as worker:
        holder = worker.submit(hold_catalogue)
        runner = model.runner
        try:
            assert entered.wait(5)
            if action:
                assert model.run_heavy_operation(
                    "Read overview",
                    "Reading overview",
                    model.snap_catalogue.get_overview,
                    on_result=results.append,
                )
                runner = model._operations._action_runners[0]
            else:
                assert model.update()
            waiting = SnapshotOperationPhase.WAITING_FOR_CATALOGUE
            qtbot.waitUntil(lambda: any(phase == waiting for phase, _ in events))
            assert model.operation_active
            assert model.cached_data is None

            with qtbot.waitSignal(model.signal_on_update_complete):
                model.cancel_catalogue_wait()
            assert not holder.done()
            assert not model.operation_active
        finally:
            release.set()
            runner.thread_pool.waitForDone(5000)
        holder.result(timeout=5)

    assert len(started) == 1
    assert results == []
    assert events[-1][0] == SnapshotOperationPhase.CANCELLED
    assert all(thread == model.thread() for _, thread in events)
    assert errors == []

    with qtbot.waitSignal(model.signal_on_update_complete):
        assert model.update()
    assert model.cached_data is not None
    assert model.cached_data.snapshots == []
    assert events[-1][0] == SnapshotOperationPhase.COMPLETED


def test_dashboard_delivers_action_result_after_releasing_worker(qtbot, dashboard):
    model = dashboard
    events = []
    result = ("Imported", "Snapshots are available")

    def record(kind, *args):
        events.append((kind, args, model.operation_active, QThread.currentThread()))

    model.signal_on_update_started.connect(lambda description: record("started", description))
    model.signal_on_heavy_operation_success.connect(lambda *message: record("success", *message))
    model.signal_on_update_complete.connect(lambda: record("complete"))

    assert model.run_heavy_operation(
        "Import",
        "Importing",
        lambda: result,
        success_msg_title="Fallback title",
        success_msg="Fallback message",
        update_dashboard=False,
        show_result_message=True,
        on_result=lambda value: record("result", value),
    )
    qtbot.waitUntil(lambda: len(events) >= 4)

    gui_thread = model.thread()
    assert events == [
        ("started", ("Importing",), True, gui_thread),
        ("success", result, True, gui_thread),
        ("complete", (), False, gui_thread),
        ("result", (result,), False, gui_thread),
    ]
