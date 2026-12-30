from types import SimpleNamespace

import pytest
from PySide6.QtCore import QObject, QTimer

from snappy.controller.dashboard import DashboardController
from snappy.model.catalogue.operations import CatalogueOperationCoordinator
from snappy.model.dashboard import DashboardModel


def test_script_install_queue_waits_for_refresh_between_nodes(qtbot):
    controller = DashboardController.__new__(DashboardController)
    model = DashboardModel.__new__(DashboardModel)
    QObject.__init__(model)
    model._operations = CatalogueOperationCoordinator(lambda _: None)
    model._catalogue_reload_pending = False
    controller.model = model
    controller.catalogue = SimpleNamespace(installation=SimpleNamespace(active=False))
    controller._setup_script_install_queue()
    opened, outcomes = [], []

    def refresh():
        model.operation_active = True
        QTimer.singleShot(200, lambda: setattr(model, "operation_active", False))

    model.update = refresh

    def begin(node, done, is_active, script_chain):
        def install():
            return node

        def completed(result):
            opened.append(result)
            assert model.operation_active
            done()

        model.run_heavy_operation(
            "install", "install", install, on_result=completed, on_incomplete=done
        )

    controller._begin_script_install = begin

    def first_done(error, *, cancelled):
        outcomes.append((error, cancelled))
        controller._install_script_snapshot("second", last_done, lambda: True)

    def last_done(error, *, cancelled):
        outcomes.append((error, cancelled))

    refresh()
    controller._install_script_snapshot("first", first_done, lambda: True)
    qtbot.waitUntil(lambda: len(outcomes) == 2, timeout=5000)
    assert opened == ["first", "second"]
    assert outcomes == [(None, False), (None, False)]
    qtbot.waitUntil(lambda: not model.operation_active)


def test_stop_while_queued_does_not_start_install(qtbot):
    controller = DashboardController.__new__(DashboardController)
    model = QObject()
    model.operation_active = True
    controller.model = model
    controller.catalogue = SimpleNamespace(installation=SimpleNamespace(active=False))
    controller._setup_script_install_queue()
    started, completed = [], []
    controller._begin_script_install = lambda *args: started.append(args)
    active = True
    controller._install_script_snapshot(
        "install", lambda error, **kw: completed.append((error, kw)), lambda: active
    )
    active = False
    qtbot.waitUntil(lambda: bool(completed))
    assert completed == [(None, {"cancelled": True})]
    assert not started
    assert not controller._script_install_queue


@pytest.mark.parametrize("script_stop", [False, True])
def test_cancel_worker_waiting_for_catalogue(qtbot, tmp_path, script_stop):
    from threading import Event, Thread

    from snappy.core.scripts.domain import EventType
    from snappy.core.snap import SnapshotCatalogue, SnapshotOperationPhase
    from snappy.core.snap.storage.coordination import catalogue_access
    from snappy.model.scripts.events import (
        CatalogueEventBridge,
        CatalogueEventRequest,
    )

    catalogue = SnapshotCatalogue(tmp_path / "catalogue")
    bridge = CatalogueEventBridge(SimpleNamespace(publish=lambda _: None))
    held, release, stop, waiting = Event(), Event(), Event(), Event()
    called, incomplete, delivered, phases = [], [], [], []
    bridge.delivery.publish = delivered.append

    def hold_catalogue():
        with catalogue_access(catalogue.path_catalogue):
            held.set()
            release.wait(5)

    def update(status):
        phases.append(status.phase)
        if status.phase is SnapshotOperationPhase.WAITING_FOR_CATALOGUE:
            waiting.set()

    model = DashboardModel.__new__(DashboardModel)
    QObject.__init__(model)
    model._operations = CatalogueOperationCoordinator(update)
    model._catalogue_reload_pending = False
    thread = Thread(target=hold_catalogue)
    thread.start()
    try:
        assert held.wait(2)
        assert model.run_heavy_operation(
            "install",
            "install",
            lambda: bridge.perform(
                catalogue,
                CatalogueEventRequest(
                    EventType.SNAPSHOT_INSTALLED, catalogue.path_catalogue, "snap"
                ),
                lambda: called.append("installed"),
            ),
            is_cancelled=stop.is_set if script_stop else None,
            update_dashboard=False,
            on_incomplete=incomplete.append,
        )
        qtbot.waitUntil(waiting.is_set, timeout=3000)
        if script_stop:
            stop.set()
        else:
            model.cancel_catalogue_wait()
        qtbot.waitUntil(lambda: bool(incomplete), timeout=3000)
        assert incomplete == [None]
        assert not called and not delivered
        assert phases[-1] is SnapshotOperationPhase.CANCELLED
        assert SnapshotOperationPhase.FAILED not in phases
    finally:
        release.set()
        thread.join(5)
