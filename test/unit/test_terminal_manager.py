from pylizlib.qt.terminal import TerminalSession
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QWidget

from snappy.view.scripts.execution.manager import TerminalManager


class Service(QObject):
    terminal_requested = Signal(str, str, object)
    finished = Signal(str, object)

    def __init__(self):
        super().__init__()
        self.stopped = []

    def stop(self, run_id):
        self.stopped.append(run_id)


def test_hide_and_reopen_keeps_same_session(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    parent.show()
    service = Service()
    manager = TerminalManager(service, parent, keep_running=True)
    session = TerminalSession()
    service.terminal_requested.emit("run", "node", session)
    terminal = manager.windows[("run", "node")]
    terminal.close()
    assert not session.cancelled.is_set()
    assert not terminal.isVisible()
    assert manager.reopen("run", "node")
    assert manager.windows[("run", "node")] is terminal
    session.finished.set()
    terminal.close()


def test_closing_confirmed_terminal_stops_only_its_run(qtbot, monkeypatch):
    from qfluentwidgets import MessageBox

    monkeypatch.setattr(MessageBox, "exec", lambda self: True)
    parent = QWidget()
    qtbot.addWidget(parent)
    parent.show()
    service = Service()
    manager = TerminalManager(service, parent)
    session = TerminalSession()
    service.terminal_requested.emit("first", "node", session)
    manager.windows[("first", "node")].close()
    assert service.stopped == ["first"]


def test_cancel_closing_keeps_terminal_running(qtbot, monkeypatch):
    from qfluentwidgets import MessageBox

    monkeypatch.setattr(MessageBox, "exec", lambda self: False)
    parent = QWidget()
    qtbot.addWidget(parent)
    parent.show()
    service = Service()
    manager = TerminalManager(service, parent)
    session = TerminalSession()
    service.terminal_requested.emit("run", "node", session)
    terminal = manager.windows[("run", "node")]
    terminal.close()
    assert terminal.isVisible()
    assert not service.stopped
    assert not session.cancelled.is_set()
    session.finished.set()
    terminal.close()


def test_automatic_terminal_opens_when_parent_is_minimized(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    parent.showMinimized()
    service = Service()
    manager = TerminalManager(service, parent, keep_running=True)
    session = TerminalSession()
    service.terminal_requested.emit("run", "node", session)
    terminal = manager.windows[("run", "node")]
    assert terminal.isVisible()
    assert not terminal.isMinimized()
    session.finished.set()
    terminal.close()


def test_finished_run_releases_hidden_terminal(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    service = Service()
    manager = TerminalManager(service, parent, keep_running=True)
    session = TerminalSession()
    service.terminal_requested.emit("run", "node", session)
    manager.windows[("run", "node")].close()
    session.finished.set()
    service.finished.emit("run", None)
    qtbot.waitUntil(lambda: not manager.windows)
