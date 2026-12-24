from PySide6.QtCore import QObject, QTimer

from snappy.controller.dashboard import DashboardController
from snappy.model.catalogue_operations import CatalogueOperationCoordinator
from snappy.model.dashboard import DashboardModel


def test_script_install_queue_waits_for_refresh_between_nodes(qtbot):
    controller = DashboardController.__new__(DashboardController)
    model = DashboardModel.__new__(DashboardModel)
    QObject.__init__(model)
    model._operations = CatalogueOperationCoordinator(lambda _: None)
    model._catalogue_reload_pending = False
    controller.model = model
    controller._setup_script_install_queue()
    opened, outcomes = [], []

    def refresh():
        model.operation_active = True
        QTimer.singleShot(200, lambda: setattr(model, "operation_active", False))

    model.update = refresh

    def begin(node, done, is_active):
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
